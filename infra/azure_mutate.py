"""Apply the synthetic insert and update used by the Azure incremental demo."""

import argparse
from contextlib import closing
import json

import mssql_python

from azure_sql_auth import CliCredential
from azure_stage import SQL


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", choices=("origen_dev", "origen"), required=True)
    args = parser.parse_args()
    schema = args.schema
    with closing(mssql_python.connect(SQL, autocommit=False, token_provider=CliCredential())) as conn:
        try:
            with closing(conn.cursor()) as cursor:
                cursor.execute(f"""
                    SET NOCOUNT ON; SET XACT_ABORT ON;
                    UPDATE [{schema}].TB_OBLIGACIONES SET dias_mora_act=75, sdo_capital=3100000
                    WHERE id_oblig=1 AND (dias_mora_act<>75 OR sdo_capital<>3100000);
                    DECLARE @actualizaciones int=@@ROWCOUNT;
                    INSERT INTO [{schema}].TB_MOV_FINANCIEROS
                        (id_mov,id_cli,cod_prod,num_cuenta,fec_mov,hra_mov,vr_mov,tip_mov,cod_canal,cod_ciudad,
                         cod_estado_mov,id_dispositivo)
                    SELECT 900001,id_cli,cod_prod,num_cuenta,fec_mov,'11:10:00',63000,'INTERES',
                           'APP',cod_ciudad,'APROBADO',id_dispositivo
                    FROM [{schema}].TB_MOV_FINANCIEROS
                    WHERE id_mov=9 AND NOT EXISTS(
                      SELECT 1 FROM [{schema}].TB_MOV_FINANCIEROS WHERE id_mov=900001
                    );
                    SELECT @actualizaciones,@@ROWCOUNT;
                """)
                changes, inserts = cursor.fetchone()
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    print(json.dumps({"schema": schema, "updates": changes, "inserts": inserts}))
