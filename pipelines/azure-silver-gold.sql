-- Placeholders are resolved from an allowlist in infra/azure_medallion.py.
-- All work is committed together only after the quality checks pass.
IF SCHEMA_ID(N'__SILVER__') IS NULL EXEC(N'CREATE SCHEMA __SILVER__');
IF SCHEMA_ID(N'__GOLD__') IS NULL EXEC(N'CREATE SCHEMA __GOLD__');

DROP TABLE IF EXISTS __SILVER__.clientes,__SILVER__.productos,__SILVER__.sucursales,
    __SILVER__.movimientos,__SILVER__.obligaciones,__SILVER__.comisiones,__SILVER__.rechazos;
DROP TABLE IF EXISTS __GOLD__.dim_clientes,__GOLD__.dim_productos,__GOLD__.dim_geografia,__GOLD__.dim_canal,
    __GOLD__.fact_transacciones,__GOLD__.fact_cartera,__GOLD__.fact_rentabilidad_cliente,
    __GOLD__.kpis_diarios_cartera,__GOLD__.agregado_regulatorio_diario,__GOLD__.cuentas_activas_por_producto,
    __GOLD__.perfil_comercial;
GO

SELECT id_cli,
    CONVERT(varchar(64),HASHBYTES('SHA2_256',concat(nomb_cli,N' ',apell_cli)),2) AS nombre_completo_hash,
    CONVERT(varchar(64),HASHBYTES('SHA2_256',concat(tip_doc,N':',num_doc)),2) AS documento_hash,
    DATEDIFF(year,fec_nac,'__CUT__') -
      CASE WHEN DATEADD(year,DATEDIFF(year,fec_nac,'__CUT__'),fec_nac)>'__CUT__' THEN 1 ELSE 0 END AS edad,
    cod_segmento,score_buro,ciudad_res,depto_res,estado_cli,canal_adquis
INTO __SILVER__.clientes FROM __STAGE__.TB_CLIENTES_CORE
WHERE fec_nac < fec_alta AND cod_segmento IN ('B','S','P','E');
CREATE UNIQUE INDEX ix_clientes ON __SILVER__.clientes(id_cli);
SELECT * INTO __SILVER__.productos FROM __STAGE__.TB_PRODUCTOS_CAT
WHERE tip_prod IN ('CREDITO','AHORRO','TRANSACCIONAL') AND tasa_ea>=0;
CREATE UNIQUE INDEX ix_productos ON __SILVER__.productos(cod_prod);
SELECT * INTO __SILVER__.sucursales FROM __STAGE__.TB_SUCURSALES_RED
WHERE (latitud IS NULL OR ABS(latitud)<=90) AND (longitud IS NULL OR ABS(longitud)<=180);

SELECT m.*, CASE
    WHEN c.id_cli IS NULL OR p.cod_prod IS NULL THEN 'referencia_invalida'
    WHEN m.fec_mov NOT BETWEEN '__START__' AND '__CUT__' THEN 'fecha_fuera_de_rango'
    WHEN m.vr_mov<=0 THEN 'monto_no_positivo'
    WHEN m.cod_canal NOT IN ('APP','WEB','CORRESPONSAL') THEN 'canal_desconocido'
    WHEN m.tip_mov NOT IN ('PAGO','TRANSFERENCIA','INTERES','INCENTIVO','RECARGA')
      OR m.cod_estado_mov NOT IN ('APROBADO','RECHAZADO') THEN 'movimiento_fuera_de_dominio'
END AS motivo
INTO #mov_con_motivo FROM __STAGE__.TB_MOV_FINANCIEROS m
LEFT JOIN __SILVER__.clientes c ON c.id_cli=m.id_cli
LEFT JOIN __SILVER__.productos p ON p.cod_prod=m.cod_prod;

SELECT id_mov,id_cli,cod_prod,
    CONVERT(varchar(64),HASHBYTES('SHA2_256',num_cuenta),2) AS cuenta_hash,
    CONVERT(varchar(64),HASHBYTES('SHA2_256',id_dispositivo),2) AS dispositivo_hash,
    fec_mov,hra_mov,vr_mov,tip_mov,cod_canal,cod_ciudad,cod_estado_mov
INTO #mov FROM #mov_con_motivo WHERE motivo IS NULL;
CREATE CLUSTERED INDEX ix_mov_history ON #mov(id_cli,fec_mov,id_mov);

