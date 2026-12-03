"""Execute the local pipeline against PostgreSQL, with an auditable run ID."""

import argparse
from contextlib import ExitStack
import json
import sys
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.rows import tuple_row
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT / "pipelines"
sys.path.insert(0, str(SQL_DIR))
from bronze import ingest
from quality import verify


def timestamp():
    return datetime.now(timezone.utc)


def sql_text(file_name):
    return (SQL_DIR / file_name).read_text(encoding="utf-8")


def emit(conn, run_id, kind, message, deliver):
    inserted = conn.execute("""
        INSERT INTO operacion.notificaciones(ejecucion,tipo,mensaje) VALUES (%s,%s,%s)
        ON CONFLICT (ejecucion,tipo) DO NOTHING
    """, (run_id, kind, Jsonb(message))).rowcount == 1
    with conn.cursor(row_factory=tuple_row) as cursor:
        notification_id, payload, delivered = cursor.execute("""
            SELECT id,mensaje,entregado_en FROM operacion.notificaciones WHERE ejecucion=%s AND tipo=%s
        """, (run_id, kind)).fetchone()
    sent_now = bool(deliver and not delivered)
    if sent_now:
        try:
            deliver(run_id, kind, payload)
        except Exception as exc:
            conn.execute("UPDATE operacion.notificaciones SET error_entrega=%s WHERE id=%s",
                         (f"{type(exc).__name__}: {exc}", notification_id))
            raise
        conn.execute("""
            UPDATE operacion.notificaciones SET entregado_en=clock_timestamp(),error_entrega=NULL WHERE id=%s
        """, (notification_id,))
    if inserted or sent_now:
        print(json.dumps({"ejecucion": str(run_id), "alerta_local": kind, **payload},
                         ensure_ascii=False), flush=True)


def deliver_pending_volume(conn, deliver):
    with conn.cursor(row_factory=tuple_row) as cursor:
        alerts = cursor.execute("""
            SELECT ejecucion,mensaje FROM operacion.notificaciones
            WHERE tipo='anomalia_volumen' AND entregado_en IS NULL AND error_entrega IS NOT NULL ORDER BY id
        """).fetchall()
    if alerts and not deliver:
        raise RuntimeError("A previous volume alert is pending. Resume with the notification channel configured.")
    for run_id, message in alerts:
        emit(conn, run_id, "anomalia_volumen", message, deliver)


def check_volume(conn, run_id, count, plan, deliver):
    with conn.cursor(row_factory=tuple_row) as cursor:
        previous = cursor.execute("""
            SELECT b.filas FROM operacion.ingesta b
            WHERE b.lote<>%s AND EXISTS (
                SELECT FROM operacion.notificaciones n WHERE n.ejecucion=b.lote AND n.tipo='exito'
            ) ORDER BY b.iniciado DESC,b.lote DESC LIMIT %s
        """, (run_id, plan["preceding_completed_runs"])).fetchall()
    window = [r[0] for r in previous]
    if len(window) != plan["preceding_completed_runs"]:
        return
    total = sum(window)
    difference = abs(count * len(window) - total)
    if difference > Decimal(str(plan["volume_change_threshold"])) * total:
        emit(conn, run_id, "anomalia_volumen",
             {"dag": plan["name"], "etapa": "bronze", "filas": count, "siete_volumenes": window,
              "promedio": total / len(window), "desviacion_relativa": difference / total if total else None},
             deliver)


def stage(conn, journal, run_id, task, plan, action, deliver):
    name = task["name"]
    for attempt in range(1, plan["attempts"] + 1):
        began = timestamp()
        conn.execute("SELECT set_config('statement_timeout', %s, false)",
                     (str(task["statement_timeout_ms"]),))
        try:
            rows = action()
        except Exception as exc:
            detail = f"{type(exc).__name__}: {exc}"
            journal.execute("INSERT INTO operacion.etapas VALUES (%s,%s,%s,%s,%s,NULL,'fallo',%s)",
                            (run_id, name, attempt, began, timestamp(), detail))
            if attempt == plan["attempts"]:
                try:
                    emit(journal, run_id, "fallo", {"dag": plan["name"], "etapa": name,
                         "hora": timestamp().isoformat(), "intento": attempt, "error": detail}, deliver)
                except Exception as notification_error:
                    exc.add_note(f"Notification delivery failed: {notification_error}")
                raise
            time.sleep(plan["local_initial_retry_seconds"] * 2 ** (attempt - 1))
        else:
            journal.execute("INSERT INTO operacion.etapas VALUES (%s,%s,%s,%s,%s,%s,'exito',NULL)",
                            (run_id, name, attempt, began, timestamp(), rows))
            return rows


