"""Publish and execute a bounded Azure SQL to Bronze incremental copy in Data Factory."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

import mssql_python
import requests

from azure_sql_auth import CliCredential

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data-generation"))
from generate import FIELDS

GROUP = "rg-finbank-dev"
FACTORY = "adf-finbank-dev-dmc2026"
STORAGE = "stfinbankdevdmc2026"
API_VERSION = "2018-06-01"
PIPELINE = "FinBankBronzeIncremental"
TRANSPORT = "iso_v2"


def cli(*args):
    portable = os.environ.get("FINBANK_AZ_PYTHON")
    executable = [portable, "-IBm", "azure.cli"] if portable else ["az.cmd" if os.name == "nt" else "az"]
    return subprocess.check_output(executable + list(args) + ["--only-show-errors"], text=True).strip()


class Factory:
    def __init__(self):
        subscription = cli("account", "show", "--query", "id", "-o", "tsv")
        token = cli("account", "get-access-token", "--resource", "https://management.azure.com/",
                    "--query", "accessToken", "-o", "tsv")
        self.base = (f"https://management.azure.com/subscriptions/{subscription}/resourceGroups/{GROUP}"
                     f"/providers/Microsoft.DataFactory/factories/{FACTORY}")
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {token}"

    def request(self, method, path, body=None):
        response = self.session.request(method, self.base + "/" + path, params={"api-version": API_VERSION},
                                        json=body, timeout=40)
        if not response.ok:
            error = response.json().get("error", {})
            raise RuntimeError(f"ADF {method} {path}: {response.status_code} {error.get('code')}: "
                               f"{error.get('message')}")
        return response.json() if response.content else {}


def expr(value):
    return {"type": "Expression", "value": value}


def publish(api):
    api.request("PUT", "datasets/FinBankSource", {"properties": {
        "type": "AzureSqlTable",
        "linkedServiceName": {"type": "LinkedServiceReference", "referenceName": "OrigenSqlPrueba"},
    }})
    api.request("PUT", "datasets/FinBankBronzeParquet", {"properties": {
        "type": "Parquet",
        "linkedServiceName": {"type": "LinkedServiceReference", "referenceName": "AdlsBronzePrueba"},
        "parameters": {"directory": {"type": "string"}, "filename": {"type": "string"}},
        "typeProperties": {"compressionCodec": "snappy", "location": {
            "type": "AzureBlobFSLocation", "fileSystem": "bronze", "folderPath": expr("@dataset().directory"),
            "fileName": expr("@dataset().filename"),
        }},
    }})
    copy = {
        "name": "CopiarTabla", "type": "Copy", "policy": {"timeout": "0.00:15:00", "retry": 2},
        "inputs": [{"type": "DatasetReference", "referenceName": "FinBankSource"}],
        "outputs": [{"type": "DatasetReference", "referenceName": "FinBankBronzeParquet", "parameters": {
            "directory": expr("@pipeline().parameters.directory"),
            "filename": expr("@concat(item().name,'.parquet')"),
        }}],
        "typeProperties": {
            "source": {"type": "AzureSqlSource", "sqlReaderQuery": expr("@item().query")},
            "sink": {"type": "ParquetSink", "storeSettings": {"type": "AzureBlobFSWriteSettings"}},
        },
    }
    api.request("PUT", f"pipelines/{PIPELINE}", {"properties": {
        "concurrency": 1, "parameters": {"directory": {"type": "string"}, "tables": {"type": "array"}},
        "activities": [{"name": "TablasOrigen", "type": "ForEach", "typeProperties": {
            "items": expr("@pipeline().parameters.tables"), "batchCount": 3, "activities": [copy],
        }}],
    }})


def setup(cursor, schema):
    cursor.execute("""
        IF SCHEMA_ID(N'operacion') IS NULL EXEC(N'CREATE SCHEMA operacion');
        IF OBJECT_ID(N'operacion.bronze_cursor',N'U') IS NULL
            CREATE TABLE operacion.bronze_cursor (
                esquema sysname NOT NULL PRIMARY KEY, siguiente binary(8) NOT NULL
            );
    """)
    for table in FIELDS:
        cursor.execute(f"""
            IF COL_LENGTH(N'{schema}.{table}',N'revision_ingesta') IS NULL
                ALTER TABLE [{schema}].[{table}] ADD revision_ingesta rowversion NOT NULL;
            GRANT SELECT ON OBJECT::[{schema}].[{table}] TO [adf-finbank-dev-dmc2026];
        """)


def monitor(api, run_id, started, keep_alive=None, timeout_seconds=900):
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        run = api.request("GET", f"pipelineruns/{run_id}")
        if run["status"] in {"Succeeded", "Failed", "Cancelled"}:
            body = {"lastUpdatedAfter": (started - timedelta(minutes=2)).isoformat(),
                    "lastUpdatedBefore": (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat()}
            rows = api.request("POST", f"pipelineruns/{run_id}/queryActivityruns", body)["value"]
            copies = []
            for row in rows:
                if row.get("activityType") == "Copy":
                    copies.append({"name": row["activityName"], "status": row["status"], **{
                        key: row.get("output", {}).get(key)
                        for key in ("rowsRead", "rowsCopied", "filesWritten")
                    }, "errorCode": row.get("error", {}).get("errorCode"),
                       "errorMessage": row.get("error", {}).get("message")})
            return run["status"], copies
        if keep_alive is not None:
            keep_alive()
        time.sleep(8)
    raise TimeoutError(f"ADF run {run_id} still in progress; inspect it before retrying.")


def execute(api, cursor, schema, evidence):
    checkpoint_key = f"{schema}_{TRANSPORT}"
    cursor.execute(f"""
        DECLARE @result int;
        EXEC @result=sys.sp_getapplock @Resource=N'finbank-bronze-{schema}',
            @LockMode='Exclusive',@LockOwner='Session',@LockTimeout=0;
        IF @result<0 THROW 51000, 'Another Bronze execution is active.',1;
    """)
    cursor.execute("SELECT CONVERT(varchar(18),siguiente,1) FROM operacion.bronze_cursor WHERE esquema=?", (checkpoint_key,))
    previous = cursor.fetchone()
    low = previous[0] if previous else "0x0000000000000000"
    cursor.execute("SELECT CONVERT(varchar(18),MIN_ACTIVE_ROWVERSION(),1)")
    high = cursor.fetchone()[0]
    started = datetime.now(timezone.utc)
    lot = str(uuid4())
    directory = f"{schema}/{TRANSPORT}/{started:%Y/%m/%d}/{lot}"
    tables, counts = [], {}
    for table, fields in FIELDS.items():
        where = f"revision_ingesta >= {low} AND revision_ingesta < {high}"
        cursor.execute(f"SELECT count_big(*) FROM [{schema}].[{table}] WHERE {where}")
        counts[table] = cursor.fetchone()[0]
        if counts[table]:
            projection = ",".join(
                f"CONVERT(char(10),[{col}],23) AS [{col}]" if col.startswith("fec_")
                else f"CONVERT(char(8),[{col}],108) AS [{col}]" if col.startswith("hra_")
                else f"[{col}]" for col in fields.split()
            )
            query = (
                f"SELECT {projection}, convert(varchar(18),revision_ingesta,1) AS revision_ingesta, "
                f"cast('{started:%Y-%m-%dT%H:%M:%S}' AS datetime2(0)) AS ingestado_en, "
                f"'azure_sql' AS sistema_origen, '{lot}' AS lote FROM [{schema}].[{table}] WHERE {where}"
            )
            tables.append({"name": table, "query": query})
    params = {"directory": directory, "tables": tables}
    run_id = api.request("POST", f"pipelines/{PIPELINE}/createRun", params)["runId"]
    print(f"ADF run {run_id} ({schema}, {sum(counts.values())} expected rows)", file=sys.stderr, flush=True)
    def keep_lock():
        cursor.execute('SELECT 1')
        cursor.fetchone()

    state, copies = monitor(api, run_id, started, keep_lock)
    observed = sum((item["rowsCopied"] or 0) for item in copies)
    files = sum((item["filesWritten"] or 0) for item in copies)
    verified = state == "Succeeded" and observed == sum(counts.values()) and files == len(tables)
    result = {"schema": schema, "transport": TRANSPORT, "startedUtc": started.isoformat(), "runId": run_id, "status": state,
              "lower": low, "upperExclusive": high, "directory": directory, "expectedByTable": counts,
              "rowsCopied": observed, "filesWritten": files, "checkpointAdvanced": verified, "copies": copies}
    if verified:
        cursor.execute("""
            MERGE operacion.bronze_cursor WITH (HOLDLOCK) AS target
            USING (SELECT ? AS esquema,CONVERT(binary(8),?,1) AS siguiente) AS source
            ON target.esquema=source.esquema
            WHEN MATCHED THEN UPDATE SET siguiente=source.siguiente
            WHEN NOT MATCHED THEN INSERT (esquema,siguiente) VALUES (source.esquema,source.siguiente);
        """, (checkpoint_key, high))
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))
    if not verified:
        raise RuntimeError("ADF run or counts failed. The checkpoint was preserved.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", choices=("origen_dev", "origen"), required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    factory = Factory()
    if args.publish:
        publish(factory)
    connstr = ("Server=tcp:finbank-dev-sql-dmc2026.database.windows.net,1433;Database=finbank-origen;"
               "Encrypt=yes;TrustServerCertificate=no;")
    with closing(mssql_python.connect(connstr, autocommit=True, token_provider=CliCredential())) as conn:
        with closing(conn.cursor()) as cursor:
            setup(cursor, args.schema)
            execute(factory, cursor, args.schema, args.evidence)
