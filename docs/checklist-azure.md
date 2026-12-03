# Checklist de entrega FinBank en Azure

La fecha de entrega confirmada por DataKnow es el **1 de diciembre de 2026**. Los pasos del portal sirven para reproducir y explicar el trabajo. Las evidencias indican si se obtuvieron en el portal, mediante CLI o con código.

| Estado | Hito y criterio de cierre | Ruta equivalente en la UI de Azure | Evidencia |
|---|---|---|---|
| ✅ | Azure SQL desplegado y una fila de prueba escrita | SQL databases → finbank-origen → Query editor | [Conexión y escritura](evidencias/azure-sql-conexion.md) |
| ✅ | ADLS Gen2 y contenedor privado Bronze | Storage accounts → Data storage → Containers | [Bronze creado](evidencias/azure/08-bronze-creado.png) |
| ✅ | Data Factory, identidad administrada y conexión privada a SQL | Data factories → Launch Studio → Manage → Integration runtimes y Managed private endpoints | [Preparación](evidencias/azure/10-preparacion-copia.md) |
| ✅ | Primera copia con una fila y un archivo de salida | Data Factory Studio → Monitor → Pipeline runs → CopiarPruebaConexion | [Ejecución](evidencias/azure/11-copia-bronze.json) |
| ✅ | Carga de las seis tablas de desarrollo y validación en SQL | Query editor → conteos del esquema de desarrollo | [8.132 filas](evidencias/azure/12-carga-sql-dev.json) |
| ✅ | Carga de las seis tablas al volumen completo | Query editor → conteos del esquema origen | [620.250 filas](evidencias/azure/13-carga-sql-full.json) |
| ✅ | Carga inicial de Bronze en desarrollo y volumen completo | Data Factory Studio → Monitor → Pipeline runs → FinBankBronzeIncremental | [8.132 filas](evidencias/azure/14-bronze-dev.json) · [620.250 filas y seis Parquet](evidencias/azure/15-bronze-full.json) |
| ✅ | Auditoría SQL y diagnósticos de Data Factory configurados | SQL databases → Auditing y Data factories → Diagnostic settings | [Configuración leída en Azure](evidencias/azure/16-auditoria-configurada.json) |
| ✅ | Bronze incremental revisa un alta y un cambio. La reejecución inmediata copia cero filas y cero archivos | Studio → Monitor → Pipeline runs | [2 filas](evidencias/azure/21-bronze-incremental.json) · [Lote vacío](evidencias/azure/22-bronze-replay-vacio.json) |
| ✅ | Staging recibe las 620.250 filas desde Bronze. Silver acepta 620.247 y registra tres rechazos | Studio → Monitor → Activity runs → FinBankBronzeToStage_stage y SQL → Query editor | [Staging](evidencias/azure/18-staging-full.json) · [9 de 9 pruebas y rechazos](evidencias/azure/19-medallon-full.json) |
| ✅ | Gold SQL publica cartera, fraude y CLTV después de pasar calidad | SQL databases → finbank-origen → Query editor | [Gold SQL verificado](evidencias/azure/19-medallon-full.json) |
| ✅ | Publicación inicial de Silver y Gold en ADLS | Data Factory Studio → Monitor → FinBankPublicarSilverGold y contenedores Silver/Gold | [18 Parquet y 1.533.258 filas de salida](evidencias/azure/29-silver-gold-adls.json) |
| ✅ | Los tres hechos Gold conservan sus huellas SHA-256 al reprocesar el mismo lote | SQL → Query editor y ADF → Monitor | [Staging repetido](evidencias/azure/32-staging-replay.json) · [Huellas iguales](evidencias/azure/33-identidad-gold-replay.json) |
| ✅ | El principal SQL de prueba del Analista lee Gold, recibe denegación en Staging y Silver, y carece de permiso para modificar Gold | SQL Database → Query editor | [Prueba mediante EXECUTE AS USER](evidencias/azure/20-permisos-sql.json) |
| ✅ | La identidad administrada de prueba del Analista enumera Gold y recibe dos denegaciones reales, en Bronze y Silver | Storage account → Containers → IAM y Studio → Monitor | [Prueba ADLS](evidencias/azure/25-permisos-adls.json) |
| ✅ | Historial de copia, rechazo SQL de fechas y prueba deliberada de permisos visible en Azure | Studio → Monitor → Pipeline runs y Log Analytics → Logs | [Incidente controlado](evidencias/azure/28-incidente-parquet.json) · [Eventos ADF](evidencias/azure/26-eventos-monitor.json) |
| ✅ | Azure Monitor tiene reglas de fallo, éxito y anomalía. El detector SQL emite un marcador al 200% y guarda silencio al 30% exacto | Azure Monitor → Alerts → Alert rules y Studio → Monitor → FinBankAvisoVolumen | [Reglas](evidencias/azure/35-alertas-configuradas.json) · [Prueba con datos de control](evidencias/azure/36-detector-volumen.json) · [Tres alertas disparadas](evidencias/azure/40-alertas-disparadas.json) |
| ✅ | DAG nativo ejecutado de extremo a extremo y agenda de desarrollo activada a las 02:00 CDMX | Studio → Author → Pipelines, Monitor → Pipeline runs y Manage → Triggers | [Incremental nativo](evidencias/azure/41-dag-nativo-incremental.json) · [Reejecución](evidencias/azure/42-dag-nativo-replay.json) · [Agenda activa](evidencias/azure/43-agenda-desarrollo.json) · [Prueba programada](evidencias/azure/44-disparo-programado.json) |
| ☐ | Tres alertas recibidas en Outlook | Azure Monitor → Alerts y Outlook | El destinatario confirmó el paso Verify y volvieron a dispararse las tres reglas. La entrega sigue pendiente de comprobarse en Outlook. [Reprueba](evidencias/azure/46-reprueba-alertas-azure.json). La [demo SMTP local](evidencias/desarrollo/04-notificaciones-locales.json) sí recibió las tres alertas |
| ✅ | Grupo Azure dev revalidado mediante CLI, plan prod, índice y guion | Resource groups → rg-finbank-dev → Overview y Deployments | [Infraestructura](../infra/README.md) · [Evidencias](evidencias/README.md) · [Guion](defensa.md) |

