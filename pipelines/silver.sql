-- Materialize the latest image for every business key. Revisions remain in Bronze.
CREATE TEMP TABLE entrada ON COMMIT DROP AS SELECT * FROM bronze.vigentes;
CREATE INDEX ON entrada(tabla, clave);

CREATE TEMP TABLE clientes ON COMMIT DROP AS
SELECT e.revision, r.*,
       CASE WHEN r.id_cli IS NULL OR r.nomb_cli IS NULL OR r.apell_cli IS NULL OR
            r.num_doc IS NULL OR r.fec_nac IS NULL OR r.fec_alta IS NULL OR r.ciudad_res IS NULL OR
            r.depto_res IS NULL OR r.cod_segmento IS NULL OR r.estado_cli IS NULL
            THEN 'cliente_obligatorio_nulo'
            WHEN r.fec_nac >= r.fec_alta THEN 'cliente_fechas_inconsistentes'
            WHEN r.cod_segmento NOT IN ('B','S','P','E') THEN 'segmento_desconocido' END AS motivo
FROM entrada e CROSS JOIN LATERAL jsonb_populate_record(NULL::origen."TB_CLIENTES_CORE", e.imagen) r
WHERE e.tabla='TB_CLIENTES_CORE';

CREATE TEMP TABLE productos ON COMMIT DROP AS
SELECT e.revision, r.*,
       CASE WHEN r.cod_prod IS NULL OR r.desc_prod IS NULL OR r.tip_prod IS NULL OR
            r.tasa_ea IS NULL OR r.estado_prod IS NULL THEN 'producto_obligatorio_nulo'
            WHEN r.tip_prod NOT IN ('CREDITO','AHORRO','TRANSACCIONAL') OR r.tasa_ea < 0
            THEN 'producto_fuera_de_dominio' END AS motivo
FROM entrada e CROSS JOIN LATERAL jsonb_populate_record(NULL::origen."TB_PRODUCTOS_CAT", e.imagen) r
WHERE e.tabla='TB_PRODUCTOS_CAT';

CREATE TEMP TABLE sucursales ON COMMIT DROP AS
SELECT e.revision, r.*,
       CASE WHEN r.cod_suc IS NULL OR r.nom_suc IS NULL OR r.tip_punto IS NULL OR r.ciudad IS NULL
                 OR r.depto IS NULL OR r.activo IS NULL THEN 'sucursal_obligatorio_nulo'
            WHEN abs(r.latitud)>90 OR abs(r.longitud)>180 THEN 'coordenada_invalida' END AS motivo
FROM entrada e CROSS JOIN LATERAL jsonb_populate_record(NULL::origen."TB_SUCURSALES_RED", e.imagen) r
WHERE e.tabla='TB_SUCURSALES_RED';

CREATE INDEX ON clientes(id_cli);
CREATE INDEX ON productos(cod_prod);

CREATE TEMP TABLE movimientos ON COMMIT DROP AS
SELECT e.revision, r.*,
       CASE WHEN r.id_mov IS NULL OR r.id_cli IS NULL OR r.cod_prod IS NULL OR r.fec_mov IS NULL OR
                 r.hra_mov IS NULL OR r.vr_mov IS NULL OR r.cod_ciudad IS NULL OR r.num_cuenta IS NULL
                 OR r.tip_mov IS NULL OR r.cod_canal IS NULL OR r.cod_estado_mov IS NULL
            THEN 'movimiento_obligatorio_nulo'
            WHEN c.id_cli IS NULL OR p.cod_prod IS NULL THEN 'referencia_invalida'
            WHEN r.fec_mov < %(fecha_inicio)s OR r.fec_mov > %(fecha_corte)s THEN 'fecha_fuera_de_rango'
            WHEN r.vr_mov <= 0 THEN 'monto_no_positivo'
            WHEN r.cod_canal NOT IN ('APP','WEB','CORRESPONSAL') THEN 'canal_desconocido'
            WHEN r.tip_mov NOT IN ('PAGO','TRANSFERENCIA','INTERES','INCENTIVO','RECARGA')
                 OR r.cod_estado_mov NOT IN ('APROBADO','RECHAZADO')
            THEN 'movimiento_fuera_de_dominio' END AS motivo
FROM entrada e CROSS JOIN LATERAL jsonb_populate_record(NULL::origen."TB_MOV_FINANCIEROS", e.imagen) r
LEFT JOIN clientes c ON c.id_cli=r.id_cli AND c.motivo IS NULL
LEFT JOIN productos p ON p.cod_prod=r.cod_prod AND p.motivo IS NULL
WHERE e.tabla='TB_MOV_FINANCIEROS';

