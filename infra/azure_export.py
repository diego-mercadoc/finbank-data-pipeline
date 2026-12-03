"""Publish validated Azure SQL Silver and Gold tables into private ADLS containers."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path

import mssql_python

from azure_bronze import Factory, cli, expr, monitor, GROUP, FACTORY, STORAGE
from azure_medallion import LAYERS
from azure_sql_auth import CliCredential
from azure_stage import SQL


def grant_storage():
    subscription = cli("account", "show", "--query", "id", "-o", "tsv")
    root = f"/subscriptions/{subscription}/resourceGroups/{GROUP}/providers"
    principal_id = cli("resource", "show", "--ids", f"{root}/Microsoft.DataFactory/factories/{FACTORY}",
                       "--query", "identity.principalId", "-o", "tsv")
    if not principal_id:
        raise RuntimeError("Data Factory does not have a managed identity.")
    for layer in LAYERS:
        scope = f"{root}/Microsoft.Storage/storageAccounts/{STORAGE}/blobServices/default/containers/{layer}"
        count = cli("role", "assignment", "list", "--scope", scope, "--assignee-object-id", principal_id,
                    "--query", "[?roleDefinitionName=='Storage Blob Data Contributor'] | length(@)", "-o", "tsv")
        if count == "0":
            cli("role", "assignment", "create", "--assignee-object-id", principal_id,
                "--assignee-principal-type", "ServicePrincipal", "--role", "Storage Blob Data Contributor",
                "--scope", scope, "-o", "none")


def export(validation, evidence, grant):
    validated = json.loads(validation.read_text(encoding="utf-8"))
    if not validated["publicationCommitted"] or not all(check["passed"] for check in validated["checks"]):
        raise ValueError("Export requires committed, validated medallion data.")
    if grant:
        grant_storage()
    profile = validated["profile"]
    suffix = {"dev": "_dev", "full": ""}[profile]
    with closing(mssql_python.connect(SQL, autocommit=True, token_provider=CliCredential())) as conn:
        with closing(conn.cursor()) as cursor:
            for layer in LAYERS:
                cursor.execute(f"GRANT SELECT ON SCHEMA::[{layer}{suffix}] TO [adf-finbank-dev-dmc2026];")
    api = Factory()
    api.request("PUT", "datasets/FinBankPublishedParquet", {"properties": {
        "type": "Parquet",
        "linkedServiceName": {"type": "LinkedServiceReference", "referenceName": "AdlsBronzePrueba"},
        "parameters": {name: {"type": "string"} for name in ("layer", "directory", "filename")},
        "typeProperties": {"compressionCodec": "snappy", "location": {
            "type": "AzureBlobFSLocation", "fileSystem": expr("@dataset().layer"),
            "folderPath": expr("@dataset().directory"), "fileName": expr("@dataset().filename"),
        }},
    }})
    items = [{"query": f"SELECT * FROM [{layer}{suffix}].[{table}]", "layer": layer, "name": table}
             for layer, tables in LAYERS.items() for table in tables]
    copy = {
        "name": "ExportarTabla", "type": "Copy", "policy": {"timeout": "0.00:15:00", "retry": 2},
        "inputs": [{"type": "DatasetReference", "referenceName": "FinBankSource"}],
        "outputs": [{"type": "DatasetReference", "referenceName": "FinBankPublishedParquet", "parameters": {
            "layer": expr("@item().layer"), "directory": expr("@pipeline().parameters.directory"),
            "filename": expr("@concat(item().name,'.parquet')"),
        }}],
        "typeProperties": {
            "source": {"type": "AzureSqlSource", "sqlReaderQuery": expr("@item().query")},
            "sink": {"type": "ParquetSink", "storeSettings": {"type": "AzureBlobFSWriteSettings"}},
        },
    }
    name = "FinBankPublicarSilverGold"
    api.request("PUT", f"pipelines/{name}", {"properties": {
        "concurrency": 1, "parameters": {"directory": {"type": "string"}, "tables": {"type": "array"}},
        "activities": [{"name": "TablasValidadas", "type": "ForEach", "typeProperties": {
            "items": expr("@pipeline().parameters.tables"), "batchCount": 3, "activities": [copy],
        }}],
    }})
    started = datetime.now(timezone.utc)
    directory = f"{profile}/{started:%Y/%m/%d/%H%M%S}"
    run_id = api.request("POST", f"pipelines/{name}/createRun", {"directory": directory, "tables": items})["runId"]
    state, copies = monitor(api, run_id, started)
    row_total = sum(row["rowsCopied"] or 0 for row in copies)
    files = sum(row["filesWritten"] or 0 for row in copies)
    result = {"profile": profile, "runId": run_id, "status": state, "directory": directory,
              "rowsCopied": row_total, "filesWritten": files, "copies": copies}
    evidence.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))
    if state != "Succeeded" or row_total != sum(validated["counts"].values()) or files != len(items):
        raise RuntimeError("Layer export failed or counts did not match.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--grant", action="store_true")
    args = parser.parse_args()
    export(args.validation, args.evidence, args.grant)