## Recorrido de Bronze en Studio

En **Author → Pipelines → FinBankBronzeIncremental**, abre la actividad **TablasOrigen**. Su actividad interna **CopiarTabla** usa el servicio vinculado de Azure SQL y escribe un Parquet por tabla y por lote. En **Monitor → Pipeline runs**, comprueba la suma de filas y archivos de las actividades de copia. El script arranca la ejecución y guarda la cota del cursor en SQL después de contrastar conteos.

La cota superior exclusiva usa `MIN_ACTIVE_ROWVERSION()`. Si la ejecución falla o cambia el conteo esperado, el límite inferior del cursor se mantiene. El esquema SQL conserva los tipos originales. El transporte `iso_v2` serializa fechas y horas en ISO para que el conector Parquet de Data Factory las cargue de vuelta a SQL sin interpretar fechas como intervalos. El historial conserva el primer intento y el reintento como ejecuciones distintas.

## Capturas para la defensa

Abre el [grupo de recursos](evidencias/azure/52-azure-grupo-recursos.jpg) y los [contenedores privados](evidencias/azure/53-adls-contenedores-final.jpg). En Studio, pasa al [diseño en Author](evidencias/azure/48-adf-author-medallon.jpg) y al [historial en Monitor](evidencias/azure/49-adf-monitor-historial.jpg). Abre la [ejecución incremental](evidencias/azure/50-adf-monitor-incremental.jpg) para mostrar publicación y confirmación del cursor. En una ejecución inicial, abre el [detalle de Copy de movimientos](evidencias/azure/51-adf-copy-movimientos.jpg). Las 500.000 filas de esa actividad son parte de las 620.250 del lote inicial completo.

