"""Run and record the repeatable local demo in a fresh database."""

import argparse
from contextlib import nullcontext
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
import pyarrow.parquet as pq

from run import ROOT, check_volume, run
from access import check_access
from mail_demo import local_mail

sys.path.insert(0, str(ROOT / "data-generation"))
from generate import generate
from load import load


def write_json(folder, name, result):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(
        result, default=str, ensure_ascii=False, indent=2
    ) + "\n", encoding="utf-8")


def tables_digest(conn):
    digest = hashlib.sha256()
    for table, order in (
        ("fact_transacciones", "fecha,id_mov"), ("fact_cartera", "fecha,id_oblig"),
        ("fact_rentabilidad_cliente", "periodo,id_cli")
    ):
        statement = sql.SQL("COPY (SELECT * FROM gold.{} ORDER BY {}) TO STDOUT WITH (FORMAT CSV)").format(
            sql.Identifier(table), sql.SQL(order))
        digest.update(table.encode())
        with conn.cursor().copy(statement) as chunks:
            for chunk in chunks:
                digest.update(chunk)
    return digest.hexdigest()


def trace(conn):
    queries = {
        "origen_oblig_1": """SELECT id_oblig,id_cli,cod_prod,dias_mora_act,sdo_capital
                              FROM origen."TB_OBLIGACIONES" WHERE id_oblig=1""",
        "bronze_oblig_1": """SELECT revision,operacion,imagen->>'dias_mora_act' AS dias_mora,
                                      imagen->>'sdo_capital' AS saldo
                              FROM bronze.cambios WHERE tabla='TB_OBLIGACIONES' AND clave=1 ORDER BY revision""",
        "silver_oblig_1": """SELECT id_oblig,dias_mora_act,sdo_capital
                             FROM silver.obligaciones WHERE id_oblig=1""",
        "gold_oblig_1": "SELECT * FROM gold.fact_cartera WHERE id_oblig=1 ORDER BY fecha",
        "gold_kpi_oblig_1": """
            SELECT k.* FROM gold.kpis_diarios_cartera k
            JOIN gold.fact_cartera f USING(fecha,cod_prod,segmento,ciudad) WHERE f.id_oblig=1""",
        "gold_movs": """SELECT id_mov,monto_cop,monto_usd,media_30d,sigma_30d,
                               ind_sospechoso,horario_habil,frecuencia_diaria,canal_n_30d
                        FROM gold.fact_transacciones WHERE id_mov IN (9,900001) ORDER BY id_mov""",
        "gold_cltv_cliente_1": """
           SELECT * FROM gold.fact_rentabilidad_cliente WHERE id_cli=1 ORDER BY periodo DESC LIMIT 1""",
    }
    return {key: conn.execute(query).fetchall() for key, query in queries.items()}


def inspect_parquet(conn, folder, run_id):
    result = {}
    for entry in conn.execute("""
        SELECT ruta,filas,bytes,sha256 FROM operacion.archivos_bronze WHERE lote=%s ORDER BY ruta
    """, (run_id,)).fetchall():
        path = folder / entry["ruta"]
        parquet = pq.ParquetFile(path)
        with path.open("rb") as content:
            checksum = hashlib.file_digest(content, "sha256").hexdigest()
        assert (parquet.metadata.num_rows, path.stat().st_size, checksum) == (
            entry["filas"], entry["bytes"], entry["sha256"])
        result[entry["ruta"]] = {**entry, "esquema": str(parquet.schema_arrow)}
    return result


def duplicate_and_orphan(conn):
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(721,104)")
        conn.execute("""
            INSERT INTO origen.cambios(tabla,clave,operacion,imagen)
            SELECT 'TB_MOV_FINANCIEROS',id_mov,'UPDATE',to_jsonb(m)
            FROM origen."TB_MOV_FINANCIEROS" m WHERE id_mov=1
        """)
        conn.execute("""
            INSERT INTO origen.cambios(tabla,clave,operacion,imagen)
            SELECT 'TB_MOV_FINANCIEROS',900002,'INSERT',
                   to_jsonb(m) || '{"id_mov":900002,"id_cli":-99}'::jsonb
            FROM origen."TB_MOV_FINANCIEROS" m WHERE id_mov=1
        """)


