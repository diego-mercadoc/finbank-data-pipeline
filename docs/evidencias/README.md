# Evidencias del proyecto

La [conexión y escritura de prueba en Azure SQL](azure-sql-conexion.md) se confirmaron mediante las capturas del editor. La [primera copia de Azure SQL a Bronze](azure/11-copia-bronze.json) también quedó confirmada por Data Factory.

## Capturas de Azure del 27 de noviembre de 2026

Los recortes conservan los resultados visibles y omiten la barra de direcciones, los datos de cuenta y los identificadores de suscripción.

| Captura | Qué demuestra | Cómo reproducir |
|---|---|---|
| [01 · Despliegue SQL](azure/01-despliegue-sql.png) | Fase 2. Despliegue completado de Azure SQL | Abrir el despliegue de SQL en `rg-finbank-dev → Deployments` |
| [02 · Conexión SQL](azure/02-conexion-sql.png) | Fase 1. El editor devuelve `finbank-origen` | Ejecutar `SELECT DB_NAME() AS base_de_datos;` |
| [03 · Escritura SQL](azure/03-escritura-sql.png) | Fase 1. La fila sintética tiene revisión 2 | Ejecutar `data-generation/fabric_probe.sql` en el editor |
| [04 · Despliegue de Storage](azure/04-despliegue-storage.png) | Fase 2. Despliegue completado de la cuenta de almacenamiento | Abrir el despliegue de Storage en `rg-finbank-dev → Deployments` |
| [05 · Configuración de Storage](azure/05-configuracion-storage.png) | Fase 2. Espacio de nombres jerárquico activo, nivel Hot y acceso anónimo deshabilitado | Abrir `Storage account → Overview → Properties` |
| [06 · Contenedores antes de Bronze](azure/06-contenedores-antes-de-bronze.png) | Fase 2. Vista previa a la creación de `bronze`. Solo figura `$logs` | Abrir `Storage account → Data storage → Containers` |
| [07 · Configuración de Bronze](azure/07-configuracion-bronze.png) | Fase 2. Formulario con nombre `bronze` y acceso privado, antes de guardar | Abrir `Containers → Add container` e introducir el nombre |
| [08 · Bronze creado](azure/08-bronze-creado.png) | Fase 2. El portal confirma la creación de `bronze` y lo lista con acceso Private | Abrir `Storage account → Data storage → Containers` |
| [09 · Despliegue de Data Factory](azure/09-despliegue-data-factory.json) | Fase 2. Azure REST confirmó `Succeeded` e identidad administrada asignada por el sistema. Evidencia de CLI | Ejecutar `infra/azure-adf.ps1 -Apply` con una sesión de Azure CLI |
| [10 · Preparación de la copia](azure/10-preparacion-copia.md) | Fases 2 y 3. Permisos de prueba en SQL y Bronze, pipeline publicado y estado de conectividad | Consultar la definición y el endpoint privado por Azure CLI |
| [11 · Primera copia a Bronze](azure/11-copia-bronze.json) | Fases 3 y 4. Data Factory reportó una fila leída, una copiada y un archivo escrito. Run `53905661-9080-4666-9d11-31daea8c0a8c` del 27 de noviembre | Ejecutar `infra/azure-copy-prueba.ps1 -Run` y comprobar el resultado de la actividad |
| [12 · Carga SQL de desarrollo](azure/12-carga-sql-dev.json) | Fase 1. Seis tablas y 8.132 filas en Azure SQL | Ejecutar `infra/azure-load-source.py --schema origen_dev` con los archivos del perfil dev |
| [13 · Carga SQL de volumen completo](azure/13-carga-sql-full.json) | Fase 1. Seis tablas y 620.250 filas en Azure SQL | Ejecutar `infra/azure-load-source.py --schema origen` con los archivos del perfil full |

Ejecuciones observadas el 26 de noviembre de 2026 en Ciudad de México. Los archivos usan UTC en las marcas de tiempo. Los perfiles se ejecutaron en bases vacías, desde un clon limpio del commit `0803ef6`.

