# Conexión a Azure SQL

El 27 de noviembre de 2026, el portal de Azure mostró el despliegue exitoso de la base de desarrollo en el grupo `rg-finbank-dev`. La configuración revisada antes del despliegue correspondía a Azure SQL Database serverless en Central US, oferta gratuita y pausa al alcanzar la cuota.

El editor de consultas de la base mostró **Succeeded**, con una fila y una columna, al ejecutar:

```sql
SELECT DB_NAME() AS base_de_datos;
```

| base_de_datos |
|---|
| finbank-origen |

## Escritura de una fila sintética

El editor de consultas mostró **Succeeded (0 sec 237 ms)**, una fila y tres columnas, para `data-generation/fabric_probe.sql` ejecutado en Azure SQL.

| id | marcador | revision |
|---:|---|---:|
| 1 | cambio_sintetico | 2 |

El script ejecuta el alta si la fila aún no existe y la actualización de la revisión 1 a la 2. El resultado confirma el estado esperado tras ejecutar la prueba en la base escribible. La copia posterior consta en el [resultado de Data Factory](azure/11-copia-bronze.json).

La confirmación proviene de las capturas de Azure aportadas por Diego. Este registro omite la barra de direcciones y los identificadores de cuenta.
