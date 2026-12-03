-- Run as the owner of a dedicated demo database after the first successful pipeline.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='finbank_ingeniero') THEN
        CREATE ROLE finbank_ingeniero NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='finbank_analista') THEN
        CREATE ROLE finbank_analista NOLOGIN;
    END IF;
END;
$$;

REVOKE ALL ON SCHEMA origen,bronze,silver,gold,operacion FROM PUBLIC;
REVOKE ALL ON SCHEMA origen,bronze,silver,operacion FROM finbank_analista;
REVOKE ALL ON ALL TABLES IN SCHEMA origen,bronze,silver,operacion FROM finbank_analista;
GRANT USAGE ON SCHEMA bronze,silver,gold,operacion TO finbank_ingeniero;
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA bronze,silver,gold,operacion TO finbank_ingeniero;
GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA operacion TO finbank_ingeniero;
GRANT USAGE ON SCHEMA gold TO finbank_analista;
GRANT SELECT ON gold.dim_clientes,gold.dim_productos,gold.dim_geografia,gold.dim_canal,
    gold.fact_transacciones,gold.fact_cartera,gold.fact_rentabilidad_cliente,gold.kpis_diarios_cartera,
    gold.agregado_regulatorio_diario,gold.cuentas_activas_por_producto,gold.perfil_comercial TO finbank_analista;
