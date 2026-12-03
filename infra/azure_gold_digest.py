"""Capture deterministic SHA-256 digests of the three Azure SQL Gold facts."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path

import mssql_python

from azure_sql_auth import CliCredential
from azure_stage import SQL


FACTS = {
    "fact_transacciones": "fecha,id_mov",
    "fact_cartera": "fecha,id_oblig",
    "fact_rentabilidad_cliente": "periodo,id_cli",
}


def capture(profile, evidence):
    schema = "gold_dev" if profile == "dev" else "gold"
    result = {"profile": profile, "timestampUtc": datetime.now(timezone.utc).isoformat(), "facts": {}}
    with closing(mssql_python.connect(SQL, autocommit=False, token_provider=CliCredential())) as conn:
        with closing(conn.cursor()) as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE; SET NOCOUNT ON;")
            for fact, order in FACTS.items():
                cursor.execute(f"""SELECT COUNT_BIG(*),
                    CONVERT(varchar(64),HASHBYTES('SHA2_256',(
                        SELECT * FROM [{schema}].[{fact}] ORDER BY {order}
                        FOR JSON PATH,INCLUDE_NULL_VALUES
                    )),2) FROM [{schema}].[{fact}];""")
                rows, digest = cursor.fetchone()
                result["facts"][fact] = {"rows": rows, "sha256": digest}
        conn.commit()
    evidence.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("dev", "full"), required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    capture(args.profile, args.evidence)
