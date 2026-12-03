CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;
CREATE SCHEMA IF NOT EXISTS operacion;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS operacion.ingesta (
    lote uuid PRIMARY KEY, iniciado timestamptz NOT NULL, cursor_anterior bigint NOT NULL,
    cursor_final bigint NOT NULL, filas bigint NOT NULL, bytes bigint NOT NULL,
    segundos double precision NOT NULL
);
CREATE TABLE IF NOT EXISTS operacion.archivos_bronze (
    lote uuid NOT NULL REFERENCES operacion.ingesta(lote), ruta text NOT NULL,
    filas bigint NOT NULL, bytes bigint NOT NULL, sha256 text NOT NULL, PRIMARY KEY(lote,ruta)
);
CREATE TABLE IF NOT EXISTS bronze.cambios (
    revision bigint PRIMARY KEY, tabla text NOT NULL, clave bigint NOT NULL, operacion text NOT NULL,
    imagen jsonb NOT NULL, ingestado_en timestamptz NOT NULL, sistema_origen text NOT NULL, lote uuid NOT NULL
);
CREATE INDEX IF NOT EXISTS cambios_ultimos ON bronze.cambios(tabla, clave, revision DESC);
CREATE TABLE IF NOT EXISTS operacion.etapas (
    ejecucion uuid NOT NULL, etapa text NOT NULL, intento integer NOT NULL,
    inicio timestamptz NOT NULL, fin timestamptz NOT NULL, filas bigint,
    estado text NOT NULL, detalle text, PRIMARY KEY(ejecucion, etapa, intento)
);
CREATE TABLE IF NOT EXISTS operacion.rechazos (
    ejecucion uuid NOT NULL, revision bigint NOT NULL, tabla text NOT NULL,
    clave bigint NOT NULL, motivo text NOT NULL, PRIMARY KEY(ejecucion, revision)
);
CREATE TABLE IF NOT EXISTS operacion.calidad_silver (
    ejecucion uuid NOT NULL, tabla text NOT NULL, columna text NOT NULL,
    total bigint NOT NULL, nulos bigint NOT NULL, pct_nulos numeric NOT NULL,
    rechazados bigint NOT NULL, pct_conformes numeric NOT NULL,
    PRIMARY KEY(ejecucion, tabla, columna)
);
CREATE TABLE IF NOT EXISTS operacion.pruebas (
    ejecucion uuid NOT NULL, prueba text NOT NULL, observado text NOT NULL,
    exito boolean NOT NULL, PRIMARY KEY(ejecucion, prueba)
);
CREATE TABLE IF NOT EXISTS operacion.notificaciones (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, ejecucion uuid NOT NULL,
    tipo text NOT NULL, fecha timestamptz NOT NULL DEFAULT clock_timestamp(), mensaje jsonb NOT NULL
);
ALTER TABLE operacion.notificaciones ADD COLUMN IF NOT EXISTS entregado_en timestamptz;
ALTER TABLE operacion.notificaciones ADD COLUMN IF NOT EXISTS error_entrega text;
CREATE UNIQUE INDEX IF NOT EXISTS notificacion_por_tipo ON operacion.notificaciones(ejecucion,tipo);
CREATE TABLE IF NOT EXISTS operacion.accesos_demo (
    fecha timestamptz NOT NULL DEFAULT clock_timestamp(), identidad name NOT NULL,
    objeto text NOT NULL, resultado text NOT NULL
);

CREATE OR REPLACE VIEW bronze.vigentes AS
SELECT DISTINCT ON (tabla, clave) tabla, clave, revision, imagen
FROM bronze.cambios ORDER BY tabla, clave, revision DESC;