SELECT m.*, cast(h.media AS decimal(22,6)) AS media_30d,
    cast(h.sigma AS decimal(22,6)) AS sigma_30d, h.observaciones AS n_30d,
    COUNT_BIG(*) OVER(PARTITION BY m.id_cli,m.fec_mov) AS frecuencia_diaria, canal.canal_n AS canal_n_30d,
    CONVERT(bit,CASE WHEN DATEDIFF(day,'19000101',m.fec_mov)%7<5
        AND m.hra_mov>='08:00' AND m.hra_mov<'18:00' THEN 1 ELSE 0 END) AS horario_habil,
    CONVERT(bit,CASE WHEN h.observaciones>=3 AND m.vr_mov>h.media+3*h.sigma THEN 1 ELSE 0 END) AS ind_sospechoso
INTO __SILVER__.movimientos
FROM #mov m OUTER APPLY (
    SELECT AVG(x.vr_mov) AS media,STDEV(x.vr_mov) AS sigma,COUNT_BIG(*) AS observaciones
    FROM #mov x WHERE x.id_cli=m.id_cli AND x.fec_mov>=DATEADD(day,-30,m.fec_mov) AND x.fec_mov<m.fec_mov
) h OUTER APPLY (
    SELECT COUNT_BIG(*) AS canal_n FROM #mov x WHERE x.id_cli=m.id_cli AND x.cod_canal=m.cod_canal
      AND x.fec_mov>=DATEADD(day,-30,m.fec_mov) AND x.fec_mov<m.fec_mov
) canal;
CREATE UNIQUE INDEX ix_mov_id ON __SILVER__.movimientos(id_mov);

SELECT o.* INTO __SILVER__.obligaciones FROM __STAGE__.TB_OBLIGACIONES o
JOIN __SILVER__.clientes c ON c.id_cli=o.id_cli JOIN __SILVER__.productos p ON p.cod_prod=o.cod_prod
WHERE sdo_capital>=0 AND dias_mora_act>=0 AND num_cuotas_pend>=0
AND fec_venc>=fec_desembolso AND vr_desembolsado<=vr_aprobado;

SELECT f.* INTO __SILVER__.comisiones FROM __STAGE__.TB_COMISIONES_LOG f
JOIN __SILVER__.clientes c ON c.id_cli=f.id_cli JOIN __SILVER__.productos p ON p.cod_prod=f.cod_prod
WHERE fec_cobro BETWEEN '__START__' AND '__CUT__' AND vr_comision>0 AND estado_cobro IN ('COBRADO','PENDIENTE');

SELECT CAST('TB_MOV_FINANCIEROS' AS varchar(32)) AS tabla,id_mov AS clave,motivo
INTO __SILVER__.rechazos FROM #mov_con_motivo WHERE motivo IS NOT NULL
UNION ALL SELECT 'TB_CLIENTES_CORE',r.id_cli,'cliente_inconsistente' FROM __STAGE__.TB_CLIENTES_CORE r
WHERE NOT EXISTS (SELECT 1 FROM __SILVER__.clientes s WHERE s.id_cli=r.id_cli)
UNION ALL SELECT 'TB_PRODUCTOS_CAT',r.cod_prod,'producto_inconsistente' FROM __STAGE__.TB_PRODUCTOS_CAT r
WHERE NOT EXISTS (SELECT 1 FROM __SILVER__.productos s WHERE s.cod_prod=r.cod_prod)
UNION ALL SELECT 'TB_SUCURSALES_RED',r.cod_suc,'coordenada_invalida' FROM __STAGE__.TB_SUCURSALES_RED r
WHERE NOT EXISTS (SELECT 1 FROM __SILVER__.sucursales s WHERE s.cod_suc=r.cod_suc)
UNION ALL SELECT 'TB_OBLIGACIONES',r.id_oblig,'obligacion_o_referencia_invalida' FROM __STAGE__.TB_OBLIGACIONES r
WHERE NOT EXISTS (SELECT 1 FROM __SILVER__.obligaciones s WHERE s.id_oblig=r.id_oblig)
UNION ALL SELECT 'TB_COMISIONES_LOG',r.id_comision,'comision_o_referencia_invalida' FROM __STAGE__.TB_COMISIONES_LOG r
WHERE NOT EXISTS (SELECT 1 FROM __SILVER__.comisiones s WHERE s.id_comision=r.id_comision);

