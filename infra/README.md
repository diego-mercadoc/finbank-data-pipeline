# Infraestructura

## Azure Data Factory por CLI

Azure SQL y el contenedor privado `bronze` ya se comprobaron en el portal. El [índice de evidencias](../docs/evidencias/README.md) recoge los resultados. Para aprovisionar la fábrica de desarrollo en el grupo existente, usa `azure-adf.ps1`. Ejecutarlo sin `-Apply` imprime los parámetros. Con `-Apply`, requiere la sesión de Azure CLI y devuelve la región, el estado real y el tipo de identidad de la fábrica.

```powershell
az login
./infra/azure-adf.ps1
./infra/azure-adf.ps1 -Apply
```

Con el Azure CLI portátil, ejecuta el script con `-AzPython` apuntando al `python.exe` incluido en el ZIP. Usa el mismo `AZURE_CONFIG_DIR` para iniciar sesión y aplicar.

La fábrica se aprovisiona con identidad administrada propia. Para la primera copia, `data-generation/azure_adf_prueba_permisos.sql` limita el acceso SQL de esa identidad a la lectura de `origen.PRUEBA_CONEXION`. En ADLS se requiere escritura de datos en el contenedor `bronze`. Verifica también la conectividad autorizada desde el runtime hacia Azure SQL. La regla de IP del editor de Azure no otorga acceso al runtime de Data Factory. La creación de la fábrica y el resultado del pipeline se registran por separado. [Aprovisionamiento por API](https://learn.microsoft.com/en-us/azure/data-factory/quickstart-create-data-factory-rest-api) · [Conector SQL](https://learn.microsoft.com/en-us/azure/data-factory/connector-azure-sql-database) · [Conector ADLS](https://learn.microsoft.com/en-us/azure/data-factory/connector-azure-data-lake-storage)

La prueba usa el rol **Storage Blob Data Contributor** asignado a la identidad de la fábrica en el contenedor `bronze`. Requiere los proveedores `Microsoft.DataFactory` y `Microsoft.Network` registrados. El script de copia publica servicios vinculados, datasets y el pipeline con un runtime de red virtual administrada. El endpoint privado de SQL requiere aprobación en el servidor. Ejecuta el mismo script con `-Run` cuando el estado sea `Approved`; el resultado incluye ID, estado y conteos devueltos por Data Factory. [Red administrada y endpoints privados](https://learn.microsoft.com/en-us/azure/data-factory/managed-virtual-network-private-endpoint)

```powershell
python infra/azure-sql-prueba.py --apply
./infra/azure-copy-prueba.ps1 -GrantStorage
./infra/azure-copy-prueba.ps1 -Run
```

## Entorno ejecutado

PostgreSQL 17.2 y Python 3.12 se ejecutaron localmente. Usa una base vacía y un propietario de demo capaz de crear esquemas, la extensión `pgcrypto` y los roles locales. La base compartida de trabajo queda fuera de la prueba. Para las comprobaciones de permisos se usa `SET LOCAL ROLE` sobre la conexión de administración y se revierten las escrituras de prueba.

## Candidato Fabric

El plan separa ingesta, transformación y consumo para limitar el alcance de los roles. La capacidad, región y elegibilidad deben comprobarse con la cuenta. El script de bootstrap usa la API oficial y no activa una capacidad. La prueba offline solo cubre la definición de entornos y el modo `plan`.

El portal de Azure muestra una suscripción activa, acceso Owner y Microsoft Entra ID Free. Microsoft Entra confirmó la creación de una cuenta interna para Fabric. El saldo de crédito y la capacidad de Fabric requieren comprobación adicional tras el primer inicio de sesión.

```powershell
python infra/fabric.py plan --environment dev
python infra/fabric.py plan --environment prod
# Después del inicio de sesión en Azure CLI, consultar las capacidades visibles
python infra/fabric.py capacities
# Una vez confirmados permisos, región y capacidad, bootstrap de espacios y elementos
python infra/fabric.py apply --environment dev --capacity <UUID_CAPACIDAD_CONFIRMADA>
```

Los outputs de `apply` devuelven IDs reales de espacios y elementos. Mantenlos en el espacio de trabajo local y elimina nombres de cuenta o identificadores de las evidencias que se compartan.

| Recurso | Finalidad | Validación pendiente en el tenant |
|---|---|---|
| Capacidad elegible en región aprobada | Ejecuta Fabric dentro del límite elegido | SKU, permisos de asignación, vigencia y consumo |
| Espacio de ingesta, base Fabric SQL y Lakehouse Bronze | Base escribible con seis relaciones, lectura del origen y archivo por lote | Inserción, cambio, restricciones, extractor y ruta OneLake |
| Lakehouse Silver, espacio de transformación | Datos conformes, cuarentena y reporte | Identidad que ejecuta y permisos mínimos sobre Bronze y Silver |
| Lakehouse Gold, espacio de consumo | Tablas Delta y vistas de consulta | Lectura Gold y denegación de Bronze/Silver con otro principal |
| Pipeline Data Factory | Dependencias, agenda, historial, tres rutas de alerta | Vincular ejecución y conexiones, observar cada notificación |
| Fabric Audit / Purview y auditoría SQL | Accesos con identidad, objeto y fecha | Un acceso que se pueda localizar desde la cuenta |

Para comparar la ruta, SQL Database ofrece un motor escribible y conector dedicado. El Warehouse sigue siendo posible para el escenario de prueba, con verificación explícita de integridad. Se requiere comprobar las identidades de ejecución por actividad y el canal de correo antes de fijar la arquitectura.

El bootstrap crea contenedores de trabajo y un elemento de pipeline vacío. La definición desplegable de Data Factory, las transformaciones Delta, las identidades, los permisos remotos, el gestor de credenciales y las conexiones se completan cuando se valida el tenant. Para la ruta Azure, se conservan los mismos contratos de datos y el volumen de prueba local. [API de elementos](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/item-management-overview) · [API de SQL Database](https://learn.microsoft.com/en-us/fabric/database/sql/deploy-rest-api) · [Conector SQL Database](https://learn.microsoft.com/en-us/fabric/data-factory/connector-sql-database-overview)

## Carga inicial candidata en Fabric SQL Database

La prueba offline comprobó los hashes de las seis entradas JSONL para ambos perfiles. Una vez que el elemento SQL Database exista, abre **Settings → Connection strings** y toma el servidor y el catálogo del endpoint SQL escribible. El cargador usa Entra interactivo y devuelve los seis conteos si confirma la transacción completa.

La primera comprobación usa `data-generation/fabric_probe.sql` en el editor de SQL Database. Espera una sola fila con `id=1`, `marcador=cambio_sintetico` y `revision=2`. Usa esa relación como origen de la primera actividad Copy y verifica el mismo resultado en OneLake. Esta comprobación está preparada y sigue pendiente de ejecución en Fabric.

```powershell
python -m pip install mssql-python==1.18.0
python data-generation/generate.py --profile dev --out var/fuente-dev
python data-generation/load_fabric.py --from var/fuente-dev --validate-files
python data-generation/load_fabric.py --from var/fuente-dev --server <HOST_SQL> --database <CATALOGO>
```

Primero se ejecuta el perfil de desarrollo en una base dedicada. Para el volumen completo, genera el perfil `full` y usa una base vacía. El SQL y la carga siguen pendientes de una ejecución contra Fabric. [Conexión a Fabric SQL Database](https://learn.microsoft.com/en-us/fabric/database/sql/connect) · [Autenticación de Entra con mssql-python](https://learn.microsoft.com/en-us/sql/connect/python/mssql-python/entra-authentication)

## Reproducir la carga y el medallón de Azure

Con los recursos y permisos de prueba verificados, genera el perfil en JSONL u obtén la carpeta usada en el ensayo. Instala las dependencias de Azure y ejecuta el cargador antes de iniciar la ingesta. Usa un directorio de resultados distinto para cada lote, o vuelve a usar el mismo directorio para reanudar un lote interrumpido. El flujo admite un lote activo por perfil como parte del procedimiento de operación.

```powershell
python -m pip install -r infra/requirements-azure.txt
python infra/azure-load-source.py --help
python infra/azure_bronze.py --schema origen_dev --publish --evidence var/azure-dev-inicial/bronze.json
python orchestration/run_azure.py --profile dev --evidence-dir var/azure-dev-inicial
```

El servicio vinculado `OrigenSqlPrueba` autentica a la fábrica con identidad administrada. El script de exportación puede asignar el alcance con `--grant` a los contenedores privados Silver y Gold. Sigue la [checklist de Azure](../docs/checklist-azure.md) para ver los pasos equivalentes del portal y las evidencias por etapa. La agenda de Azure y la entrega de alertas todavía requieren validación.

## Publicar el DAG nativo de Data Factory

Con la carga inicial de desarrollo y sus permisos vigentes, ejecuta `python infra/azure_dag.py --publish --schedule-stopped --run var/dag-dev.json`. El pipeline principal se llama `FinBankMedallonDev` y espera los resultados de sus pipelines de copia. **Manage → Triggers** muestra la configuración de `FinBankDev0200CDMX`. Toma el estado del trigger del índice de evidencias. El modo mostrado publica la programación detenida para validar el flujo manualmente.

### Agenda, laboratorio y alertas

El perfil de 620.250 filas y el perfil pequeño se ejecutaron dentro del grupo Azure de desarrollo. El plan de producción usa nombres independientes. Solo el DAG nativo de desarrollo está asociado a la agenda para limitar el consumo del laboratorio.

Publica las reglas asociadas a un correo de prueba con `./infra/azure-alertas.ps1 -Email <correo>`. Microsoft verifica el destinatario del grupo de acciones. La entrega se valida con Outlook. Las instancias de Azure Monitor se pueden consultar por separado. El reintento exponencial y la entrega de los tres mensajes con contexto se comprobaron con la demo SMTP local. ADF usa dos reintentos con intervalo fijo en las actividades configuradas. Consulta el índice antes de presentar las evidencias.
