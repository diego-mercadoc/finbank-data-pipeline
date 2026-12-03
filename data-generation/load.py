"""Load CSV into a fresh PostgreSQL source schema and return SQL row counts."""

import argparse
import json
import os
import subprocess
from pathlib import Path

from generate import FIELDS, LOAD_ORDER

ROOT = Path(__file__).resolve().parent


def load(database, folder):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    sql = [r"\set ON_ERROR_STOP on", "BEGIN;", (ROOT / "schema.sql").read_text(encoding="utf-8")]
    for table in LOAD_ORDER:
        path = (folder / f"{table}.csv").resolve().as_posix()
        if "'" in path or "\n" in path or "\r" in path:
            raise ValueError("Use a data directory without apostrophes or line breaks.")
        columns = ", ".join(FIELDS[table].split())
        sql.append(rf"""\copy origen."{table}" ({columns}) FROM '{path}' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')""")
    sql.append("COMMIT;")
    flag_checks = """
        UNION ALL SELECT 'origen.cambios', count(*) FROM origen.cambios
        UNION ALL SELECT 'movimientos_fechas_validas_distintas', count(DISTINCT fec_mov)
          FROM origen."TB_MOV_FINANCIEROS" WHERE id_mov <> 10
        UNION ALL SELECT 'movimientos_meses_validos_distintos', count(DISTINCT date_trunc('month', fec_mov))
          FROM origen."TB_MOV_FINANCIEROS" WHERE id_mov <> 10
        UNION ALL SELECT 'clientes_score_nulo', count(*) FROM origen."TB_CLIENTES_CORE"
          WHERE score_buro IS NULL
    """
    counts_sql = " UNION ALL ".join(f"""SELECT '{name}', count(*) FROM origen."{name}" """ for name in LOAD_ORDER)
    sql.extend((r"\pset format csv", r"\pset tuples_only on", counts_sql + flag_checks + ";"))
    completed = subprocess.run(
        [os.environ.get("PSQL", "psql"), "-X", "-q", "--dbname", database, "-f", "-"],
        input="\n".join(sql), encoding="utf-8", capture_output=True, check=False,
    )
    if completed.returncode:
        raise SystemExit(completed.stderr)
    results = dict((name, int(count)) for name, count in
                   (line.split(",") for line in completed.stdout.splitlines() if "," in line))
    for name, table in manifest["tables"].items():
        if results[name] != table["rows"]:
            raise AssertionError(f"{name}: {results[name]} SQL rows, expected {table['rows']}")
    if results["origen.cambios"] != sum(t["rows"] for t in manifest["tables"].values()):
        raise AssertionError("The source change log does not cover the initial load.")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, help="Password-free libpq connection or service name")
    parser.add_argument("--from", dest="folder", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(load(args.database, args.folder), indent=2))
