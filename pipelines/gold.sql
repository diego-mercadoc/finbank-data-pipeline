CREATE TEMP VIEW clientes_candidatos AS
SELECT id_cli, nombre_completo_hash, edad,
       CASE cod_segmento WHEN 'B' THEN 'Básico' WHEN 'S' THEN 'Estándar'
            WHEN 'P' THEN 'Premium' WHEN 'E' THEN 'Elite' END AS segmento,
       ciudad_res AS ciudad, depto_res AS region, estado_cli AS estado,
       coalesce(canal_adquis,'SIN_DATO') AS canal_adquisicion
FROM silver.clientes;

CREATE TEMP VIEW productos_candidatos AS
SELECT cod_prod, desc_prod AS producto, tip_prod AS familia,
       round(power(1+tasa_ea,1.0/12)-1,8) AS tasa_mensual, plazo_max_meses,
       cuota_min AS cuota_min_cop, comision_admin AS comision_admin_cop, estado_prod AS estado
FROM silver.productos;

CREATE TEMP VIEW geografia_candidata AS
SELECT DISTINCT ciudad,depto AS region FROM silver.sucursales;

CREATE TEMP VIEW canal_candidato AS
SELECT canal,tipo FROM (VALUES ('APP','DIGITAL'),('WEB','DIGITAL')) AS digitales(canal,tipo)
UNION SELECT DISTINCT tip_punto,'PRESENCIAL' FROM silver.sucursales;

-- The public dimensions and facts must move together after Gold quality checks.
CREATE TABLE IF NOT EXISTS gold.clientes_publicados AS TABLE clientes_candidatos WITH NO DATA;
CREATE TABLE IF NOT EXISTS gold.productos_publicados AS TABLE productos_candidatos WITH NO DATA;
CREATE TABLE IF NOT EXISTS gold.geografia_publicada AS TABLE geografia_candidata WITH NO DATA;
CREATE TABLE IF NOT EXISTS gold.canal_publicado AS TABLE canal_candidato WITH NO DATA;
DELETE FROM gold.clientes_publicados;
DELETE FROM gold.productos_publicados;
DELETE FROM gold.geografia_publicada;
DELETE FROM gold.canal_publicado;
INSERT INTO gold.clientes_publicados TABLE clientes_candidatos;
INSERT INTO gold.productos_publicados TABLE productos_candidatos;
INSERT INTO gold.geografia_publicada TABLE geografia_candidata;
INSERT INTO gold.canal_publicado TABLE canal_candidato;
DROP VIEW clientes_candidatos,productos_candidatos,geografia_candidata,canal_candidato;
CREATE OR REPLACE VIEW gold.dim_clientes AS TABLE gold.clientes_publicados;
CREATE OR REPLACE VIEW gold.dim_productos AS TABLE gold.productos_publicados;
CREATE OR REPLACE VIEW gold.dim_geografia AS TABLE gold.geografia_publicada;
CREATE OR REPLACE VIEW gold.dim_canal AS TABLE gold.canal_publicado;

CREATE TABLE IF NOT EXISTS gold.fact_transacciones (
    fecha date NOT NULL, id_mov bigint NOT NULL, id_cli integer NOT NULL, cod_prod integer NOT NULL,
    cuenta_hash text NOT NULL, ciudad text NOT NULL, canal text NOT NULL, tipo text NOT NULL,
    estado text NOT NULL, monto_cop numeric(16,2) NOT NULL, monto_usd numeric(16,2) NOT NULL,
    horario_habil boolean NOT NULL, media_30d numeric, sigma_30d numeric, n_30d bigint,
    frecuencia_diaria bigint, canal_n_30d bigint, ind_sospechoso boolean NOT NULL,
    PRIMARY KEY(fecha,id_mov)
) PARTITION BY RANGE(fecha);
DO $$
DECLARE
    p date;
