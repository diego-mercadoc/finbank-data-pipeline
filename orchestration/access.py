"""Execute permissions checks as actual PostgreSQL roles in the demo database."""

import psycopg
from psycopg import sql

CHECKS = (
    ("finbank_analista", "gold.kpis_diarios_cartera", "SELECT count(*) FROM gold.kpis_diarios_cartera", True),
    ("finbank_analista", "bronze.cambios", "SELECT count(*) FROM bronze.cambios", False),
    ("finbank_analista", "silver.clientes", "SELECT count(*) FROM silver.clientes", False),
    ("finbank_analista", "gold.fact_cartera", "UPDATE gold.fact_cartera SET activa=activa WHERE false", False),
    ("finbank_ingeniero", "bronze.cambios", "SELECT count(*) FROM bronze.cambios", True),
    ("finbank_ingeniero", "silver.clientes", "UPDATE silver.clientes SET edad=edad WHERE id_cli=1", True),
    ("finbank_ingeniero", "gold.fact_cartera", "UPDATE gold.fact_cartera SET activa=activa WHERE id_oblig=1", True),
)


def check_access(conn):
    admin = conn.execute("""
        SELECT current_user AS identidad, pg_get_userbyid(datdba)=current_user AS propietario
        FROM pg_database WHERE datname=current_database()
    """).fetchone()
    assert admin["propietario"], "Use the owner of the demo database for the administrator check."
    results = [{"rol": "administrador", "identidad": admin["identidad"], "propietario_bd": True}]
    for role, resource, statement, expected in CHECKS:
        value = None
        try:
            with conn.transaction(force_rollback=True):
                conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                identity = conn.execute("SELECT current_user AS rol").fetchone()["rol"]
                if identity != role:
                    raise AssertionError(f"Unexpected PostgreSQL execution role {identity}")
                row = conn.execute(statement)
                if row.description:
                    value = row.fetchone()["count"]
                else:
                    value = row.rowcount
                    assert value > 0
        except psycopg.errors.InsufficientPrivilege as exc:
            outcome = "denegado"
            sqlstate = exc.sqlstate
        else:
            outcome = "autorizado"
            sqlstate = None
        assert (outcome == "autorizado") == expected, (role, resource, outcome)
        audit = conn.execute("""
            INSERT INTO operacion.accesos_demo(identidad,objeto,resultado)
            VALUES (%s,%s,%s) RETURNING fecha
        """, (role,resource,outcome)).fetchone()
        results.append({"rol": role, "objeto": resource, "accion": statement.split()[0],
                        "resultado": outcome, "sqlstate": sqlstate, "filas": value, **audit})
    return results
