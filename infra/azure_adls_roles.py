"""Verify container-scoped Gold read access using a dedicated Azure managed identity."""

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from azure_bronze import FACTORY, GROUP, STORAGE, Factory, cli, expr, monitor


IDENTITY = "id-finbank-analista-dev"
PIPELINE = "FinBankVerificarAccesoAdls"
CREDENTIAL = "FinBankAnalistaAdls"
LAYERS = ("bronze", "silver", "gold")


def configure():
    api = Factory()
    identity = json.loads(cli("identity", "create", "--resource-group", GROUP, "--name", IDENTITY,
                              "--location", "centralus", "-o", "json"))
    provider_scope = api.base.removeprefix("https://management.azure.com").split("/Microsoft.DataFactory/")[0]
    scope = f"{provider_scope}/Microsoft.Storage/storageAccounts/{STORAGE}/blobServices/default/containers/gold"
    principal = identity["principalId"]
    matches = cli("role", "assignment", "list", "--scope", scope, "--assignee-object-id", principal,
                  "--query", "[?roleDefinitionName=='Storage Blob Data Reader'] | length(@)", "-o", "tsv")
    if matches == "0":
        cli("role", "assignment", "create", "--assignee-object-id", principal, "--assignee-principal-type",
            "ServicePrincipal", "--role", "Storage Blob Data Reader", "--scope", scope, "-o", "none")

    factory = api.session.get(api.base, params={"api-version": "2018-06-01"}, timeout=40)
    factory.raise_for_status()
    old = factory.json()["identity"]
    identities = {key: {} for key in old.get("userAssignedIdentities", {})}
    identities[identity["id"]] = {}
    response = api.session.patch(api.base, params={"api-version": "2018-06-01"}, timeout=40,
        json={"identity": {"type": "SystemAssigned,UserAssigned", "userAssignedIdentities": identities}})
    response.raise_for_status()
    if response.json()["identity"]["principalId"] != old["principalId"]:
        raise RuntimeError("The existing Data Factory identity changed.")

    api.request("PUT", f"credentials/{CREDENTIAL}", {"properties": {
        "type": "ManagedIdentity", "typeProperties": {"resourceId": identity["id"]},
    }})
    api.request("PUT", f"linkedservices/{CREDENTIAL}", {"properties": {
        "type": "AzureBlobFS", "typeProperties": {
            "url": f"https://{STORAGE}.dfs.core.windows.net",
            "credential": {"type": "CredentialReference", "referenceName": CREDENTIAL},
        },
    }})
    dataset = f"{CREDENTIAL}Parquet"
    api.request("PUT", f"datasets/{dataset}", {"properties": {
        "type": "Parquet", "parameters": {"layer": {"type": "string"}},
        "linkedServiceName": {"type": "LinkedServiceReference", "referenceName": CREDENTIAL},
        "typeProperties": {"location": {"type": "AzureBlobFSLocation", "fileSystem": expr("@dataset().layer")}},
    }})
    api.request("PUT", f"pipelines/{PIPELINE}", {"properties": {
        "activities": [{
            "name": f"Listar_{layer}", "type": "GetMetadata", "policy": {"timeout": "0.00:05:00"},
            "typeProperties": {
                "dataset": {"type": "DatasetReference", "referenceName": dataset, "parameters": {"layer": layer}},
                "storeSettings": {"type": "AzureBlobFSReadSettings"}, "fieldList": ["childItems"],
            },
        } for layer in LAYERS],
    }})
    print(f"Managed identity {IDENTITY} and Data Factory credential are ready.")


def verify(evidence):
    api = Factory()
    started = datetime.now(timezone.utc)
    run_id = api.request("POST", f"pipelines/{PIPELINE}/createRun", {})["runId"]
    state, _ = monitor(api, run_id, started)
    activity = api.request("POST", f"pipelineruns/{run_id}/queryActivityruns", {
        "lastUpdatedAfter": (started - timedelta(minutes=2)).isoformat(),
        "lastUpdatedBefore": (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(),
    })["value"]
    records = []
    for row in activity:
        message = row.get("error", {}).get("message", "") or ""
        denied = "authorizationpermissionmismatch" in message.lower() or "status code: 403" in message.lower()
        records.append({"layer": row["activityName"].split("_", 1)[-1], "status": row["status"],
                        "permissionDenied": denied, "errorCode": row.get("error", {}).get("errorCode"),
                        "objectsListed": len(row.get("output", {}).get("childItems", []))})
    result = {"identity": IDENTITY, "role": "Storage Blob Data Reader", "roleScope": "gold",
              "runId": run_id, "pipelineStatus": state, "results": records}
    evidence.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    actual = {row["layer"]: (row["status"], row["permissionDenied"]) for row in records}
    expected = {layer: ("Succeeded", False) if layer == "gold" else ("Failed", True) for layer in LAYERS}
    if actual != expected or not any(row["layer"] == "gold" and row["objectsListed"] for row in records):
        raise RuntimeError(f"Unexpected ADLS authorization outcomes for {run_id}. Check activity evidence.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configure", action="store_true")
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    if args.configure:
        configure()
    if args.evidence:
        verify(args.evidence)
    if not (args.configure or args.evidence):
        parser.error("Provide --configure or --evidence.")
