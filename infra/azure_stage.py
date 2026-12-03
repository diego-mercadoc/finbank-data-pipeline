"""Stage a verified Bronze batch in Azure SQL for cloud transformations."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path

import mssql_python

from azure_bronze import Factory, FIELDS, monitor
from azure_sql_auth import CliCredential

PIPELINE = "FinBankBronzeToStage"
ROOT = Path(__file__).resolve().parents[1]
SQL = ("Server=tcp:finbank-dev-sql-dmc2026.database.windows.net,1433;Database=finbank-origen;"
       "Encrypt=yes;TrustServerCertificate=no;")


def prepare_sql(cursor, schema):
    ddl = (ROOT / "data-generation" / "fabric_schema.sql").read_text(encoding="utf-8").replace("origen", schema)
    # Batches can contain late facts. Referential validation belongs to Silver.
    import re
    ddl = re.sub(r" REFERENCES \w+\.\w+\(\w+\)", "", ddl)
    cursor.execute(ddl)
    for table in FIELDS:
        cursor.execute(f"GRANT SELECT, INSERT, UPDATE ON OBJECT::[{schema}].[{table}] TO [adf-finbank-dev-dmc2026];")


def activity(api, stage, table, columns, directory):
    dataset = f"Stage_{stage}_{table}"
    api.request("PUT", f"datasets/{dataset}", {"properties": {
        "type": "AzureSqlTable",
        "linkedServiceName": {"type": "LinkedServiceReference", "referenceName": "OrigenSqlPrueba"},
        "typeProperties": {"schema": stage, "table": table},
    }})
    return {
        "name": f"Stage_{table}", "type": "Copy", "policy": {"timeout": "0.00:15:00", "retry": 2},
        "inputs": [{"type": "DatasetReference", "referenceName": "FinBankBronzeParquet",
                    "parameters": {"directory": directory, "filename": f"{table}.parquet"}}],
        "outputs": [{"type": "DatasetReference", "referenceName": dataset}],
        "typeProperties": {
            "source": {"type": "ParquetSource", "storeSettings": {"type": "AzureBlobFSReadSettings"}},
            "sink": {"type": "AzureSqlSink", "writeBehavior": "upsert",
                     "upsertSettings": {"useTempDB": True, "keys": [columns[0]]}},
            "translator": {"type": "TabularTranslator", "typeConversion": True, "mappings": [
                {"source": {"name": column}, "sink": {"name": column}} for column in columns
            ]},
        },
    }


def run(bronze, evidence):
    source = json.loads(bronze.read_text(encoding="utf-8"))
    if source["status"] != "Succeeded" or not source["checkpointAdvanced"]:
        raise ValueError("Use evidence from a confirmed Bronze batch.")
    if source.get("transport") != "iso_v2":
        raise ValueError("This SQL staging connector expects ISO date and time strings.")
    stage = {"origen_dev": "stage_dev", "origen": "stage"}[source["schema"]]
    with closing(mssql_python.connect(SQL, autocommit=True, token_provider=CliCredential())) as conn:
        with closing(conn.cursor()) as cursor:
            prepare_sql(cursor, stage)
    api = Factory()
    tasks = [activity(api, stage, table, fields.split(), source["directory"])
             for table, fields in FIELDS.items() if source["expectedByTable"][table]]
    pipeline = f"{PIPELINE}_{stage}"
    api.request("PUT", f"pipelines/{pipeline}", {"properties": {"concurrency": 1, "activities": tasks}})
    started = datetime.now(timezone.utc)
    run_id = api.request("POST", f"pipelines/{pipeline}/createRun", {})["runId"]
    print(f"ADF run {run_id} ({stage})", flush=True)
    state, copies = monitor(api, run_id, started)
    result = {"stage": stage, "bronzeRunId": source["runId"], "runId": run_id, "status": state, "copies": copies}
    evidence.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))
    if state != "Succeeded" or sum(row["rowsCopied"] or 0 for row in copies) != source["rowsCopied"]:
        raise RuntimeError("Bronze-to-stage counts differ or the copy failed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bronze", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    run(args.bronze, args.evidence)
