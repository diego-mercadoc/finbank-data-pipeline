# Decisión de arquitectura

La ruta implementada es **Banca + Azure Data Factory** con Azure SQL Database y ADLS Gen2 en Central US. La prueba de capacidad de Fabric se rechazó en el portal. Azure aceptó los recursos del entorno de desarrollo y Data Factory demostró la primera copia por Private Link. La tabla conserva las alternativas evaluadas.

## Sector

| Opción | Filas mínimas | Afinidad y tiempo de implementación | Decisión |
|---|---:|---|---|
| Banca | 620.250 | Alta afinidad con proyectos financieros. Cartera, fraude y rentabilidad se pueden defender a partir de registros concretos. | Elegido |
| Retail | 1.855.950 | Familiar para BI. Requiere coordinar inventario, ventas y devoluciones, además de definir exposición para la conversión. | Descartado |
| Salud | 7.102.082 | Mayor volumen, sensibilidad y trabajo para defender umbrales clínicos, históricos y epidemiología. | Descartado |
| Logística | 2.551.000 | Requiere justificar normalización de cinco métricas, SLA y orden de eventos. Menor afinidad directa. | Descartado |

## Plataforma

| Ruta | Cobertura y costo | Decisión |
|---|---|---|
| Banca + Azure Data Factory | Azure SQL, ADLS Gen2, ADF y Azure Monitor. Transforma en Azure SQL y publica archivos Parquet en ADLS. | Implementado y verificado en el entorno de desarrollo. |
| Banca + Fabric | SQL Database escribible, OneLake/Delta, Data Factory y monitor en una suite. Tiempo de montaje esperado menor bajo capacidad de prueba elegible. La arquitectura necesita probar auditoría de lecturas, identidad por actividad y entrega de correo de extremo a extremo. | Se evaluó primero. El portal dejó activa la prueba de Power BI e indicó que la capacidad de prueba de Fabric no estaba disponible. |
| Banca + Azure/Databricks | Azure SQL → ADLS Gen2 → Delta con Data Factory/Jobs, Key Vault, Log Analytics y Action Group. Unity Catalog facilita gobierno y coincide con la experiencia de Diego. Microsoft exige convertir una suscripción Azure Free Trial a pago por uso para habilitar Azure Databricks. | Fuera del alcance de una cuenta con límite de prueba y sin activación de pago. |
| Banca + AWS | RDS, S3, Glue, Step Functions, IAM y SNS son una solución viable con las cuotas y el plan adecuados. Mayor configuración y menor afinidad. | Fuera de la primera elección, cuenta sin verificar. |
| Banca + GCP | Cloud SQL, GCS, BigQuery e IAM permiten el flujo. El mínimo de infraestructura del ejercicio enumera Composer, con impacto en costo y tiempo aunque el enunciado admite Workflows para la orquestación. | Fuera de la primera elección, cuenta sin verificar. |

