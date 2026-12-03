"""Plan and bootstrap candidate Fabric items by REST. Apply requires a capacity UUID."""

import argparse
import json
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import UUID

ROOT = Path(__file__).resolve().parent
API = "https://api.fabric.microsoft.com"
CREATE_ACTIONS = {"SQLDatabase": "sqlDatabases", "Lakehouse": "lakehouses", "DataPipeline": "dataPipelines"}


def call(token, route, payload=None):
    address = API + route if route.startswith("/") else route
    parsed = urlparse(address)
    if parsed.scheme != "https" or parsed.netloc != "api.fabric.microsoft.com":
        raise ValueError("Unexpected Fabric API endpoint.")
    content = None if payload is None else json.dumps(payload).encode()
    request = Request(address, data=content, headers={"Content-Type": "application/json"})
    request.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        with urlopen(request, timeout=30) as response:
            return response.status, response.headers, json.loads(response.read() or "{}")
    except HTTPError as exc:
        try:
            code = json.loads(exc.read() or "{}").get("errorCode", "unknown")
        except ValueError:
            code = "unknown"
        raise RuntimeError(f"Fabric API {exc.code} ({code}) at {parsed.path}") from None


def list_all(token, route):
    resources = []
    while route:
        _, _, page = call(token, route)
        resources.extend(page.get("value", []))
        route = page.get("continuationUri")
    return resources


def create(token, route, payload):
    status, headers, body = call(token, route, payload)
    if status == 201:
        return body
    if status != 202 or not headers.get("Location"):
        raise RuntimeError(f"Unexpected result when creating {payload['displayName']}")
    poll_at = headers["Location"]
    operation = headers.get("x-ms-operation-id") or poll_at.rstrip("/").split("/")[-1]
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        time.sleep(max(1, int(headers.get("Retry-After", 2))))
        _, headers, state = call(token, poll_at)
        if state.get("status") == "Succeeded":
            return call(token, f"/v1/operations/{operation}/result")[2]
        if state.get("status") in {"Failed", "Cancelled"}:
            raise RuntimeError(f"Fabric operation {operation} {state['status']}")
    raise TimeoutError(f"Fabric operation {operation} remains pending. Check it before retrying.")


def matching(resources, name, kind=None):
    found = [r for r in resources if r.get("displayName") == name]
    if len(found) > 1 or (found and kind and found[0].get("type") != kind):
        raise RuntimeError(f"Existing resource name conflict: {name}")
    return found[0] if found else None


def provision(token, settings, capacity_id):
    capacities = list_all(token, "/v1/capacities")
    capacity = next((c for c in capacities if c["id"] == capacity_id and c["state"] == "Active"), None)
    if capacity is None:
        raise RuntimeError("The requested active capacity is not visible to this account.")
    region = capacity.get("region")
    if settings["region_expected"] and settings["region_expected"] != region:
        raise RuntimeError("Capacity region differs from the selected environment.")
    found = list_all(token, "/v1/workspaces")
    deployed = {"capacity_id": capacity_id, "region": region, "workspaces": {}}
    for alias, items in settings["workspaces"].items():
        name = f"{settings['prefix']}-{alias}"
        workspace = matching(found, name) or create(token, "/v1/workspaces",
                                                   {"displayName": name, "capacityId": capacity_id})
        workspace_id = workspace["id"]
        _, _, workspace = call(token, f"/v1/workspaces/{workspace_id}")
        if workspace.get("capacityId") != capacity_id:
            raise RuntimeError(f"Existing workspace {name} uses another capacity.")
        listing = list_all(token, f"/v1/workspaces/{workspace_id}/items")
        saved = {"id": workspace_id, "name": name, "items": {}}
        for title, kind in items.items():
            prefix = f"/v1/workspaces/{workspace_id}/{CREATE_ACTIONS[kind]}"
            item = matching(listing, title, kind) or create(token, prefix, {"displayName": title})
            saved["items"][title] = {"id": item["id"], "type": kind}
        deployed["workspaces"][alias] = saved
    return deployed


def get_token():
    login = subprocess.run(
        ["az", "account", "get-access-token", "--resource", API, "--query", "accessToken", "-o", "tsv"],
        capture_output=True, text=True, check=False,
    )
    if login.returncode or not login.stdout.strip():
        raise RuntimeError("Sign in with Azure CLI before using Fabric REST.")
    return login.stdout.strip()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "capacities", "apply"))
    parser.add_argument("--environment", choices=("dev", "prod"), default="dev")
    parser.add_argument("--capacity", type=UUID)
    args = parser.parse_args()
    config = json.loads((ROOT / "environments.json").read_text(encoding="utf-8"))[args.environment]
    if args.action == "plan":
        result = config
    elif args.action == "capacities":
        result = list_all(get_token(), "/v1/capacities")
    else:
        if args.capacity is None:
            parser.error("apply requires an active --capacity UUID")
        result = provision(get_token(), config, str(args.capacity))
    print(json.dumps(result, indent=2))
