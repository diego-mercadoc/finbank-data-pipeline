"""Load the verified FinBank JSONL source into Azure SQL via batched OPENJSON."""

import argparse
from contextlib import closing
from itertools import batched
import json
from pathlib import Path
import re
import sys

import mssql_python
from azure_sql_auth import CliCredential

GENERATION = Path(__file__).resolve().parents[1] / "data-generation"
sys.path.insert(0, str(GENERATION))
from generate import FIELDS, LOAD_ORDER
from load_fabric import validate_files


def load(host, database, schema, folder):
    if not re.fullmatch(r"[a-z0-9-]+\.database\.windows\.net", host):
        raise ValueError("Expected an Azure SQL hostname.")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", database):
        raise ValueError("Invalid database name.")
    expected = validate_files(folder)
    profile = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["profile"]
    if (profile, schema) not in {("dev", "origen_dev"), ("full", "origen")}:
        raise ValueError("Use origen_dev for dev and origen for full.")
    connstr = (f"Server=tcp:{host},1433;Database={database};Encrypt=yes;"
               "TrustServerCertificate=no;")
    ddl = (GENERATION / "fabric_schema.sql").read_text(encoding="utf-8").replace("origen", schema)
    with closing(mssql_python.connect(connstr, autocommit=False, token_provider=CliCredential())) as conn:
        try:
            with closing(conn.cursor()) as cursor:
                cursor.execute("SET XACT_ABORT ON; IF @@TRANCOUNT = 0 BEGIN TRANSACTION;")
                cursor.execute(f"""
                    DECLARE @lock int;
                    EXEC @lock=sys.sp_getapplock @Resource=N'finbank-load-{schema}',
                        @LockMode='Exclusive',@LockOwner='Transaction',@LockTimeout=10000;
                    IF @lock < 0 THROW 51000, 'Cannot acquire source load lock.',1;
                """)
                cursor.execute(ddl)
                for table in LOAD_ORDER:
                    cursor.execute(f"SELECT TOP (1) 1 FROM [{schema}].[{table}]")
                    if cursor.fetchone():
                        raise RuntimeError(f"Initial load requires empty source tables: {schema}.{table}")
                counts = {}
                for table in LOAD_ORDER:
                    fields = FIELDS[table].split()
                    columns = ", ".join(f"[{name}]" for name in fields)
                    typed_json = ", ".join(f"[{name}] nvarchar(4000) '$.{name}'" for name in fields)
                    statement = (f"INSERT INTO [{schema}].[{table}] ({columns}) "
                                 f"SELECT {columns} FROM OPENJSON(?) WITH ({typed_json});")
                    with (folder / f"{table}.jsonl").open(encoding="utf-8") as source:
                        for batch in batched(source, 5000):
                            payload = "[" + ",".join(line.rstrip("\r\n") for line in batch) + "]"
                            cursor.execute(statement, (payload,))
                    cursor.execute(f"SELECT COUNT_BIG(*) FROM [{schema}].[{table}]")
                    counts[table] = cursor.fetchone()[0]
                    if counts[table] != expected[table]:
                        raise RuntimeError(f"Unexpected count for {table}: {counts[table]}")
                    print(f"{schema}.{table} verified: {counts[table]} (transaction open)", file=sys.stderr)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return {"database": database, "schema": schema, "profile": profile, "counts": counts, "total": sum(counts.values())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="source", type=Path, required=True)
    parser.add_argument("--host", default="finbank-dev-sql-dmc2026.database.windows.net")
    parser.add_argument("--database", default="finbank-origen")
    parser.add_argument("--schema", choices=("origen_dev", "origen"), required=True)
    options = parser.parse_args()
    print(json.dumps(load(options.host, options.database, options.schema, options.source), indent=2))