| Artefacto | Requisito y resultado | Reproducción | ID o contexto |
|---|---|---|---|
| [01 · carga SQL completa](volumen-completo/01-carga-sql.json) | Fase 1, conteos de las seis tablas, 620.250 filas, 15 meses válidos, versiones CSV/JSONL y hashes | `demo.py --profile full` | Carga previa al DAG |
| [01 · carga SQL de desarrollo](desarrollo/01-carga-sql.json) | Fase 1, 8.132 filas y manifiestos | `demo.py --profile dev --with-alerts` | Carga previa al DAG |
| [02 · medallón a volumen completo](volumen-completo/02-medallion.json) | Fase 3, archivos Parquet comprobados, carga inicial, incremental 2, replay 0, nueve pruebas y SHA-256 Gold idéntico | `demo.py --profile full` | Inicial `c1e7b34c-b392-45d7-bbb1-07d705491b23`, incremental `2b056b2d-40e1-4a6a-983d-76dc5e116c61`, replay `7ca77e8f-8487-4df6-b1cf-a5ebfd1f0217` |
| [02 · duplicado y huérfano](desarrollo/02-medallion.json) | Fase 3, versión exacta repetida sin cambiar Gold y referencia huérfana en cuarentena | `demo.py --profile dev --with-alerts`, escenario `duplicado_y_huerfano` | `dcda6c45-d039-4fbb-bf55-dc33ec3dae3f` |
| [03 · calidad Silver](volumen-completo/03-calidad-silver.json) | Fase 3, nulos por atributo, rechazos y porcentaje conforme | `demo.py --profile full` | `c1e7b34c-b392-45d7-bbb1-07d705491b23` |
| [04 · recepción SMTP](desarrollo/04-notificaciones-locales.json) | Fases 4 y 5, éxito, fallo al tercer intento y anomalía de 30 frente a siete lotes de 10 antes de Silver | `demo.py --profile dev --with-alerts` | Éxito `6635e560-15cb-4e03-b003-44bb4f119e6d`, fallo `13f7f2b0-5188-42cf-955f-7da350de53e5`, anomalía `2d26f0d4-04e2-4c9c-87e6-0c0917f07191` |
| [05 · historial de desarrollo](desarrollo/05-historial-local.json) y [05 · historial completo](volumen-completo/05-historial-local.json) | Fase 4, número de intento, etapas, orden, estado y tiempos | Consultar `operacion.etapas` o reproducir la demo | Una fila por tarea e intento, IDs en cada log |
| [06 · permisos](desarrollo/06-permisos-locales.json) | Fase 5, SELECT Gold autorizado, Bronze/Silver denegados con 42501 y UPDATE Gold denegado para Analista | `demo.py --profile dev --with-alerts`, prueba `check_access` | Prueba después de las ejecuciones, identidad y hora en cada registro |

## Revisión cruzada del 26 de noviembre de 2026

| Artefacto | Observación | Reproducción |
|---|---|---|
| [07 · reversión de Gold](revision/07-rechazo-publicacion-gold.json) | La ejecución `672f6838-f1fa-4a9d-8125-48e8f20a0c7c` registra un fallo de calidad y estado Gold revertido. El Analista conserva los mismos hechos y segmento publicados. | `python orchestration/demo.py` con perfil `dev` y `--with-alerts` |
| [08 · replay y concurrencia](revision/08-reejecucion-y-concurrencia.json) | Once relaciones Gold equivalentes, reintento del mismo lote con dos revisiones y espera por un escritor observada. El siguiente replay incorpora cero. | `python orchestration/verify_replay.py` con dos bases vacías y archivos del perfil `dev` |
| [09 · volumen completo y alerta](revision/09-resumen-revision.json) | Clon limpio con 620.250, 2 y 0 revisiones. Reintento de transporte y único mensaje SMTP recibido antes de Silver en el escenario de desviación del 200%. | Ejecutar la demo `full` y luego la de `dev --with-alerts` en bases independientes |

Reproducción del chequeo adicional con dos bases vacías. Genera primero los archivos de desarrollo en `var/fuente`.

```powershell
python data-generation/generate.py --profile dev --out var/fuente
createdb finbank_replay_a
createdb finbank_replay_b
python orchestration/verify_replay.py --database-a "postgresql://localhost/finbank_replay_a" --database-b "postgresql://localhost/finbank_replay_b" --from var/fuente --work var/replay --evidence var/evidencia-replay
```

## Ejecuciones de Azure del 27 de noviembre

- [12 y 13 · Carga de origen SQL](azure/12-carga-sql-dev.json) con [perfil completo](azure/13-carga-sql-full.json). Seis conteos validados por CLI en Azure.
- [14 · Bronze de desarrollo](azure/14-bronze-dev.json) y [15 · Bronze completo](azure/15-bronze-full.json). JSON de ejecuciones reales consultadas en ADF por REST.
- [16 · Auditoría configurada](azure/16-auditoria-configurada.json). Azure confirmó el workspace, las categorías de diagnóstico y la auditoría SQL.

- [17 · Bronze ISO](azure/17-bronze-full-iso.json), [18 · staging](azure/18-staging-full.json) y [19 · medallón en Azure SQL](azure/19-medallon-full.json). Lote completo, nueve pruebas y tres rechazos, con conteos en ADF Monitor y Query editor.
- [20 · Permisos SQL](azure/20-permisos-sql.json) y [25 · Permisos ADLS](azure/25-permisos-adls.json). Suplantación SQL y una identidad administrada dedicada a lectura Gold, respectivamente.
- [21 · Incremental](azure/21-bronze-incremental.json), [22 · replay de origen](azure/22-bronze-replay-vacio.json) y [23 · staging incremental](azure/23-staging-incremental.json). Run IDs independientes con dos filas y luego cero.
- [24 · Huella inicial de los tres hechos](azure/24-gold-hashes-inicial.json), [26 · eventos de ADF en Log Analytics](azure/26-eventos-monitor.json), [27 · medallón de desarrollo](azure/27-medallon-dev.json) y [28 · incidente de fechas en staging](azure/28-incidente-parquet.json).