CREATE TEMP TABLE obligaciones ON COMMIT DROP AS
SELECT e.revision, r.*,
       CASE WHEN r.id_oblig IS NULL OR r.id_cli IS NULL OR r.cod_prod IS NULL OR
                 r.sdo_capital IS NULL OR r.dias_mora_act IS NULL OR r.vr_aprobado IS NULL OR
                 r.vr_desembolsado IS NULL OR r.vr_cuota IS NULL OR r.num_cuotas_pend IS NULL OR
                 r.fec_desembolso IS NULL OR r.fec_venc IS NULL THEN 'obligacion_obligatorio_nulo'
            WHEN c.id_cli IS NULL OR p.cod_prod IS NULL THEN 'referencia_invalida'
            WHEN r.sdo_capital < 0 OR r.dias_mora_act < 0 OR r.num_cuotas_pend < 0 OR
                 r.fec_venc < r.fec_desembolso OR r.vr_desembolsado > r.vr_aprobado
            THEN 'obligacion_inconsistente' END AS motivo
FROM entrada e CROSS JOIN LATERAL jsonb_populate_record(NULL::origen."TB_OBLIGACIONES", e.imagen) r
LEFT JOIN clientes c ON c.id_cli=r.id_cli AND c.motivo IS NULL
LEFT JOIN productos p ON p.cod_prod=r.cod_prod AND p.motivo IS NULL
WHERE e.tabla='TB_OBLIGACIONES';

CREATE TEMP TABLE comisiones ON COMMIT DROP AS
SELECT e.revision, r.*,
       CASE WHEN r.id_comision IS NULL OR r.id_cli IS NULL OR r.cod_prod IS NULL OR
                 r.fec_cobro IS NULL OR r.vr_comision IS NULL OR r.tip_comision IS NULL
                 OR r.estado_cobro IS NULL THEN 'comision_obligatorio_nulo'
            WHEN c.id_cli IS NULL OR p.cod_prod IS NULL THEN 'referencia_invalida'
            WHEN r.vr_comision <= 0 OR r.estado_cobro NOT IN ('COBRADO','PENDIENTE')
                 OR r.fec_cobro < %(fecha_inicio)s OR r.fec_cobro > %(fecha_corte)s
            THEN 'comision_inconsistente' END AS motivo
FROM entrada e CROSS JOIN LATERAL jsonb_populate_record(NULL::origen."TB_COMISIONES_LOG", e.imagen) r
LEFT JOIN clientes c ON c.id_cli=r.id_cli AND c.motivo IS NULL
LEFT JOIN productos p ON p.cod_prod=r.cod_prod AND p.motivo IS NULL
WHERE e.tabla='TB_COMISIONES_LOG';

INSERT INTO operacion.rechazos
SELECT %(run_id)s, e.revision, e.tabla, e.clave, inválidos.motivo
FROM (
    SELECT revision,motivo FROM clientes WHERE motivo IS NOT NULL
    UNION ALL SELECT revision,motivo FROM productos WHERE motivo IS NOT NULL
    UNION ALL SELECT revision,motivo FROM sucursales WHERE motivo IS NOT NULL
    UNION ALL SELECT revision,motivo FROM movimientos WHERE motivo IS NOT NULL
    UNION ALL SELECT revision,motivo FROM obligaciones WHERE motivo IS NOT NULL
    UNION ALL SELECT revision,motivo FROM comisiones WHERE motivo IS NOT NULL
) inválidos JOIN entrada e USING(revision)
ON CONFLICT (ejecucion,revision) DO NOTHING;

INSERT INTO operacion.calidad_silver
SELECT %(run_id)s, e.tabla, f.key, count(*), count(*) FILTER (WHERE f.value='null'::jsonb),
       round(100.0 * count(*) FILTER (WHERE f.value='null'::jsonb) / count(*),2),
       count(r.revision), round(100.0 * (count(*)-count(r.revision)) / count(*),2)
FROM entrada e CROSS JOIN LATERAL jsonb_each(e.imagen) f
LEFT JOIN operacion.rechazos r ON r.ejecucion=%(run_id)s AND r.revision=e.revision
GROUP BY e.tabla,f.key
ON CONFLICT (ejecucion,tabla,columna) DO NOTHING;

