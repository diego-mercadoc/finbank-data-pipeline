-- One synthetic row for validating the writable source and the Fabric Copy connection.
-- Run only inside the SQL Database dedicated to the development environment.
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF SCHEMA_ID(N'origen') IS NULL EXEC(N'CREATE SCHEMA origen');

IF OBJECT_ID(N'origen.PRUEBA_CONEXION', N'U') IS NULL
    EXEC(N'CREATE TABLE origen.PRUEBA_CONEXION (
        id int NOT NULL PRIMARY KEY,
        marcador nvarchar(32) NOT NULL,
        revision int NOT NULL
    )');

-- Compile the DML after the development relation has been created.
EXEC sys.sp_executesql N'
    IF NOT EXISTS (SELECT 1 FROM origen.PRUEBA_CONEXION WHERE id = 1)
        INSERT INTO origen.PRUEBA_CONEXION(id, marcador, revision) VALUES (1, N''alta_sintetica'', 1);

    UPDATE origen.PRUEBA_CONEXION
    SET marcador = N''cambio_sintetico'', revision = 2
    WHERE id = 1 AND revision = 1;

    IF (SELECT COUNT(*) FROM origen.PRUEBA_CONEXION) <> 1
        OR NOT EXISTS (
            SELECT 1 FROM origen.PRUEBA_CONEXION
            WHERE id = 1 AND revision = 2 AND marcador = N''cambio_sintetico''
        )
        THROW 51000, ''La comprobacion de escritura SQL no produjo la fila esperada.'', 1;';

COMMIT TRANSACTION;

EXEC(N'SELECT id, marcador, revision FROM origen.PRUEBA_CONEXION;');
