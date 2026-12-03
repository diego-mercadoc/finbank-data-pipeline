# Validaciones y límites del proyecto

## Hallazgos verificados

| Hallazgo | Resultado local y decisión |
|---|---|
| Gold podía hacerse visible antes de aprobar calidad. Algunas dimensiones leían directamente Silver. | Hechos y dimensiones se confirman en la misma transacción tras aprobar calidad. Un fallo SQL provocado revierte Gold, conserva el resultado de calidad y deja al Analista en la versión publicada anterior. |
| Un error al enviar una alerta impedía guardar su registro. | La notificación queda registrada antes del envío, con estado de entrega y error. Se reintenta una anomalía pendiente antes de iniciar Silver. El umbral exacto de 30% se distingue de una desviación superior. |
| Un replay con cero filas solo demostraba que el mismo resultado se podía repetir. | Se compararon 11 relaciones Gold bajo el rol Analista en dos bases independientes. Una recibió alta y cambio en un incremental, la otra ya los tenía al ejecutar la primera carga. También se repitió Bronze con el mismo identificador de un lote de dos revisiones y se verificaron los hashes de sus archivos. |
| Faltaba observar a un escritor concurrente durante la toma del cursor. | Se detectó la espera real del pipeline en el candado de un escritor. El incremental tomó la revisión al confirmar y el replay posterior tomó cero. |

El límite de entrega por SMTP sigue siendo el del protocolo. Si el receptor acepta el mensaje y enseguida se pierde la confirmación, el reintento puede reenviarlo. El ID de mensaje es estable. Los registros permiten distinguir entrega confirmada de entrega pendiente.

El cursor cubre altas y cambios. Borrados de origen, cambios de clave y reconstrucción independiente a partir de Parquet siguen fuera de la prueba local. El manifiesto se comprueba contra los archivos archivados y las capas posteriores leen la copia SQL de Bronze. En un replay, un hash coincidente es una prueba de equivalencia según los resultados comparados. Las pruebas SQL y los casos semilla aportan verificaciones de contenido por separado.

## Condiciones pendientes en Fabric

Azure y la identidad interna de Entra están activos. El 27 de noviembre se completó el registro Fabric Free y se abrió el portal. Al solicitar la prueba conjunta en Mexico Central, Microsoft activó la prueba individual de Power BI y mostró «A Fabric trial isn't available for your account». El bootstrap y el cargador están preparados y sus pruebas offline pasaron. El despliegue requiere una capacidad de Fabric confirmada.

La ruta alternativa de la documentación tampoco presentó un Lakehouse estándar en **My workspace → New item**. Las listas **Trial** y **Fabric Capacity** del portal de administración aparecieron vacías. La vista **Govern** generó automáticamente un informe y un modelo semántico de gobernanza en **My workspace**. [Métodos oficiales para iniciar y comprobar una capacidad de prueba](https://learn.microsoft.com/en-us/fabric/fundamentals/fabric-trial)

Tras recargar el 27 de noviembre a las 14:32 de Ciudad de México, la lista **Trial** seguía vacía. Power BI mostraba 59 días restantes y el perfil aún ofrecía solicitar Fabric. La configuración del tenant no estaba visible para el usuario de laboratorio. La documentación enumera factores de elegibilidad por tenant y región. Mexico Central dispone de cargas de Fabric. [Elegibilidad](https://learn.microsoft.com/en-us/fabric/fundamentals/fabric-trial) · [Disponibilidad regional](https://learn.microsoft.com/en-us/fabric/admin/region-availability)

Después del primer acceso, la prueba cloud se ordena para detectar bloqueos antes de la carga completa:

1. Confirmar capacidad y región disponibles y crear SQL Database, Lakehouse, Data Factory y un notebook de desarrollo. Cargar un lote pequeño y demostrar una escritura y una lectura con el endpoint SQL.
2. Ejecutar un ciclo programado con la identidad prevista. Comprobar qué identidad puede leer el origen y escribir cada capa. Usar una segunda identidad para observar Gold autorizado, Bronze/Silver denegados y eventos consultables de auditoría.
3. Hacer llegar una notificación real por cada rama y probar los intervalos y el estado terminal de reintentos. El canal de Outlook requiere comprobar buzón y permisos.
4. Provocar un fallo de calidad en la nube, verificar que Gold conserva la última versión publicada, y ejecutar la carga completa con registros de capacidad e historial.

La prueba local conserva el registro y las comparaciones de datos. Las comprobaciones de identidad, conectores y correo se apoyan en la documentación de Fabric hasta que se ejecuten con ese tenant. [Autenticación del conector SQL](https://learn.microsoft.com/en-us/fabric/data-factory/connector-sql-database) · [Identidad de notebooks](https://learn.microsoft.com/en-us/fabric/data-factory/notebook-activity) · [Canal de Outlook](https://learn.microsoft.com/en-us/fabric/data-factory/outlook-activity)

## Validaciones en Azure

- El ajuste a formato ISO corrigió el paso de Parquet a staging. [Lote Bronze](evidencias/azure/17-bronze-full-iso.json) · [Staging](evidencias/azure/18-staging-full.json)
- Las pruebas confirmaron el alcance de los permisos en SQL y ADLS. Al reprocesar el lote, las huellas de Gold coincidieron. [Permisos SQL](evidencias/azure/20-permisos-sql.json) · [Permisos ADLS](evidencias/azure/25-permisos-adls.json) · [Huellas Gold](evidencias/azure/33-identidad-gold-replay.json)
