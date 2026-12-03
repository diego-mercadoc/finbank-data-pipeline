"""Build and validate Azure SQL Silver and Gold from staged Bronze Parquet rows."""

import argparse
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path

import mssql_python

from azure_sql_auth import CliCredential
from azure_stage import ROOT, SQL
from azure_bronze import FIELDS

CHECKS = (
    ("movimientos_unicos", "SELECT COUNT_BIG(*)-COUNT_BIG(DISTINCT id_mov) FROM __GOLD__.fact_transacciones", 0),
    ("obligaciones_unicas", "SELECT COUNT_BIG(*)-COUNT_BIG(DISTINCT id_oblig) FROM __GOLD__.fact_cartera", 0),
    ("movimientos_referencias", """SELECT COUNT_BIG(*) FROM __GOLD__.fact_transacciones t
        LEFT JOIN __GOLD__.dim_clientes c ON c.id_cli=t.id_cli
        LEFT JOIN __GOLD__.dim_productos p ON p.cod_prod=t.cod_prod
        WHERE c.id_cli IS NULL OR p.cod_prod IS NULL""", 0),
    ("montos_positivos", "SELECT COUNT_BIG(*) FROM __GOLD__.fact_transacciones WHERE monto_cop<=0", 0),
    ("mora_rango", "SELECT COUNT_BIG(*) FROM __GOLD__.kpis_diarios_cartera WHERE tasa_mora_pct NOT BETWEEN 0 AND 100", 0),
    ("cuarentena_semilla", """SELECT COUNT_BIG(*) FROM __SILVER__.rechazos WHERE tabla='TB_MOV_FINANCIEROS'
        AND ((clave=10 AND motivo='fecha_fuera_de_rango') OR (clave=11 AND motivo='monto_no_positivo')
          OR (clave=12 AND motivo='canal_desconocido'))""", 3),
    ("fraude_semilla", "SELECT COUNT_BIG(*) FROM __GOLD__.fact_transacciones WHERE id_mov=9 AND ind_sospechoso=1 AND horario_habil=0", 1),
    ("gold_sin_pii_directa", """SELECT COUNT_BIG(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA='__GOLD__'
        AND COLUMN_NAME IN ('nomb_cli','apell_cli','num_doc','fec_nac','num_cuenta','id_dispositivo')""", 0),
    ("cltv_conciliado", """SELECT COUNT_BIG(*) FROM __GOLD__.fact_rentabilidad_cliente a WHERE id_cli=1
        AND a.cltv_12m_cop<>(SELECT SUM(b.ingreso_total_cop) FROM __GOLD__.fact_rentabilidad_cliente b
        WHERE b.id_cli=a.id_cli AND b.periodo BETWEEN DATEADD(month,-11,a.periodo) AND a.periodo)""", 0),
)
LAYERS = {
    "silver": ("clientes", "productos", "sucursales", "movimientos", "obligaciones", "comisiones", "rechazos"),
    "gold": ("dim_clientes", "dim_productos", "dim_geografia", "dim_canal", "fact_transacciones",
             "fact_cartera", "fact_rentabilidad_cliente", "kpis_diarios_cartera",
             "agregado_regulatorio_diario", "cuentas_activas_por_producto", "perfil_comercial"),
}


def run(profile, evidence):
    suffix = "_dev" if profile == "dev" else ""
    stage, silver, gold = (name + suffix for name in ("stage", "silver", "gold"))
    config = json.loads((ROOT / "data-generation" / "config.json").read_text(encoding="utf-8"))
    replacements = {
        "__STAGE__": stage, "__SILVER__": silver, "__GOLD__": gold,
        "__START__": date.fromisoformat(config["start"]).isoformat(),
        "__CUT__": date.fromisoformat(config["as_of"]).isoformat(),
        "__COP_USD__": str(Decimal(str(config["synthetic_cop_per_usd"]))),
        "__RATES__": ",".join(str(Decimal(str(rate))) for rate in config["provision_rates"]),
    }

    def render(statement):
        for key, value in replacements.items():
            statement = statement.replace(key, value)
        return statement

    sql = (ROOT / "pipelines" / "azure-silver-gold.sql").read_text(encoding="utf-8")
    result = {"profile": profile, "startedUtc": datetime.now(timezone.utc).isoformat(), "checks": [],
              "publicationCommitted": False}
    with closing(mssql_python.connect(SQL, autocommit=False, token_provider=CliCredential())) as conn:
        try:
            with closing(conn.cursor()) as cur:
                cur.execute(f"""
                    SET NOCOUNT ON; SET XACT_ABORT ON; IF @@TRANCOUNT = 0 BEGIN TRANSACTION;
                    DECLARE @lock int;
                    EXEC @lock=sys.sp_getapplock @Resource=N'finbank-medallion-{profile}',
                        @LockMode='Exclusive',@LockOwner='Transaction',@LockTimeout=10000;
                    IF @lock<0 THROW 51000, 'Cannot acquire medallion lock.',1;
                """)
                for batch in render(sql).split("\nGO\n"):
                    cur.execute(batch)
                for name, statement, expected in CHECKS:
                    cur.execute(render(statement))
                    observed = cur.fetchone()[0]
                    result["checks"].append({"check": name, "observed": observed, "expected": expected,
                                             "passed": observed == expected})
                if not all(check["passed"] for check in result["checks"]):
                    raise RuntimeError("At least one cloud SQL quality check failed.")
                counts = {}
                for layer, tables in LAYERS.items():
                    schema = layer + suffix
                    for table in tables:
                        cur.execute(f"SELECT COUNT_BIG(*) FROM [{schema}].[{table}]")
                        counts[f"{layer}.{table}"] = cur.fetchone()[0]
                result["counts"] = counts
                result["nulls"] = {}
                for table, names in FIELDS.items():
                    fields = names.split()
                    null_sums = ", ".join(
                        f"SUM(CONVERT(bigint,CASE WHEN [{field}] IS NULL THEN 1 ELSE 0 END))" for field in fields
                    )
                    cur.execute(f"SELECT COUNT_BIG(*),{null_sums} FROM [{stage}].[{table}]")
                    total, *nulls = cur.fetchone()
                    result["nulls"][table] = {
                        "rows": total,
                        "columns": {column: {"nulls": observed or 0,
                                             "ratio": round((observed or 0) / total, 6) if total else None}
                                    for column, observed in zip(fields, nulls)},
                    }
                cur.execute(f"SELECT tabla,clave,motivo FROM [{silver}].rechazos ORDER BY tabla,clave")
                result["rejects"] = [dict(zip(("tabla", "clave", "motivo"), row)) for row in cur.fetchall()]
                cur.execute(f"""SELECT fecha,cod_prod,segmento,ciudad,obligaciones_activas,
                    cartera_cop,cartera_mora_cop,tasa_mora_pct,clientes_mora FROM [{gold}].kpis_diarios_cartera k
                    WHERE EXISTS(SELECT 1 FROM [{gold}].fact_cartera f WHERE f.id_oblig=1 AND f.fecha=k.fecha
                        AND f.cod_prod=k.cod_prod AND f.segmento=k.segmento AND f.ciudad=k.ciudad)""")
                columns = [col[0] for col in cur.description]
                result["kpi_obligacion_1"] = [dict(zip(columns, row)) for row in cur.fetchall()]
            conn.commit()
            result["publicationCommitted"] = True
        except Exception as exc:
            conn.rollback()
            result["error"] = str(exc)
            raise
        finally:
            result["finishedUtc"] = datetime.now(timezone.utc).isoformat()
            evidence.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str) + "\n",
                                encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("dev", "full"), required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    run(args.profile, args.evidence)
