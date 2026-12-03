CREATE SCHEMA IF NOT EXISTS origen;
SET search_path TO origen;

CREATE TABLE IF NOT EXISTS "TB_CLIENTES_CORE" (
    id_cli integer PRIMARY KEY, nomb_cli text NOT NULL, apell_cli text NOT NULL,
    tip_doc text NOT NULL, num_doc text NOT NULL, fec_nac date NOT NULL, fec_alta date NOT NULL,
    cod_segmento text NOT NULL, score_buro integer, ciudad_res text NOT NULL,
    depto_res text NOT NULL, estado_cli text NOT NULL, canal_adquis text
);
CREATE TABLE IF NOT EXISTS "TB_PRODUCTOS_CAT" (
    cod_prod integer PRIMARY KEY, desc_prod text NOT NULL, tip_prod text NOT NULL,
    tasa_ea numeric(8,4) NOT NULL, plazo_max_meses integer, cuota_min numeric(16,2) NOT NULL,
    comision_admin numeric(16,2) NOT NULL, estado_prod text NOT NULL
);
CREATE TABLE IF NOT EXISTS "TB_MOV_FINANCIEROS" (
    id_mov bigint PRIMARY KEY, id_cli integer NOT NULL REFERENCES "TB_CLIENTES_CORE",
    cod_prod integer NOT NULL REFERENCES "TB_PRODUCTOS_CAT", num_cuenta text NOT NULL,
    fec_mov date NOT NULL, hra_mov time NOT NULL, vr_mov numeric(16,2) NOT NULL,
    tip_mov text NOT NULL, cod_canal text NOT NULL, cod_ciudad text NOT NULL,
    cod_estado_mov text NOT NULL, id_dispositivo text
);
CREATE INDEX IF NOT EXISTS mov_cli_fecha ON "TB_MOV_FINANCIEROS"(id_cli, fec_mov, id_mov);
CREATE TABLE IF NOT EXISTS "TB_OBLIGACIONES" (
    id_oblig integer PRIMARY KEY, id_cli integer NOT NULL REFERENCES "TB_CLIENTES_CORE",
    cod_prod integer NOT NULL REFERENCES "TB_PRODUCTOS_CAT", vr_aprobado numeric(16,2) NOT NULL,
    vr_desembolsado numeric(16,2) NOT NULL, sdo_capital numeric(16,2) NOT NULL,
    vr_cuota numeric(16,2) NOT NULL, fec_desembolso date NOT NULL, fec_venc date NOT NULL,
    dias_mora_act integer NOT NULL, num_cuotas_pend integer NOT NULL, calif_riesgo text
);
CREATE TABLE IF NOT EXISTS "TB_SUCURSALES_RED" (
    cod_suc integer PRIMARY KEY, nom_suc text NOT NULL, tip_punto text NOT NULL,
    ciudad text NOT NULL, depto text NOT NULL, latitud numeric(9,6),
    longitud numeric(9,6), activo boolean NOT NULL
);
CREATE TABLE IF NOT EXISTS "TB_COMISIONES_LOG" (
    id_comision integer PRIMARY KEY, id_cli integer NOT NULL REFERENCES "TB_CLIENTES_CORE",
    cod_prod integer NOT NULL REFERENCES "TB_PRODUCTOS_CAT", fec_cobro date NOT NULL,
    vr_comision numeric(16,2) NOT NULL, tip_comision text NOT NULL, estado_cobro text NOT NULL
);

-- The change log captures committed row images, including multiple updates to one id.
-- The same short transaction lock serializes token allocation with Bronze checkpoints.
CREATE TABLE IF NOT EXISTS cambios (
    revision bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tabla text NOT NULL, clave bigint NOT NULL, operacion text NOT NULL,
    imagen jsonb NOT NULL
);
CREATE OR REPLACE FUNCTION registrar_cambio() RETURNS trigger
LANGUAGE plpgsql SET search_path = origen, pg_catalog AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(721, 104);
    INSERT INTO cambios(tabla, clave, operacion, imagen)
    VALUES (TG_TABLE_NAME, (to_jsonb(NEW) ->> TG_ARGV[0])::bigint, TG_OP, to_jsonb(NEW));
    RETURN NEW;
END;
$$;
CREATE OR REPLACE FUNCTION bloquear_orden_cambios() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(721, 104);
    RETURN NULL;
END;
$$;
DO $$
DECLARE
    fuente record;
BEGIN
    FOR fuente IN SELECT * FROM (VALUES
        ('TB_CLIENTES_CORE','id_cli'), ('TB_PRODUCTOS_CAT','cod_prod'),
        ('TB_MOV_FINANCIEROS','id_mov'), ('TB_OBLIGACIONES','id_oblig'),
        ('TB_SUCURSALES_RED','cod_suc'), ('TB_COMISIONES_LOG','id_comision')
    ) AS t(nombre, clave) LOOP
        EXECUTE format('CREATE OR REPLACE TRIGGER ordenar_cambios
            BEFORE INSERT OR UPDATE ON %I FOR EACH STATEMENT
            EXECUTE FUNCTION bloquear_orden_cambios()', fuente.nombre);
        EXECUTE format('CREATE OR REPLACE TRIGGER capturar_cambios
            AFTER INSERT OR UPDATE ON %I FOR EACH ROW
            EXECUTE FUNCTION registrar_cambio(%L)', fuente.nombre, fuente.clave);
    END LOOP;
END;
$$;