Microsoft documenta una prueba de Fabric de 60 días cuya elegibilidad depende del tenant, la licencia y la región. También documenta un camino con correo personal mediante el alta gratuita de Azure, un usuario de Microsoft Entra ID y activación en Fabric. El origen candidato es Fabric SQL Database para tener operaciones transaccionales y un conector dedicado. El endpoint del Lakehouse sirve para consultar y Warehouse queda como variante escribible para pruebas. [Fabric con correo personal](https://learn.microsoft.com/en-us/fabric/fundamentals/free-trial-account-personal-email) · [Capacidad de prueba](https://learn.microsoft.com/en-us/fabric/get-started/fabric-trial) · [Endpoint SQL de Lakehouse](https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-sql-analytics-endpoint) · [Conector SQL Database](https://learn.microsoft.com/en-us/fabric/data-factory/connector-sql-database-overview) · [Ingesta a Warehouse](https://learn.microsoft.com/en-us/fabric/data-warehouse/ingest-data)

Los espacios o elementos independientes permiten ofrecer Gold con permiso de lectura específico. Se debe probar con un segundo principal: un VIEWER general en un espacio compartido puede tener acceso a más elementos del previsto. El registro de actividades depende de permisos de auditoría, y debe verificarse que la evidencia identifica una consulta o lectura con suficiente granularidad. [Roles de Lakehouse](https://learn.microsoft.com/en-us/fabric/data-engineering/workspace-roles-lakehouse) · [Identidad de workspace](https://learn.microsoft.com/en-us/fabric/security/workspace-identity) · [Auditoría de actividades](https://learn.microsoft.com/en-us/fabric/admin/track-user-activities)

El conector dedicado de SQL Database documenta autenticación con cuenta organizacional. La prueba debe demostrar la identidad de ingesta. Si usar ese conector incumple el requisito de identidad de servicio, hay que verificar una ruta con notebook y principal Entra, o descartar la combinación. Una identidad de workspace para ejecutar un notebook requiere habilitación en el tenant y permisos sobre su workspace. [Autenticación del conector](https://learn.microsoft.com/en-us/fabric/data-factory/connector-sql-database) · [Identidad para notebooks](https://learn.microsoft.com/en-us/fabric/data-factory/notebook-activity)

Fabric documenta un intervalo de reintento fijo. Para el backoff exponencial se requiere una espera explícita de 30 y 60 segundos entre tres intentos, preservando el estado de fallo al agotarlos. La actividad de Outlook requiere una conexión válida y un buzón. Las identidades de servicio requieren permisos de Graph. La habilitación de la capacidad Fabric por sí sola deja pendiente verificar ese buzón y observar la recepción desde cada rama. [Política de actividades](https://learn.microsoft.com/rest/api/fabric/articles/item-management/definitions/datapipeline-definition) · [Actividad de Outlook](https://learn.microsoft.com/en-us/fabric/data-factory/outlook-activity)

La oferta gratuita de Azure en México está sujeta a elegibilidad y anuncia 200 USD de crédito por 30 días con protección del gasto. Puede pedir una autorización de tarjeta temporal y reversible. La prueba de Azure Databricks tiene condiciones de suscripción propias. AWS y Google Cloud quedan como alternativas que requieren verificar servicios, cuotas y costos en la cuenta. [Cuenta gratuita de Azure](https://azure.microsoft.com/es-mx/pricing/purchase-options/azure-account/) · [Requisitos de Azure Databricks](https://learn.microsoft.com/en-us/azure/databricks/getting-started/free-trial) · [Capa gratuita de AWS](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier.html) · [Precios de Composer](https://cloud.google.com/products/managed-service-for-apache-airflow/pricing)

## Plan inicial de evaluación de Fabric

1. Completa el registro gratuito de Azure, crea un usuario de Entra para Fabric y actívalo en Fabric. Comprueba capacidad y permisos del tenant. Crea un workspace de prueba en capacidad elegible, SQL Database, Lakehouse y pipeline de un solo lote. Carga una fila sintética y demuestra lectura de tablas origen por el pipeline.
2. Comparte únicamente Gold con un segundo principal. Verifica lectura Gold, denegación en Bronze/Silver y un evento de auditoría con identidad, objeto y fecha. Verifica qué identidad ejecuta la copia y cada transformación.
3. Comprueba autenticación del envío, recepción, historial, reintentos y horario. Si alguna condición no se cumple, registra el resultado y vuelve a evaluar las plataformas con una cuenta que permita cubrirla.

## Ajustes al diseño

- La evaluación de conectores dio prioridad a SQL Database como fuente con capacidad de escritura. Warehouse quedó como alternativa.
- El candado de origen se acotó a la toma de la frontera del lote. El manifiesto guarda rutas, filas, bytes y SHA-256. El flujo se verificó desde un clon limpio.

El correo de entrega se recibió el 26 de noviembre de 2026 y fija el martes 1 de diciembre de 2026 como fecha límite. La convocatoria prioriza evidencias de implementación y ejecución en nube y pide que el candidato realice la prueba.
