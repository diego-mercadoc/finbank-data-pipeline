"""Load generated JSONL into an empty SQL database in Fabric with Entra authentication."""

import argparse
from contextlib import closing
import hashlib
from itertools import batched
import json
from pathlib import Path
import re

from generate import FIELDS, LOAD_ORDER

ROOT = Path(__file__).resolve().parent


def validate_files(folder):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    sizes = {}
    for table in LOAD_ORDER:
        source = folder / f"{table}.jsonl"
        expected = manifest["tables"][table]
        with source.open("rb") as content:
            checksum = hashlib.file_digest(content, "sha256").hexdigest()
        if checksum != expected["sha256"]["jsonl"]:
            raise ValueError(f"Generated file does not match the manifest for {table}.")
        sizes[table] = expected["rows"]
    return sizes


def connect(server, database):
    import mssql_python

    if not re.fullmatch(r"[A-Za-z0-9-]+\.database\.(?:fabric\.microsoft\.com|windows\.net)", server):
        raise ValueError("Use the SQL database host from Fabric Settings, without tcp: or port.")
    if not re.fullmatch(r"[A-Za-z0-9_ -]{1,128}", database):
        raise ValueError("Use the database name shown in the Fabric SQL connection string.")
    return mssql_python.connect(
        f"Server=tcp:{server},1433;Database={database};Encrypt=yes;TrustServerCertificate=no;"
        "Authentication=ActiveDirectoryInteractive;",
        autocommit=False,
    )


def load(server, database, folder, expected_sizes):
    with closing(connect(server, database)) as conn, closing(conn.cursor()) as cursor:
        try:
            cursor.execute("SET XACT_ABORT ON; IF @@TRANCOUNT = 0 BEGIN TRANSACTION;")
            cursor.execute("""
                DECLARE @lock_result int;
                EXEC @lock_result=sys.sp_getapplock @Resource=N'finbank-initial-load',
                    @LockMode=N'Exclusive', @LockOwner=N'Transaction', @LockTimeout=10000;
                IF @lock_result < 0 THROW 51000, 'Unable to acquire initial load lock.', 1;
            """)
            cursor.execute((ROOT / "fabric_schema.sql").read_text(encoding="utf-8"))
            for table in LOAD_ORDER:
                cursor.execute(f"SELECT TOP (1) 1 FROM origen.[{table}]")
                if cursor.fetchone():
                    raise RuntimeError(f"Initial load requires an empty target. {table} already has data.")
            counts = {}
            for table in LOAD_ORDER:
                fields = FIELDS[table].split()
                columns = ", ".join(f"[{field}]" for field in fields)
                placeholders = ", ".join("?" for _ in fields)
                insert = f"INSERT INTO origen.[{table}] ({columns}) VALUES ({placeholders})"
                with (folder / f"{table}.jsonl").open(encoding="utf-8") as source:
                    for batch in batched(map(json.loads, source), 500):
                        cursor.executemany(insert, [tuple(row[name] for name in fields) for row in batch])
                cursor.execute(f"SELECT COUNT_BIG(*) FROM origen.[{table}]")
                counts[table] = cursor.fetchone()[0]
                if counts[table] != expected_sizes[table]:
                    raise RuntimeError(f"Unexpected source count for {table}: {counts[table]}")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="folder", type=Path, required=True)
    parser.add_argument("--server")
    parser.add_argument("--database")
    parser.add_argument("--validate-files", action="store_true")
    args = parser.parse_args()
    manifest_sizes = validate_files(args.folder)
    if args.validate_files:
        print(json.dumps({"manifest_rows": manifest_sizes}, indent=2))
    else:
        if not args.server or not args.database:
            parser.error("Loading requires --server and --database.")
        print(json.dumps({"source_sql_counts": load(
            args.server, args.database, args.folder, manifest_sizes
        )}, indent=2))