def build_layer(conn, name, params):
    with conn.transaction(), psycopg.ClientCursor(conn) as query:
        query.execute(sql_text(f"{name}.sql"), params)
        if name == "silver":
            statement = """
                SELECT (SELECT count(*) FROM silver.clientes)+(SELECT count(*) FROM silver.productos)+
                       (SELECT count(*) FROM silver.sucursales)+(SELECT count(*) FROM silver.movimientos)+
                       (SELECT count(*) FROM silver.obligaciones)+(SELECT count(*) FROM silver.comisiones)
            """
            return conn.execute(statement).fetchone()[0]
        return conn.execute("""
            SELECT (SELECT count(*) FROM gold.fact_transacciones)+
                   (SELECT count(*) FROM gold.fact_rentabilidad_cliente)+
                   (SELECT count(*) FROM gold.fact_cartera)
        """).fetchone()[0]


def run(database, storage, config, plan, failure, deliver=None):
    run_id = uuid4()
    started = timestamp()
    params = {
        "run_id": run_id,
        "fecha_inicio": date.fromisoformat(config["start"]),
        "fecha_corte": date.fromisoformat(config["as_of"]),
        "cop_usd": config["synthetic_cop_per_usd"],
        "provisiones": config["provision_rates"],
    }
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute("SET TIME ZONE 'UTC'")
        if not conn.execute("SELECT pg_try_advisory_lock(721, 105)").fetchone()[0]:
            raise RuntimeError("Another pipeline execution is already active.")
        conn.execute(sql_text("control.sql"))
        print(json.dumps({"ejecucion": str(run_id), "inicio": started.isoformat()}), flush=True)

        def bronze():
            rows = ingest(conn, run_id, started, storage)
            deliver_pending_volume(conn, deliver)
            check_volume(conn, run_id, rows, plan, deliver)
            return rows

        actions = {
            "bronze": bronze,
            "silver": lambda: build_layer(conn, "silver", params),
            "gold": lambda: build_layer(conn, "gold", params),
            "calidad": lambda: verify(conn, journal, run_id),
        }
        done = {}
        journal = conn
        try:
            with ExitStack() as publication:
                for task in plan["tasks"]:
                    name = task["name"]
                    if not all(dependency in done for dependency in task["depends_on"]):
                        raise RuntimeError(f"Missing successful dependencies for {name}")
                    if name == "gold":
                        journal = publication.enter_context(psycopg.connect(database, autocommit=True))
                        publication.enter_context(conn.transaction())

                    def action():
                        if name == failure:
                            raise RuntimeError("Fallo sintético solicitado para validar la notificación")
                        return actions[name]()

                    done[name] = stage(conn, journal, run_id, task, plan, action, deliver)
        except Exception as exc:
            if "gold" in done:
                try:
                    conn.execute("""
                        UPDATE operacion.etapas SET estado='revertido'
                        WHERE ejecucion=%s AND etapa IN ('gold','calidad') AND estado='exito'
                    """, (run_id,))
                except Exception as journal_error:
                    exc.add_note(f"Could not register Gold rollback: {journal_error}")
            raise
        rejects = conn.execute("SELECT count(*) FROM operacion.rechazos WHERE ejecucion=%s",
                               (run_id,)).fetchone()[0]
        emit(conn, run_id, "exito", {"dag": plan["name"], "filas": done, "rechazos": rejects,
             "alertas_calidad": rejects,
             "segundos": round((timestamp()-started).total_seconds(), 3)}, deliver)
    return run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "data-generation" / "config.json")
    parser.add_argument("--fallo", choices=("bronze", "silver", "gold", "calidad"))
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    plan = json.loads((ROOT / "orchestration" / "pipeline.json").read_text(encoding="utf-8"))
    try:
        run(args.database, args.archive, config, plan, args.fallo)
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
