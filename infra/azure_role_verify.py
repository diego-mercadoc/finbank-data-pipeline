"""Check actual Azure SQL authorization under a low-privilege test principal."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path

import mssql_python

from azure_sql_auth import CliCredential
from azure_stage import SQL


def verify(profile, output):
    suffix = "_dev" if profile == "dev" else ""
    stage, silver, gold = (name + suffix for name in ("stage", "silver", "gold"))
    principal = f"finbank_analista{suffix}"
    checks = (
        (f"{gold}.kpis_diarios_cartera", "SELECT", True),
        (f"{stage}.TB_MOV_FINANCIEROS", "SELECT", False),
        (f"{silver}.movimientos", "SELECT", False),
        (f"{gold}.kpis_diarios_cartera", "UPDATE", False),
    )
    results = []
    with closing(mssql_python.connect(SQL, autocommit=True, token_provider=CliCredential())) as conn:
        with closing(conn.cursor()) as cur:
            cur.execute(f"""
                IF DATABASE_PRINCIPAL_ID(N'{principal}') IS NULL
                    CREATE USER [{principal}] WITHOUT LOGIN;
                GRANT SELECT ON SCHEMA::[{gold}] TO [{principal}];
                DENY SELECT ON SCHEMA::[{stage}] TO [{principal}];
                DENY SELECT ON SCHEMA::[{silver}] TO [{principal}];
            """)
            cur.execute(f"EXECUTE AS USER=N'{principal}';")
            try:
                cur.execute("SELECT USER_NAME();")
                if cur.fetchone()[0] != principal:
                    raise RuntimeError("The expected analyst identity did not execute.")
                for target, action, permitted in checks:
                    command = (f"SELECT COUNT_BIG(*) FROM {target}" if action == "SELECT"
                               else f"UPDATE {target} SET cartera_cop=cartera_cop WHERE 1=0")
                    try:
                        cur.execute(command)
                        count = cur.fetchone()[0] if action == "SELECT" else cur.rowcount
                    except mssql_python.Error as exc:
                        error = str(exc)
                        if "permission was denied" not in error.lower():
                            raise
                        actual, count = False, None
                    else:
                        actual = True
                    if actual != permitted:
                        raise RuntimeError(f"{principal} on {target}: permission result was {actual}.")
                    results.append({"object": target, "action": action, "allowed": actual, "rows": count})
            finally:
                cur.execute("REVERT;")
    evidence = {"entorno": "Azure SQL", "fecha_utc": datetime.now(timezone.utc).isoformat(),
                "rol": principal, "mecanismo": "EXECUTE AS USER", "resultados": results}
    output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("dev", "full"), required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    verify(args.profile, args.evidence)