CREATE TEMP VIEW nuevos_clientes AS
SELECT id_cli,
       encode(digest(trim(nomb_cli || ' ' || apell_cli),'sha256'),'hex') AS nombre_completo_hash,
       encode(digest(tip_doc || ':' || num_doc,'sha256'),'hex') AS documento_hash,
       extract(year FROM age(%(fecha_corte)s::date,fec_nac))::int AS edad,
       city.ciudad_res, depto_res, cod_segmento, score_buro, estado_cli, canal_adquis
FROM clientes city WHERE motivo IS NULL;
CREATE TEMP VIEW nuevos_productos AS
SELECT cod_prod, desc_prod, tip_prod, tasa_ea, plazo_max_meses, cuota_min, comision_admin, estado_prod
FROM productos WHERE motivo IS NULL;
CREATE TEMP VIEW nuevas_sucursales AS
SELECT cod_suc, nom_suc, tip_punto, ciudad, depto, latitud, longitud, activo
FROM sucursales WHERE motivo IS NULL;
CREATE TEMP VIEW nuevas_obligaciones AS
SELECT id_oblig,id_cli,cod_prod,vr_aprobado,vr_desembolsado,sdo_capital,vr_cuota,
       fec_desembolso,fec_venc,dias_mora_act,num_cuotas_pend,calif_riesgo
FROM obligaciones WHERE motivo IS NULL;
CREATE TEMP VIEW nuevas_comisiones AS
SELECT id_comision,id_cli,cod_prod,fec_cobro,vr_comision,tip_comision,estado_cobro
FROM comisiones WHERE motivo IS NULL;
CREATE TEMP VIEW nuevos_movimientos AS
WITH estadistica AS (
    SELECT id_mov,id_cli,cod_prod,
           encode(digest(num_cuenta,'sha256'),'hex') AS cuenta_hash,
           encode(digest(id_dispositivo,'sha256'),'hex') AS dispositivo_hash,
           fec_mov,hra_mov,vr_mov,tip_mov,cod_canal,cod_ciudad,cod_estado_mov,
           avg(vr_mov) OVER historia AS media_30d,
           stddev_samp(vr_mov) OVER historia AS sigma_30d,
           count(*) OVER historia AS n_30d,
           count(*) OVER (PARTITION BY id_cli, fec_mov) AS frecuencia_diaria,
           count(*) OVER (PARTITION BY id_cli, cod_canal ORDER BY fec_mov::timestamp
               RANGE BETWEEN INTERVAL '30 days' PRECEDING AND INTERVAL '1 day' PRECEDING) AS canal_n_30d
    FROM movimientos WHERE motivo IS NULL
    WINDOW historia AS (PARTITION BY id_cli ORDER BY fec_mov::timestamp
        RANGE BETWEEN INTERVAL '30 days' PRECEDING AND INTERVAL '1 day' PRECEDING)
)
SELECT *, (extract(isodow FROM fec_mov) BETWEEN 1 AND 5
           AND hra_mov >= time '08:00' AND hra_mov < time '18:00') AS horario_habil,
          coalesce(n_30d>=3 AND vr_mov>media_30d+3*sigma_30d,false) AS ind_sospechoso
FROM estadistica;

-- Keep table identities and grants stable across rebuilds.
CREATE TABLE IF NOT EXISTS silver.clientes AS TABLE nuevos_clientes WITH NO DATA;
CREATE TABLE IF NOT EXISTS silver.productos AS TABLE nuevos_productos WITH NO DATA;
CREATE TABLE IF NOT EXISTS silver.sucursales AS TABLE nuevas_sucursales WITH NO DATA;
CREATE TABLE IF NOT EXISTS silver.movimientos AS TABLE nuevos_movimientos WITH NO DATA;
CREATE TABLE IF NOT EXISTS silver.obligaciones AS TABLE nuevas_obligaciones WITH NO DATA;
CREATE TABLE IF NOT EXISTS silver.comisiones AS TABLE nuevas_comisiones WITH NO DATA;
TRUNCATE silver.clientes,silver.productos,silver.sucursales,silver.movimientos,silver.obligaciones,silver.comisiones;
INSERT INTO silver.clientes TABLE nuevos_clientes;
INSERT INTO silver.productos TABLE nuevos_productos;
INSERT INTO silver.sucursales TABLE nuevas_sucursales;
INSERT INTO silver.movimientos TABLE nuevos_movimientos;
INSERT INTO silver.obligaciones TABLE nuevas_obligaciones;
INSERT INTO silver.comisiones TABLE nuevas_comisiones;
DROP VIEW nuevos_clientes,nuevos_productos,nuevas_sucursales,nuevos_movimientos,nuevas_obligaciones,nuevas_comisiones;