BEGIN
    FOR p IN SELECT DISTINCT date_trunc('month',fec_mov)::date FROM silver.movimientos ORDER BY 1 LOOP
        EXECUTE format('CREATE TABLE IF NOT EXISTS gold.%%I PARTITION OF gold.fact_transacciones
            FOR VALUES FROM (%%L) TO (%%L)', 'trans_' || to_char(p,'YYYY_MM'), p, p + interval '1 month');
    END LOOP;
END;
$$;
CREATE INDEX IF NOT EXISTS trans_cliente_fecha ON gold.fact_transacciones(id_cli,fecha);
DELETE FROM gold.fact_transacciones;
INSERT INTO gold.fact_transacciones
SELECT m.fec_mov,m.id_mov,m.id_cli,m.cod_prod,m.cuenta_hash,m.cod_ciudad,m.cod_canal,m.tip_mov,
       m.cod_estado_mov,m.vr_mov,round(m.vr_mov / %(cop_usd)s,2),m.horario_habil,
       m.media_30d,m.sigma_30d,m.n_30d,m.frecuencia_diaria,m.canal_n_30d,m.ind_sospechoso
FROM silver.movimientos m JOIN gold.dim_clientes c USING(id_cli);

CREATE TABLE IF NOT EXISTS gold.fact_cartera (
    fecha date NOT NULL, id_oblig integer NOT NULL, id_cli integer NOT NULL, cod_prod integer NOT NULL,
    segmento text NOT NULL, ciudad text NOT NULL, dias_mora integer NOT NULL,
    bucket_mora text NOT NULL, clasificacion text NOT NULL, saldo_cop numeric(16,2) NOT NULL,
    provision_cop numeric(16,2) NOT NULL, activa boolean NOT NULL, PRIMARY KEY(fecha,id_oblig)
);
CREATE INDEX IF NOT EXISTS cartera_kpi ON gold.fact_cartera(fecha,cod_prod,segmento,ciudad);
DELETE FROM gold.fact_cartera WHERE fecha=%(fecha_corte)s;
INSERT INTO gold.fact_cartera
WITH tramos AS (
    SELECT o.*, CASE WHEN dias_mora_act=0 THEN 1 WHEN dias_mora_act<=30 THEN 2
           WHEN dias_mora_act<=60 THEN 3 WHEN dias_mora_act<=90 THEN 4 ELSE 5 END AS tramo
    FROM silver.obligaciones o WHERE fec_desembolso <= %(fecha_corte)s
)
SELECT %(fecha_corte)s,t.id_oblig,t.id_cli,t.cod_prod,c.segmento,c.ciudad,t.dias_mora_act,
       (ARRAY['Al día','Rango 1','Rango 2','Rango 3','Deteriorado'])[t.tramo],
       (ARRAY['A','B','C','D','E'])[t.tramo],t.sdo_capital,
       round(t.sdo_capital * (%(provisiones)s::numeric[])[t.tramo],2),
       t.sdo_capital>0 AND t.num_cuotas_pend>0
FROM tramos t JOIN gold.dim_clientes c USING(id_cli);

CREATE OR REPLACE VIEW gold.kpis_diarios_cartera AS
SELECT fecha,cod_prod,segmento,ciudad,count(*) AS obligaciones_activas,sum(saldo_cop) AS cartera_cop,
       coalesce(sum(saldo_cop) FILTER (WHERE dias_mora>0),0) AS cartera_mora_cop,
       round(100 * coalesce(sum(saldo_cop) FILTER (WHERE dias_mora>0),0) /
             nullif(sum(saldo_cop),0),2) AS tasa_mora_pct,
       count(DISTINCT id_cli) FILTER (WHERE dias_mora>0) AS clientes_mora
FROM gold.fact_cartera WHERE activa GROUP BY fecha,cod_prod,segmento,ciudad;

CREATE OR REPLACE VIEW gold.agregado_regulatorio_diario AS
SELECT fecha,cod_prod,ciudad,canal,count(*) AS transacciones,
       coalesce(sum(monto_cop) FILTER (WHERE estado='APROBADO'),0) AS volumen_aprobado_cop,
       count(DISTINCT cuenta_hash) FILTER (WHERE estado='APROBADO') AS cuentas_activas_observadas
FROM gold.fact_transacciones GROUP BY fecha,cod_prod,ciudad,canal;

CREATE OR REPLACE VIEW gold.cuentas_activas_por_producto AS
SELECT fecha,cod_prod,count(DISTINCT cuenta_hash) AS cuentas_activas_observadas
FROM gold.fact_transacciones WHERE estado='APROBADO' GROUP BY fecha,cod_prod;

CREATE TABLE IF NOT EXISTS gold.fact_rentabilidad_cliente (
    periodo date NOT NULL,id_cli integer NOT NULL,intereses_cop numeric NOT NULL,
    comisiones_cop numeric NOT NULL, incentivos_cop numeric NOT NULL, ingreso_total_cop numeric NOT NULL,
    ingreso_neto_cop numeric NOT NULL, cltv_12m_cop numeric NOT NULL, PRIMARY KEY(periodo,id_cli)
);
DELETE FROM gold.fact_rentabilidad_cliente;
INSERT INTO gold.fact_rentabilidad_cliente
WITH ingresos AS (
    SELECT id_cli,date_trunc('month',fecha)::date AS periodo,
           sum(monto_cop) FILTER (WHERE tipo='INTERES') AS interes,
           sum(monto_cop) FILTER (WHERE tipo='INCENTIVO') AS incentivo
    FROM gold.fact_transacciones WHERE estado='APROBADO' AND tipo IN ('INTERES','INCENTIVO')
    GROUP BY 1,2
), comisiones AS (
    SELECT id_cli,date_trunc('month',fec_cobro)::date AS periodo,sum(vr_comision) AS cobrado
    FROM silver.comisiones WHERE estado_cobro='COBRADO' GROUP BY 1,2
), mensual AS (
    SELECT c.id_cli,cal.mes::date AS periodo,coalesce(i.interes,0) AS interes,
           coalesce(f.cobrado,0) AS comision,coalesce(i.incentivo,0) AS incentivo
    FROM gold.dim_clientes c
    CROSS JOIN generate_series(date_trunc('month',%(fecha_inicio)s::date),
         date_trunc('month',%(fecha_corte)s::date),interval '1 month') AS cal(mes)
    LEFT JOIN ingresos i ON i.id_cli=c.id_cli AND i.periodo=cal.mes::date
    LEFT JOIN comisiones f ON f.id_cli=c.id_cli AND f.periodo=cal.mes::date
)
SELECT periodo,id_cli,interes,comision,incentivo,interes+comision,interes+comision-incentivo,
       sum(interes+comision) OVER (PARTITION BY id_cli ORDER BY periodo ROWS BETWEEN 11 PRECEDING AND CURRENT ROW)
FROM mensual;

CREATE OR REPLACE VIEW gold.perfil_comercial AS
WITH uso AS (
    SELECT id_cli,count(DISTINCT cod_prod) AS productos_usados,count(*) FILTER (WHERE tipo='PAGO') AS pagos,
           max(fecha) FILTER (WHERE tipo='PAGO') AS ultimo_pago
    FROM gold.fact_transacciones WHERE estado='APROBADO' GROUP BY id_cli
), riesgo AS (
    SELECT id_cli,max(clasificacion) AS peor_riesgo
    FROM gold.fact_cartera WHERE activa AND fecha=(SELECT max(fecha) FROM gold.fact_cartera) GROUP BY id_cli
)
SELECT c.id_cli,c.segmento,c.ciudad,coalesce(u.productos_usados,0) AS productos_usados,
       coalesce(u.pagos,0) AS pagos,u.ultimo_pago,r.peor_riesgo
FROM gold.dim_clientes c LEFT JOIN uso u USING(id_cli) LEFT JOIN riesgo r USING(id_cli);
