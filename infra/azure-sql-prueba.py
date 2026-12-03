"""Apply the narrowly scoped SQL grant using the signed-in Azure CLI session."""

import argparse
from contextlib import closing
from pathlib import Path

import mssql_python
from azure_sql_auth import CliCredential


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    statement = (
        Path(__file__).resolve().parents[1] / "data-generation" / "azure_adf_prueba_permisos.sql"
    ).read_text(encoding="utf-8")
    connection = (
        "Server=tcp:finbank-dev-sql-dmc2026.database.windows.net,1433;"
        "Database=finbank-origen;Encrypt=yes;TrustServerCertificate=no;"
    )
    with closing(mssql_python.connect(connection, token_provider=CliCredential())) as conn:
        with closing(conn.cursor()) as cursor:
            if args.apply:
                cursor.execute(statement)
            cursor.execute("SELECT id, marcador, revision FROM origen.PRUEBA_CONEXION ORDER BY id")
            rows = [tuple(row) for row in cursor.fetchall()]
            if rows != [(1, "cambio_sintetico", 2)]:
                raise RuntimeError("The synthetic row did not match the expected values.")
        if args.apply:
            conn.commit()
    print("SQL source verified" + (" and ADF read grant applied." if args.apply else "."))