def insert_demo_batch(conn, start, size):
    conn.execute("""
        INSERT INTO origen."TB_MOV_FINANCIEROS"
        SELECT ids, m.id_cli, m.cod_prod, m.num_cuenta, m.fec_mov, m.hra_mov, m.vr_mov, m.tip_mov,
               m.cod_canal, m.cod_ciudad, m.cod_estado_mov, m.id_dispositivo
        FROM origen."TB_MOV_FINANCIEROS" m CROSS JOIN generate_series(%s,%s) ids
        WHERE m.id_mov=1
    """, (start, start + size - 1))


def exercise_rejected_gold(conn, database, archive, config, plan, deliver):
    def read_as_analyst():
        with conn.transaction():
            conn.execute("SET LOCAL ROLE finbank_analista")
            digest = tables_digest(conn)
            visible = conn.execute("SELECT segmento FROM gold.dim_clientes WHERE id_cli=1").fetchone()["segmento"]
        return digest, visible

    before, visible_segment = read_as_analyst()
    with conn.transaction():
        segment = conn.execute('SELECT cod_segmento FROM origen."TB_CLIENTES_CORE" WHERE id_cli=1'
                               ).fetchone()["cod_segmento"]
        amount = conn.execute('SELECT vr_mov FROM origen."TB_MOV_FINANCIEROS" WHERE id_mov=9'
                              ).fetchone()["vr_mov"]
        new_segment = "E" if segment != "E" else "B"
        conn.execute('UPDATE origen."TB_CLIENTES_CORE" SET cod_segmento=%s WHERE id_cli=1', (new_segment,))
        conn.execute('UPDATE origen."TB_MOV_FINANCIEROS" SET vr_mov=1 WHERE id_mov=9')
    try:
        run(database, archive, config, plan, None, deliver)
    except RuntimeError as exc:
        if "fraude_caso_semilla: observado=0, esperado=1" not in str(exc):
            raise
    else:
        raise AssertionError("Gold should not be published after a failed SQL quality test.")
    finally:
        with conn.transaction():
            conn.execute('UPDATE origen."TB_CLIENTES_CORE" SET cod_segmento=%s WHERE id_cli=1', (segment,))
            conn.execute('UPDATE origen."TB_MOV_FINANCIEROS" SET vr_mov=%s WHERE id_mov=9', (amount,))

    failed_run = conn.execute("""
        SELECT ejecucion FROM operacion.notificaciones
        WHERE tipo='fallo' AND mensaje->>'etapa'='calidad' ORDER BY id DESC LIMIT 1
    """).fetchone()["ejecucion"]
    after, gold_segment = read_as_analyst()
    silver_segment = conn.execute("SELECT cod_segmento FROM silver.clientes WHERE id_cli=1"
                                  ).fetchone()["cod_segmento"]
    assert before == after and silver_segment == new_segment and gold_segment == visible_segment
    stages = conn.execute("SELECT * FROM operacion.etapas WHERE ejecucion=%s ORDER BY inicio",
                          (failed_run,)).fetchall()
    tests = conn.execute("SELECT * FROM operacion.pruebas WHERE ejecucion=%s ORDER BY prueba",
                         (failed_run,)).fetchall()
    assert any(r["etapa"] == "gold" and r["estado"] == "revertido" for r in stages)
    assert sum(r["etapa"] == "calidad" and r["estado"] == "fallo" for r in stages) == 3
    assert any(r["prueba"] == "fraude_caso_semilla" and not r["exito"] for r in tests)
    return {"ejecucion": failed_run, "antes_sha256_gold": before, "despues_sha256_gold": after,
            "segmento_gold_antes": visible_segment, "segmento_gold_despues": gold_segment,
            "segmento_candidato_silver": silver_segment, "lector": "finbank_analista",
            "etapas": stages, "pruebas": tests}


