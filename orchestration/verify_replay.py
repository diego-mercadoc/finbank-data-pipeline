"""Check incremental vs. initial publication and concurrent source commits in two empty databases."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

import psycopg
from psycopg import sql

from demo import ROOT, load, write_json
from run import ingest, run

GOLD_RELATIONS = (
    "dim_clientes", "dim_productos", "dim_canal", "dim_geografia", "fact_transacciones", "fact_cartera",
    "fact_rentabilidad_cliente", "kpis_diarios_cartera", "agregado_regulatorio_diario",
    "cuentas_activas_por_producto", "perfil_comercial",
)


def digest_gold(connection):
    result = {}
    with connection.transaction():
        connection.execute("SET LOCAL ROLE finbank_analista")
        for table in GOLD_RELATIONS:
            relation = sql.Identifier(table)
            digest = hashlib.sha256()
            statement = sql.SQL("COPY (SELECT row_to_json(t)::text FROM gold.{} t ORDER BY 1) TO STDOUT")
            with connection.cursor().copy(statement.format(relation)) as rows:
                for row in rows:
                    digest.update(row)
            size = connection.execute(sql.SQL("SELECT count(*) FROM gold.{}").format(relation)).fetchone()[0]
            result[table] = {"filas": size, "sha256": digest.hexdigest()}
    return result


def manifest(connection, run_id):
    return connection.execute("""
        SELECT ruta,filas,bytes,sha256 FROM operacion.archivos_bronze WHERE lote=%s ORDER BY ruta
    """, (run_id,)).fetchall()


def concurrent_write(connection, database, archive, config, plan):
    # Bronze waits on the same advisory lock as the uncommitted writer.
    with ThreadPoolExecutor(max_workers=1) as pool:
        with connection.transaction():
            connection.execute('UPDATE origen."TB_OBLIGACIONES" SET dias_mora_act=76 WHERE id_oblig=1')
            future = pool.submit(run, database, archive, config, plan, None)
            deadline = time.monotonic() + 5
            waiting = 0
            while not waiting and time.monotonic() < deadline:
                waiting = connection.execute("""
                    SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND NOT granted
                    AND classid=721 AND objid=104
                    AND database=(SELECT oid FROM pg_database WHERE datname=current_database())
                """).fetchone()[0]
                if not waiting:
                    time.sleep(0.02)
            assert waiting == 1, "Expected Bronze to wait for the writer."
        observed = future.result(timeout=30)
    replay = run(database, archive, config, plan, None)
    ingested = connection.execute("SELECT filas FROM operacion.ingesta WHERE lote=%s", (observed,)).fetchone()[0]
    replayed = connection.execute("SELECT filas FROM operacion.ingesta WHERE lote=%s", (replay,)).fetchone()[0]
    assert (ingested, replayed) == (1, 0)
    return {"espera_observada": True, "ejecucion": observed, "filas": ingested,
            "reejecucion": replay, "filas_reejecucion": replayed}


def verify(database_a, database_b, fixture, work, evidence):
    config = json.loads((ROOT / "data-generation" / "config.json").read_text(encoding="utf-8"))
    plan = json.loads((ROOT / "orchestration" / "pipeline.json").read_text(encoding="utf-8"))
    change = (ROOT / "data-generation" / "incremental.sql").read_text(encoding="utf-8").removeprefix(
        "\\set ON_ERROR_STOP on\n"
    )
    roles = (ROOT / "infra" / "roles_local.sql").read_text(encoding="utf-8")
    archive_a, archive_b = work / "a", work / "b"
    for database in (database_a, database_b):
        load(database, fixture)

    initial_a = run(database_a, archive_a, config, plan, None)
    with (psycopg.connect(database_a, autocommit=True) as a,
          psycopg.connect(database_b, autocommit=True) as b):
        a.execute(roles)
        a.execute(change)
        b.execute(change)
        incremental = run(database_a, archive_a, config, plan, None)
        fresh = run(database_b, archive_b, config, plan, None)
        b.execute(roles)
        incremental_hashes = digest_gold(a)
        assert incremental_hashes == digest_gold(b)

        files = manifest(a, incremental)
        assert len(files) == 2
        assert ingest(a, incremental, datetime.now(timezone.utc), archive_a) == 2
        assert files == manifest(a, incremental)
        assert a.execute("SELECT count(*) FROM bronze.cambios WHERE lote=%s", (incremental,)).fetchone()[0] == 2
        for path, _, _, checksum in files:
            with (archive_a / path).open("rb") as stream:
                assert hashlib.file_digest(stream, "sha256").hexdigest() == checksum

        late = concurrent_write(a, database_a, archive_a, config, plan)
    write_json(evidence, "08-reejecucion-y-concurrencia", {
        "fecha_utc": datetime.now(timezone.utc).isoformat(),
        "ruta_a_inicial": initial_a,
        "ruta_a_incremental": incremental,
        "ruta_b_inicial_con_cambios_ya_presentes": fresh,
        "lectura_como_analista": True,
        "relaciones_gold_equivalentes": incremental_hashes,
        "repeticion_mismo_lote": {"revisiones": 2, "manifiesto_identico": True,
                                 "archivos_sha256_verificados": len(files)},
        "escritor_concurrente": late,
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-a", required=True)
    parser.add_argument("--database-b", required=True)
    parser.add_argument("--from", dest="fixture", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    verify(args.database_a, args.database_b, args.fixture, args.work, args.evidence)