SELECT id_cli,nombre_completo_hash,edad,
    CASE cod_segmento WHEN 'B' THEN N'Básico' WHEN 'S' THEN N'Estándar' WHEN 'P' THEN N'Premium' ELSE N'Elite' END AS segmento,
    ciudad_res AS ciudad,depto_res AS region,estado_cli AS estado,COALESCE(canal_adquis,'SIN_DATO') AS canal_adquisicion
INTO __GOLD__.dim_clientes FROM __SILVER__.clientes;
SELECT cod_prod,desc_prod AS producto,tip_prod AS familia,
    CONVERT(decimal(12,8),POWER(1.0+CONVERT(float,tasa_ea),1.0/12)-1) AS tasa_mensual,
    plazo_max_meses,cuota_min AS cuota_min_cop,comision_admin AS comision_admin_cop,estado_prod AS estado
INTO __GOLD__.dim_productos FROM __SILVER__.productos;
SELECT DISTINCT ciudad,depto AS region INTO __GOLD__.dim_geografia FROM __SILVER__.sucursales;
SELECT CAST(canal AS varchar(24)) AS canal, CAST(tipo AS varchar(16)) AS tipo INTO __GOLD__.dim_canal
FROM (VALUES ('APP','DIGITAL'),('WEB','DIGITAL')) AS digitales(canal,tipo)
UNION SELECT DISTINCT tip_punto,'PRESENCIAL' FROM __SILVER__.sucursales;

SELECT fec_mov AS fecha,id_mov,id_cli,cod_prod,cuenta_hash,cod_ciudad AS ciudad,cod_canal AS canal,
    tip_mov AS tipo,cod_estado_mov AS estado,vr_mov AS monto_cop,
    CONVERT(decimal(16,2),vr_mov/__COP_USD__) AS monto_usd,
    horario_habil,media_30d,sigma_30d,n_30d,frecuencia_diaria,canal_n_30d,ind_sospechoso
INTO __GOLD__.fact_transacciones FROM __SILVER__.movimientos;
CREATE UNIQUE INDEX ix_fact_id ON __GOLD__.fact_transacciones(id_mov);
CREATE INDEX ix_fact_fecha ON __GOLD__.fact_transacciones(fecha,id_cli);

WITH tramos AS (
    SELECT o.*,CASE WHEN dias_mora_act=0 THEN 1 WHEN dias_mora_act<=30 THEN 2
      WHEN dias_mora_act<=60 THEN 3 WHEN dias_mora_act<=90 THEN 4 ELSE 5 END AS tramo
    FROM __SILVER__.obligaciones o WHERE fec_desembolso<='__CUT__'
)
SELECT CONVERT(date,'__CUT__') AS fecha,t.id_oblig,t.id_cli,t.cod_prod,c.segmento,c.ciudad,
    t.dias_mora_act AS dias_mora,CHOOSE(t.tramo,N'Al día','Rango 1','Rango 2','Rango 3','Deteriorado') AS bucket_mora,
    CHOOSE(t.tramo,'A','B','C','D','E') AS clasificacion,t.sdo_capital AS saldo_cop,
    CONVERT(decimal(16,2),t.sdo_capital*CHOOSE(t.tramo,__RATES__)) AS provision_cop,
    CONVERT(bit,CASE WHEN t.sdo_capital>0 AND t.num_cuotas_pend>0 THEN 1 ELSE 0 END) AS activa
INTO __GOLD__.fact_cartera FROM tramos t JOIN __GOLD__.dim_clientes c ON c.id_cli=t.id_cli;
CREATE INDEX ix_cartera_kpi ON __GOLD__.fact_cartera(fecha,cod_prod,segmento,ciudad);

SELECT fecha,cod_prod,segmento,ciudad,COUNT_BIG(*) AS obligaciones_activas,SUM(saldo_cop) AS cartera_cop,
    SUM(CASE WHEN dias_mora>0 THEN saldo_cop ELSE 0 END) AS cartera_mora_cop,
    CONVERT(decimal(8,2),100.0*SUM(CASE WHEN dias_mora>0 THEN saldo_cop ELSE 0 END)/NULLIF(SUM(saldo_cop),0)) AS tasa_mora_pct,
    COUNT(DISTINCT CASE WHEN dias_mora>0 THEN id_cli END) AS clientes_mora
