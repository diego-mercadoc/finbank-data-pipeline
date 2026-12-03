-- Run in finbank-origen after the factory identity is provisioned.
IF DB_NAME() <> N'finbank-origen'
    THROW 51000, 'Execute this script only in finbank-origen.', 1;
IF OBJECT_ID(N'origen.PRUEBA_CONEXION', N'U') IS NULL
    THROW 51000, 'Run the one-row SQL probe before granting access.', 1;

IF DATABASE_PRINCIPAL_ID(N'adf-finbank-dev-dmc2026') IS NULL
    CREATE USER [adf-finbank-dev-dmc2026] FROM EXTERNAL PROVIDER;

GRANT SELECT ON OBJECT::origen.PRUEBA_CONEXION TO [adf-finbank-dev-dmc2026];