- [29 · Exportación completa de Silver y Gold](azure/29-silver-gold-adls.json), [31 · KPIs del incremental](azure/31-medallon-incremental.json) y [32 · staging del mismo lote](azure/32-staging-replay.json). Reproducción desde Monitor de ADF y Query Editor de Azure SQL.

- [33 · Identidad de los hechos Gold tras replay](azure/33-identidad-gold-replay.json) y [34 · DAG de desarrollo sin cambios](azure/34-dag-sin-cambios.json).

- [35 · Reglas de Azure Monitor](azure/35-alertas-configuradas.json) y [36 · Detección de volumen en Azure](azure/36-detector-volumen.json). La prueba usa una ventana de control sintética y guarda el marcador ADF. La recepción por correo depende de la verificación de Outlook.

- [37 · Métricas de Monitor](azure/37-metricas-adf.json) para filas, bytes y duración. [38 · Exportación incremental](azure/38-silver-gold-incremental.json) confirma los 18 archivos después de la actualización. [39 · Fallo controlado](azure/39-fallo-controlado-adls.json) valida que Bronze y Silver permanecen privados.

- [40 · Alertas disparadas](azure/40-alertas-disparadas.json). Estado de fallo, éxito y volumen consultado en Azure Alerts Management el 27 de noviembre, hora de Ciudad de México.

- [41 · DAG nativo con cambios](azure/41-dag-nativo-incremental.json), [42 · reejecución nativa](azure/42-dag-nativo-replay.json) y [43 · agenda activa](azure/43-agenda-desarrollo.json). Incluyen estados, tiempos y Run IDs de pipelines hijos cuando aplican.

- [44 · Ejecución por trigger](azure/44-disparo-programado.json) y [45 · DAG lanzado por la agenda de control](azure/45-dag-disparo-programado.json). Ambos terminaron con éxito. La agenda de control está detenida.

- [46 · Reprueba de reglas tras Verify](azure/46-reprueba-alertas-azure.json) y [47 · Reconsulta de auditoría SQL](azure/47-reconsulta-auditoria-sql.json). Se volvieron a registrar los tres disparos. Outlook sigue sin confirmación. La consulta de auditoría de ese día devolvió cero filas.

## Capturas del portal del 28 de noviembre

| Captura | Qué se ve | Registro complementario |
|---|---|---|
| [48 · Diseño del pipeline](azure/48-adf-author-medallon.jpg) | En Author, el diseño publicado de FinBankMedallonDev muestra la decisión por volumen y la ruta de Bronze, staging, Silver/Gold y publicación. | [DAG incremental](azure/41-dag-nativo-incremental.json) |
| [49 · Historial de ejecuciones](azure/49-adf-monitor-historial.jpg) | Monitor muestra el disparo diario del 28 de noviembre a las 02:00, hora de Ciudad de México. El registro de Azure conserva los Run IDs y las actividades de ese día y del 29. Ambas ejecuciones procesaron cero filas. | [Registro de la agenda diaria](azure/54-agenda-diaria-adf.json) |
| [50 · Ejecución incremental](azure/50-adf-monitor-incremental.jpg) | Monitor muestra el Run ID 0590c2d6-86e1-4813-96aa-4ce75c2064c6 y las actividades de publicación y confirmación completadas. El portal muestra el diagrama actual. La ejecución de dos filas es anterior a la incorporación de EvaluarVolumen. | [Historial de actividades del incremental](azure/41-dag-nativo-incremental.json) |
| [51 · Copy de movimientos](azure/51-adf-copy-movimientos.jpg) | La actividad CopiarTabla llevó 500.000 movimientos de Azure SQL a un Parquet en ADLS Gen2. Silver aceptó 499.997 movimientos y envió tres a cuarentena. | [Lote inicial de 620.250 filas](azure/15-bronze-full.json) y [validación en Silver](azure/19-medallon-full.json) |
| [52 · Grupo de recursos](azure/52-azure-grupo-recursos.jpg) | El grupo de desarrollo muestra Data Factory, Azure SQL, la identidad administrada y las reglas de alerta. | [Infraestructura](../../infra/README.md) |
| [53 · Contenedores finales](azure/53-adls-contenedores-final.jpg) | Bronze, Silver y Gold aparecen con nivel de acceso anónimo Private en ADLS Gen2. | [Prueba de permisos del Analista](azure/25-permisos-adls.json) y [exportación a Parquet](azure/29-silver-gold-adls.json) |

Los [conteos de la carga SQL](azure/13-carga-sql-full.json) y los [resultados de Silver y Gold](azure/19-medallon-full.json) tienen registros de Azure para respaldar la demo en Query editor.

## Auditoría SQL observada el 29 de noviembre

La [consulta de Log Analytics](azure/55-eventos-auditoria-sql.json) encontró 21 eventos de auditoría. En la base finbank-origen se registraron seis autenticaciones exitosas y seis llamadas RPC completadas. Hubo otros nueve eventos de cambio de sesión de auditoría. El resultado conserva los conteos y la hora del último evento por categoría. La recepción de alertas en Outlook sigue pendiente.
