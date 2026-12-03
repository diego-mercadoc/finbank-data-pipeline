"""Run FinBank on Azure and keep validated step results for resuming the same batch."""

import argparse
import json
from pathlib import Path
import subprocess
import sys


def run(profile, evidence_dir):
    evidence_dir.mkdir(parents=True, exist_ok=True)
    infra = Path(__file__).resolve().parents[1] / "infra"
    bronze = evidence_dir / "bronze.json"
    stage = evidence_dir / "stage.json"
    medallion = evidence_dir / "medallion.json"
    export = evidence_dir / "export.json"

    def execute(script, *args):
        subprocess.run([sys.executable, str(infra / script), *map(str, args)], check=True)

    def read(file):
        return json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}

    source = read(bronze)
    schema = "origen_dev" if profile == "dev" else "origen"
    if source and source.get("schema") != schema:
        raise ValueError("Use a separate evidence directory for each profile and batch.")
    if not source.get("checkpointAdvanced"):
        execute("azure_bronze.py", "--schema", schema, "--evidence", bronze)
        source = read(bronze)
    if not source["rowsCopied"]:
        print("No new source rows. The current Silver and Gold publication is still available.")
        return

    staged = read(stage)
    if staged and staged.get("bronzeRunId") != source["runId"]:
        raise ValueError("Stage evidence belongs to a different Bronze batch.")
    if (staged.get("status") != "Succeeded"
            or sum(row.get("rowsCopied") or 0 for row in staged["copies"]) != source["rowsCopied"]):
        execute("azure_stage.py", "--bronze", bronze, "--evidence", stage)
    if not read(medallion).get("publicationCommitted"):
        execute("azure_medallion.py", "--profile", profile, "--evidence", medallion)
    published = read(export)
    expected = read(medallion)["counts"]
    if (published.get("status") != "Succeeded"
            or published.get("rowsCopied") != sum(expected.values())
            or published.get("filesWritten") != len(expected)):
        execute("azure_export.py", "--validation", medallion, "--evidence", export)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("dev", "full"), required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    args = parser.parse_args()
    run(args.profile, args.evidence_dir)
