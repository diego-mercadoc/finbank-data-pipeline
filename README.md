# FinBank · Incremental banking data on Azure

[Portfolio](https://github.com/diego-mercadoc) / Data engineering · [Run evidence](docs/evidencias/README.md) · [SQL transformations](pipelines/azure-silver-gold.sql) · [Data model](docs/er.md)

**Can the same banking batch run twice without changing the delinquency metrics?** I tested that question with synthetic financial records. Azure Data Factory moved changes from Azure SQL into ADLS Gen2. SQL quality checks separated invalid records before aggregation.

| Run | Recorded result |
|---|---|
| Initial load | 620,250 rows in six Parquet files |
| Incremental load | One insert and one update |
| No new changes | Zero rows copied |
| Quality checks | Nine checks passed and three rows went to quarantine |
| Replay | The digests of all three Gold fact tables stayed unchanged |

The [Azure checklist](docs/checklist-azure.md) documents the runs. The [local demo](orchestration/demo.py) uses PostgreSQL so the transformation logic can also be explored outside Azure.

## Guía técnica en español

---

FinBank es un proyecto de banca y servicios financieros. El caso se eligió por la afinidad con datos financieros y porque permite seguir un cambio en una obligación hasta el indicador de mora. El pipeline usa Azure SQL Database, Data Factory y ADLS Gen2 en Central US. La cuenta tenía acceso a la prueba de Power BI, pero el portal no ofrecía capacidad de prueba de Fabric. PostgreSQL y Python sirvieron para probar la lógica con datos sintéticos antes de llevarla a Azure. En la [checklist](docs/checklist-azure.md) están las rutas del portal y los resultados de las ejecuciones.

## Resultado en Azure

Azure Data Factory extrajo 620.250 filas iniciales a seis Parquet. Después copió un alta y una actualización en dos archivos. Una ejecución sin cambios copió cero filas. Azure SQL verificó las nueve pruebas de calidad y dejó tres filas en cuarentena. Los tres hechos Gold conservaron sus huellas al reprocesar el lote incremental.

```mermaid
flowchart LR
    A[Azure SQL origen] -->|ADF con identidad administrada y Private Link| B[ADLS Bronze]
    B -->|ADF Copy| C[Azure SQL staging]
    C --> D[Azure SQL Silver y cuarentena]
    D --> E[Azure SQL Gold y pruebas]
    D --> F[ADLS Silver]
    E --> G[ADLS Gold]
    H[Azure Monitor] -.-> B
```

La exportación inicial escribió 18 archivos en Silver y Gold. Para revisar el diseño, las ejecuciones y el entorno desplegado, abre el [índice de capturas del portal](docs/evidencias/README.md#capturas-del-portal-del-28-de-noviembre). Revisa los Run IDs, el alcance de los roles y el estado de la agenda en la [checklist de Azure](docs/checklist-azure.md).

## Resultado de la demo local

| Escenario | Revisiones nuevas para Bronze | Filas vigentes aceptadas en Silver | Resultado |
|---|---:|---:|---|
| Inicial, desarrollo | 8.132 | 8.129 | 9 pruebas aprobadas |
| Inicial, volumen completo | 620.250 | 620.247 | 9 pruebas aprobadas |
| Incremental, volumen completo | 2 | 620.248 | Un alta y una actualización, 9 pruebas aprobadas |
| Reejecución, volumen completo | 0 | 620.248 | Tres hechos Gold con SHA-256 idéntico al incremental |

Las vistas Gold publican cartera, actividad regulatoria, cuentas observadas y perfil comercial. La demo de desarrollo agrega un duplicado exacto y una referencia huérfana, prueba permisos de PostgreSQL y captura mensajes recibidos por SMTP local. Consulta los resultados por ejecución en [el índice de evidencias](docs/evidencias/README.md).

La publicación de Gold espera a que pasen las comprobaciones. La demo provoca una prueba fallida y comprueba, con el rol Analista, que sigue visible la versión anterior.

## Arquitectura de la demo local

```mermaid
flowchart LR
    A["Generador<br/>CSV y JSONL"] --> B["PostgreSQL<br/>seis tablas y revisiones"]
    B --> C["Bronze<br/>cursor y Parquet"]
    C --> D["Silver<br/>tipos, calidad y protección"]
    D --> E["Gold<br/>hechos, dimensiones y KPIs"]
    D --> F["Cuarentena y calidad"]
    E --> G["Pruebas y registro de ejecución"]
    C --> H["Anomalía de volumen"]
    G --> H["Canal de notificación"]
```

En Azure, Data Factory lee el origen SQL por Private Link y escribe Parquet en el contenedor Bronze con su identidad administrada. Los contenedores Silver y Gold se aprovisionaron con acceso privado. [Decisión y prueba de acceso](docs/decision.md) · [Infraestructura](infra/README.md) · [ER del origen](docs/er.md).

## Reproduce desde un clon limpio

Usa Python 3.12, PostgreSQL 17 y Git. Emplea una instancia local de prueba y una cuenta con permisos para crear bases, extensiones y roles. Los comandos se ejecutan desde la raíz del clon. Si `psql` no está en el PATH, define `PSQL` con la ruta del ejecutable. Configura la autenticación con libpq. Para el ensayo se usó una instancia de laboratorio limitada a `127.0.0.1`.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt

createdb finbank_dev
& $py orchestration/demo.py --database "postgresql://localhost/finbank_dev" --profile dev --work var/dev --evidence var/evidencias-dev --with-alerts

createdb finbank_full
& $py orchestration/demo.py --database "postgresql://localhost/finbank_full" --profile full --work var/full --evidence var/evidencias-full
```

Los comandos suponen que `createdb` y libpq usan el usuario y el puerto de tu instancia. Si configuraste otros valores, usa las mismas opciones de conexión en `createdb` y en `--database`. La demo de alertas abre temporalmente el puerto local 8025. Puedes elegir otro mediante `--smtp-port`. Cada demo espera una base vacía. Los artefactos de trabajo, Parquet y resultados de nuevas ejecuciones quedan bajo `var/`.

Para ejecutar la fuente y el pipeline por pasos en una base nueva:

```powershell
& $py data-generation/generate.py --profile dev --out var/fuente
& $py data-generation/load.py --database "<CONEXION_LIBPQ>" --from var/fuente
& $py orchestration/run.py --database "<CONEXION_LIBPQ>" --archive var/bronze
psql "<CONEXION_LIBPQ>" -f data-generation/incremental.sql
& $py orchestration/run.py --database "<CONEXION_LIBPQ>" --archive var/bronze
& $py orchestration/run.py --database "<CONEXION_LIBPQ>" --archive var/bronze
```

## Alcance operativo

- El incremental real está en la extracción SQL y el archivado de Bronze. Silver reconstruye el estado vigente a partir de las versiones y Gold recalcula hechos afectados por ventanas históricas. El perfil completo valida el comportamiento local con el volumen pedido.
- La unidad de reintento es la tarea, con tres intentos y esperas de 1 y 2 segundos en local. El JSON del orquestador registra las 02:00 de Ciudad de México. El DAG nativo de desarrollo se ejecutó en Azure y su agenda figura activa a las 02:00 de Ciudad de México. Las tres alertas se dispararon en Azure Monitor y la recepción por correo está por confirmar.
- La cartera se publica para la fecha de corte, y preserva instantáneas reales de cortes distintos. El origen entrega la mora actual. La demo prueba una corrección del mismo corte.
- El repositorio Git se mantiene local antes de la revisión y autorización para compartirlo. Los datos tienen identificadores, tasas y tipos de cambio sintéticos. Consulta las limitaciones y decisiones sobre el escenario en el [guion de defensa](docs/defensa.md).

## Documentación

- [Checklist de Azure y reproducción en el portal](docs/checklist-azure.md)

- [Matriz de requisitos](docs/requisitos.md)
- [Catálogo, políticas de datos y linaje](docs/catalogo.md)
- [Recorrido técnico, demo y defensa](docs/defensa.md)
- [Revisión cruzada y límites verificados](docs/revision.md)
- [Evidencias con fecha, reproducción e identificadores](docs/evidencias/README.md)
- [Cambios del repositorio](CHANGELOG.md)
