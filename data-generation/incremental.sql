\set ON_ERROR_STOP on
BEGIN;
UPDATE origen."TB_OBLIGACIONES"
SET dias_mora_act = 75, sdo_capital = 3100000
WHERE id_oblig = 1 AND (dias_mora_act, sdo_capital) IS DISTINCT FROM (75, 3100000);

INSERT INTO origen."TB_MOV_FINANCIEROS"
    (id_mov,id_cli,cod_prod,num_cuenta,fec_mov,hra_mov,vr_mov,tip_mov,cod_canal,cod_ciudad,
     cod_estado_mov,id_dispositivo)
SELECT 900001, id_cli, cod_prod, num_cuenta, fec_mov, '11:10:00', 63000, 'INTERES',
       'APP', cod_ciudad, 'APROBADO', id_dispositivo
FROM origen."TB_MOV_FINANCIEROS" WHERE id_mov = 9
ON CONFLICT (id_mov) DO NOTHING;
COMMIT;