INTO __GOLD__.kpis_diarios_cartera FROM __GOLD__.fact_cartera WHERE activa=1
GROUP BY fecha,cod_prod,segmento,ciudad;
SELECT fecha,cod_prod,ciudad,canal,COUNT_BIG(*) AS transacciones,
    SUM(CASE WHEN estado='APROBADO' THEN monto_cop ELSE 0 END) AS volumen_aprobado_cop,
    COUNT(DISTINCT CASE WHEN estado='APROBADO' THEN cuenta_hash END) AS cuentas_activas_observadas
INTO __GOLD__.agregado_regulatorio_diario FROM __GOLD__.fact_transacciones GROUP BY fecha,cod_prod,ciudad,canal;
SELECT fecha,cod_prod,COUNT(DISTINCT cuenta_hash) AS cuentas_activas_observadas
INTO __GOLD__.cuentas_activas_por_producto FROM __GOLD__.fact_transacciones
WHERE estado='APROBADO' GROUP BY fecha,cod_prod;

WITH meses AS (
    SELECT DATEFROMPARTS(YEAR(CONVERT(date,'__START__')),MONTH(CONVERT(date,'__START__')),1) AS periodo
    UNION ALL SELECT DATEADD(month,1,periodo) FROM meses WHERE DATEADD(month,1,periodo)<='__CUT__'
), ingresos AS (
    SELECT id_cli,DATEFROMPARTS(YEAR(fecha),MONTH(fecha),1) AS periodo,
      SUM(CASE WHEN tipo='INTERES' THEN monto_cop ELSE 0 END) AS intereses,
      SUM(CASE WHEN tipo='INCENTIVO' THEN monto_cop ELSE 0 END) AS incentivos
    FROM __GOLD__.fact_transacciones WHERE estado='APROBADO' AND tipo IN ('INTERES','INCENTIVO')
    GROUP BY id_cli,DATEFROMPARTS(YEAR(fecha),MONTH(fecha),1)
), comisiones AS (
    SELECT id_cli,DATEFROMPARTS(YEAR(fec_cobro),MONTH(fec_cobro),1) AS periodo,SUM(vr_comision) AS comisiones
    FROM __SILVER__.comisiones WHERE estado_cobro='COBRADO'
    GROUP BY id_cli,DATEFROMPARTS(YEAR(fec_cobro),MONTH(fec_cobro),1)
), mensual AS (
    SELECT c.id_cli,m.periodo,COALESCE(i.intereses,0) AS intereses,COALESCE(i.incentivos,0) AS incentivos,
      COALESCE(f.comisiones,0) AS comisiones FROM __GOLD__.dim_clientes c CROSS JOIN meses m
    LEFT JOIN ingresos i ON i.id_cli=c.id_cli AND i.periodo=m.periodo
    LEFT JOIN comisiones f ON f.id_cli=c.id_cli AND f.periodo=m.periodo
)
SELECT periodo,id_cli,intereses AS intereses_cop,comisiones AS comisiones_cop,incentivos AS incentivos_cop,
    intereses+comisiones AS ingreso_total_cop,intereses+comisiones-incentivos AS ingreso_neto_cop,
    SUM(intereses+comisiones) OVER(PARTITION BY id_cli ORDER BY periodo ROWS BETWEEN 11 PRECEDING AND CURRENT ROW) AS cltv_12m_cop
INTO __GOLD__.fact_rentabilidad_cliente FROM mensual OPTION(MAXRECURSION 1000);
CREATE UNIQUE INDEX ix_cltv ON __GOLD__.fact_rentabilidad_cliente(id_cli,periodo);

WITH uso AS (
    SELECT id_cli,COUNT(DISTINCT cod_prod) AS productos_usados,
      SUM(CASE WHEN tipo='PAGO' THEN CONVERT(bigint,1) ELSE 0 END) AS pagos,
      MAX(CASE WHEN tipo='PAGO' THEN fecha END) AS ultimo_pago
    FROM __GOLD__.fact_transacciones WHERE estado='APROBADO' GROUP BY id_cli
), riesgo AS (
    SELECT id_cli,MAX(clasificacion) AS peor_riesgo FROM __GOLD__.fact_cartera WHERE activa=1 GROUP BY id_cli
)
SELECT c.id_cli,c.segmento,c.ciudad,COALESCE(u.productos_usados,0) AS productos_usados,
    COALESCE(u.pagos,0) AS pagos,u.ultimo_pago,r.peor_riesgo
INTO __GOLD__.perfil_comercial FROM __GOLD__.dim_clientes c
LEFT JOIN uso u ON u.id_cli=c.id_cli LEFT JOIN riesgo r ON r.id_cli=c.id_cli;