def run_demo(database, profile, work, evidence, with_alerts, smtp_port):
    config = json.loads((ROOT / "data-generation" / "config.json").read_text(encoding="utf-8"))
    plan = json.loads((ROOT / "orchestration" / "pipeline.json").read_text(encoding="utf-8"))
    archive = work / "bronze"
    results = {"perfil": profile, "entorno": "PostgreSQL local", "escenarios": {}}
    mail = local_mail(smtp_port) if with_alerts else nullcontext((None, []))
    with mail as (deliver, receipts), psycopg.connect(database, autocommit=True, row_factory=dict_row) as conn:
        conn.execute("SET TIME ZONE 'UTC'")
        if conn.execute("SELECT to_regclass('origen.cambios') AS fuente").fetchone()["fuente"]:
            raise RuntimeError("Create a fresh database before starting the demo.")
        manifest = generate(config, profile, work / "data")
        counts = load(database, work / "data")
        assert counts["movimientos_meses_validos_distintos"] >= 12
        write_json(evidence, "01-carga-sql", {"entorno": "PostgreSQL local",
                   "motor": conn.execute("SELECT version() AS version").fetchone()["version"],
                   "fecha_utc": datetime.now(timezone.utc).isoformat(), "conteos": counts, "manifest": manifest})

        def exercise(name):
            run_id = run(database, archive, config, plan, None, deliver)
            results["escenarios"][name] = {
                "ejecucion": run_id, "traza": trace(conn),
                "ingesta": conn.execute("SELECT * FROM operacion.ingesta WHERE lote=%s", (run_id,)).fetchone(),
                "etapas": conn.execute("SELECT * FROM operacion.etapas WHERE ejecucion=%s ORDER BY inicio",
                                       (run_id,)).fetchall(),
                "pruebas": conn.execute("SELECT * FROM operacion.pruebas WHERE ejecucion=%s ORDER BY prueba",
                                        (run_id,)).fetchall(),
                "rechazos": conn.execute("""
                    SELECT tabla,clave,motivo FROM operacion.rechazos WHERE ejecucion=%s ORDER BY clave
                """, (run_id,)).fetchall(),
                "parquet": inspect_parquet(conn, archive, run_id),
            }
            observed = results["escenarios"][name]
            assert sum(p["filas"] for p in observed["parquet"].values()) == observed["ingesta"]["filas"]
            return observed

        initial = exercise("inicial")
        if with_alerts:
            conn.execute((ROOT / "infra" / "roles_local.sql").read_text(encoding="utf-8"))
        assert initial["ingesta"]["filas"] == counts["origen.cambios"]
        assert initial["traza"]["gold_oblig_1"][0]["bucket_mora"] == "Rango 2"
        initial_cltv = initial["traza"]["gold_cltv_cliente_1"][0]["cltv_12m_cop"]
        conn.execute((ROOT / "data-generation" / "incremental.sql").read_text(
            encoding="utf-8").removeprefix("\\set ON_ERROR_STOP on\n"))
        incremental = exercise("incremental")
        assert incremental["ingesta"]["filas"] == 2
        assert incremental["traza"]["gold_oblig_1"][0]["bucket_mora"] == "Rango 3"
        assert incremental["traza"]["gold_cltv_cliente_1"][0]["cltv_12m_cop"] - initial_cltv == 63_000
        digest = tables_digest(conn)
        replay = exercise("reejecucion")
        replay_digest = tables_digest(conn)
        assert replay["ingesta"]["filas"] == 0 and digest == replay_digest
        results["sha256_gold"] = {"incremental": digest, "reejecucion": replay_digest}
        write_json(evidence, "02-medallion", results)

        sql_report = """
            SELECT tabla,columna,total,nulos,pct_nulos,rechazados,pct_conformes
            FROM operacion.calidad_silver WHERE ejecucion=%s ORDER BY tabla,columna
        """
        write_json(evidence, "03-calidad-silver", conn.execute(
            sql_report, (initial["ejecucion"],)).fetchall())

        if with_alerts:
            before = tables_digest(conn)
            duplicate_and_orphan(conn)
            exercise("duplicado_y_huerfano")
            assert before == tables_digest(conn)
            assert any(r["clave"] == 900002 and r["motivo"] == "referencia_invalida"
                       for r in results["escenarios"]["duplicado_y_huerfano"]["rechazos"])
            write_json(evidence, "02-medallion", results)
            rejected = exercise_rejected_gold(conn, database, archive, config, plan, deliver)
            write_json(evidence, "07-rechazo-publicacion-gold", rejected)
            try:
                run(database, archive, config, plan, "silver", deliver)
            except RuntimeError as exc:
                if "Fallo sintético" not in str(exc):
                    raise
            else:
                raise AssertionError("The synthetic failure was expected to stop the pipeline.")
            for i in range(7):
                insert_demo_batch(conn, 910000 + i * 10, 10)
                run(database, archive, config, plan, None, deliver)
            exact_threshold = uuid4()
            check_volume(conn, exact_threshold, 13, plan, deliver)
            assert not conn.execute("SELECT FROM operacion.notificaciones WHERE ejecucion=%s",
                                    (exact_threshold,)).fetchone()

            attempts_volume = []

            def try_delivery(run_id, kind, body):
                if kind == "anomalia_volumen":
                    attempts_volume.append(run_id)
                    if len(attempts_volume) == 1:
                        raise ConnectionError("Fallo sintético de transporte antes de enviar el mensaje")
                deliver(run_id, kind, body)

            insert_demo_batch(conn, 920000, 30)
            anomalous = run(database, archive, config, plan, None, try_delivery)
            assert attempts_volume == [anomalous, anomalous]
            volume_attempts = conn.execute("""
                SELECT * FROM operacion.etapas WHERE ejecucion=%s AND etapa='bronze' ORDER BY intento
            """, (anomalous,)).fetchall()
            assert [r["estado"] for r in volume_attempts] == ["fallo", "exito"]
            notifications = conn.execute("SELECT * FROM operacion.notificaciones ORDER BY id").fetchall()
            assert any(row["ejecucion"] == anomalous and row["tipo"] == "anomalia_volumen"
                       and row["mensaje"]["desviacion_relativa"] == 2.0 for row in notifications)
            failure = next(row["ejecucion"] for row in notifications
                           if row["tipo"] == "fallo" and row["mensaje"]["etapa"] == "silver")
            attempts = conn.execute("SELECT * FROM operacion.etapas WHERE ejecucion=%s ORDER BY inicio",
                                    (failure,)).fetchall()
            assert [r["etapa"] for r in attempts] == ["bronze", "silver", "silver", "silver"]
            assert len(receipts) == len(notifications)
            assert {r["cuerpo"]["tipo"] for r in receipts} == {"exito", "fallo", "anomalia_volumen"}
            silver_start = conn.execute("""
                SELECT inicio FROM operacion.etapas WHERE ejecucion=%s AND etapa='silver'
            """, (anomalous,)).fetchone()["inicio"]
            anomaly_received = next(r for r in receipts if r["cuerpo"]["ejecucion"] == str(anomalous)
                                    and r["cuerpo"]["tipo"] == "anomalia_volumen")
            assert datetime.fromisoformat(anomaly_received["recibido_utc"]) < silver_start
            write_json(evidence, "04-notificaciones-locales", {"alertas": notifications,
                       "intentos_fallo": attempts, "reintento_anomalia": volume_attempts,
                       "alerta_al_30_pct_exacto": False, "recibidos_smtp_local": receipts})
            permissions = check_access(conn)
            write_json(evidence, "06-permisos-locales", permissions)
        write_json(evidence, "05-historial-local", conn.execute(
            "SELECT * FROM operacion.etapas ORDER BY inicio,ejecucion").fetchall())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--profile", choices=("dev", "full"), required=True)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--with-alerts", action="store_true")
    parser.add_argument("--smtp-port", type=int, default=8025)
    args = parser.parse_args()
    if args.with_alerts and args.profile != "dev":
        parser.error("Run the extra alert cycles on the dev profile.")
    run_demo(args.database, args.profile, args.work, args.evidence, args.with_alerts, args.smtp_port)