El [índice de evidencias](evidencias/README.md#capturas-del-portal-del-28-de-noviembre) enlaza cada captura con su registro.

## Conteos de carga en el portal

En **finbank-origen → Query editor** puedes comprobar el perfil completo con esta consulta. Sustituye `origen` por `origen_dev` para ver desarrollo. La carga inicial tuvo 620.250 filas. Después del alta sintética el origen completo tiene 620.251, y movimientos pasa de 500.000 a 500.001. El artefacto de carga conserva los conteos del momento inicial.

```sql
SELECT 'clientes' AS tabla, COUNT_BIG(*) AS filas FROM origen.TB_CLIENTES_CORE
UNION ALL SELECT 'productos', COUNT_BIG(*) FROM origen.TB_PRODUCTOS_CAT
UNION ALL SELECT 'sucursales', COUNT_BIG(*) FROM origen.TB_SUCURSALES_RED
UNION ALL SELECT 'movimientos', COUNT_BIG(*) FROM origen.TB_MOV_FINANCIEROS
UNION ALL SELECT 'obligaciones', COUNT_BIG(*) FROM origen.TB_OBLIGACIONES
UNION ALL SELECT 'comisiones', COUNT_BIG(*) FROM origen.TB_COMISIONES_LOG;
```

La carga observada se hizo por CLI con `infra/azure-load-source.py`. El cargador coteja los hashes del manifiesto y confirma una transacción por perfil después de verificar los conteos en Azure SQL.

## Recorrido de staging, calidad y Gold

1. En **Data Factory Studio → Monitor → Pipeline runs**, abre `0213f502-fe29-4d62-bb22-041110556cef`. Las actividades de staging leen del lote Bronze ISO `dcd3466f-1d4a-4662-9bee-a0278eadbb98` y escriben las seis tablas de `stage`. Abre **Output** para ver filas leídas y escritas.
2. Para diagnosticar un conector, revisa **Manage → Managed private endpoints** y **Manage → Linked services → Test connection**. Luego abre **Monitor → Activity runs → Error**. En el primer intento, el lector interpretó fechas de Parquet como intervalos. El lote ISO corrigió ese transporte. El segundo intento de Bronze de desarrollo también detectó que el cliente SQL perdió la sesión mientras ADF terminaba. Se repitió con consultas periódicas para conservar el bloqueo.
3. En **SQL databases → finbank-origen → Query editor**, muestra los descartes y la cartera con `SELECT tabla, clave, motivo FROM silver.rechazos` y `SELECT id_oblig, dias_mora, clasificacion, saldo_cop, provision_cop FROM gold.fact_cartera WHERE id_oblig=1`. Ejecuta `SELECT COUNT_BIG(*) FROM gold.kpis_diarios_cartera` para ver las filas de KPI. Las transformaciones se ejecutaron por código contra Azure SQL. La consulta demuestra su resultado desde el portal.
4. En la cuenta de almacenamiento, abre **Data storage → Containers**. En Bronze contrasta las rutas del JSON con la carpeta fechada y el UUID del lote. El UUID de carpeta y el Run ID de la actividad hija de Data Factory tienen funciones distintas. La ruta nativa usa como identificador de lote el Run ID del pipeline padre; el script manual genera un UUID independiente. Consulta el índice para confirmar el estado de la exportación de Silver y Gold.
5. En **SQL database → Auditing**, confirma que la auditoría está habilitada. En **Log Analytics workspaces → Logs**, busca `SQLSecurityAuditEvents` en la tabla `AzureDiagnostics` o su tabla específica. Usa `ADFPipelineRun` para ver diagnósticos de Data Factory. Ya se observan eventos de ADF en el workspace. La [primera reconsulta de auditoría SQL](evidencias/azure/47-reconsulta-auditoria-sql.json) devolvió cero filas. El [29 de noviembre se observaron 21 eventos](evidencias/azure/55-eventos-auditoria-sql.json), incluidos seis de autenticación y seis de RPC en finbank-origen.

## DAG y agenda

En **Data Factory Studio → Author → Pipelines → FinBankMedallonDev**, revisa Preparar → SiHayCambios. Si hay filas, el DAG espera cada ejecución hija, copia de Bronze a staging, transformación transaccional con pruebas, exportación y confirmación del cursor. El ensayo sin cambios está en [34 · DAG sin cambios](evidencias/azure/34-dag-sin-cambios.json). La ruta **Manage → Triggers** muestra la agenda configurada para las 08:00 UTC, que corresponden a las 02:00 en Ciudad de México en esta implementación. El trigger está activo para desarrollo. El pipeline padre ejecutó sus fases con dos cambios y confirmó el cursor. El [JSON de la agenda](evidencias/azure/43-agenda-desarrollo.json) registra el estado Started. El [historial en Monitor](evidencias/azure/49-adf-monitor-historial.jpg) muestra la ejecución de las 02:00 del 28 de noviembre. El [registro de la agenda diaria](evidencias/azure/54-agenda-diaria-adf.json) confirma también la del 29. Ambas registraron cero filas en Preparar y ejecutaron EvaluarVolumen y ConfirmarVacio. El incremental de dos filas precede a EvaluarVolumen.

En **Monitor → Trigger runs**, busca `FinBankPruebaRelojDev` y abre el Run ID hijo. Para la prueba se programó un único inicio futuro sin calendario avanzado, con una ventana de cinco minutos. El [disparo](evidencias/azure/44-disparo-programado.json) y [su DAG](evidencias/azure/45-dag-disparo-programado.json) terminaron con éxito y cero filas nuevas. El primer ensayo con hora avanzada y un inicio idéntico quedó sin evento en la ventana observada. Los dos triggers de control se detuvieron después de la prueba.

Ejecuta un solo coordinador por perfil. Las fechas y marcas de lote se conservan en UTC. El cursor captura altas y el último estado de cada fila modificada. Los borrados y el historial de múltiples cambios dentro de la misma ventana requieren CDC del motor.

## Comprobaciones del diseño

El Run ID identifica la ejecución y el ID de lote identifica los archivos procesados. El transporte ISO corrigió la lectura de fechas en staging. Las pruebas de reejecución y permisos se registraron por separado. La cuarentena conserva la clave y el motivo del rechazo. Los hashes de los datos sintéticos son seudónimos.

## Alertas de Azure en el portal

En **Azure Monitor → Alerts → Alert rules**, filtra por FinBank. Abre fallo, éxito y volumen para ver el recurso, la métrica y su dimensión Name. En **Azure Monitor → Alerts**, verifica las tres instancias de alerta y su hora. En **Action groups → finbank-monitor-dev** revisa el estado del destinatario. En Outlook conserva asunto y fecha de recepción. La prueba manual del grupo de acciones devolvió `Free subscription not supported`. Los disparos se reprodujeron con ejecuciones reales de ADF. El enlace de verificación y el correo del destinatario se mantienen fuera de la evidencia.

La anomalía usa una ventana de siete lotes y la desviación absoluta frente a la media, con umbral estrictamente superior al 30%. La prueba en Azure SQL usó siete valores sintéticos de 100, comparó 130 y 300 y registró el marcador de 300 en ADF. El marcador se puede abrir en Monitor para ver los parámetros del caso.
