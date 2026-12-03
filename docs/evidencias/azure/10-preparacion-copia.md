# Preparación de la copia Azure SQL a Bronze

| Comprobación | Resultado observado | Reproducción |
|---|---|---|
| Origen SQL | La conexión por Azure CLI y el controlador SQL devolvió `1, cambio_sintetico, 2`. Se aplicó `GRANT SELECT` sobre la tabla de prueba a la identidad de Data Factory. | Ejecutar `python infra/azure-sql-prueba.py --apply` con sesión administrativa de Azure CLI y conectividad SQL. |
| Acceso a Bronze | Azure aceptó el rol `Storage Blob Data Contributor` para la identidad de la fábrica en el ámbito del contenedor `bronze`. | Revisar las asignaciones del contenedor en Azure RBAC. |
| Pipeline | Azure REST devolvió la definición publicada de `CopiarPruebaConexion`. El destino configurado es `bronze/pruebas/prueba_conexion.parquet`. | Ejecutar `infra/azure-copy-prueba.ps1` y consultar el pipeline. |
| Primer intento de Private Link | El endpoint privado administrado devolvió `Failed`, sin solicitud visible en Azure SQL. En ese momento `Microsoft.Network` estaba sin registrar. | Consultar el endpoint `origen-sql` y el estado de registro del proveedor. |
| Segundo intento de Private Link | Se registró `Microsoft.Network` y se reprovisionó la conexión con el FQDN del servidor. Azure SQL devolvió `Approved` y `Ready`. Data Factory devolvió `Succeeded` para el aprovisionamiento del endpoint y conservó `Pending` en su estado de conexión durante la primera comprobación. | Consultar conexiones privadas de Azure SQL y el endpoint `origen-sql-dev` en Data Factory. |

Tras propagarse la aprobación, el pipeline ejecutó la copia y reportó un archivo escrito. El [resultado de ejecución](11-copia-bronze.json) recoge los conteos de la API de Data Factory. La lectura de ese archivo con la cuenta interactiva no se verificó porque esa cuenta carece de un rol de datos de Storage sobre Bronze.
