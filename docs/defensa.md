# Guion de defensa

Abre **Data Factory Studio → Monitor → Pipeline runs** y muestra la carga completa de Bronze. Las seis actividades de copia permiten comprobar los conteos sin esperar a que corra otra vez. Si haces el recorrido local, abre `docs/evidencias/volumen-completo/02-medallion.json` y busca `gold_kpi_oblig_1`. Para la demo en vivo usa el perfil de desarrollo. El de volumen completo sirve para mostrar la evidencia del volumen exigido.

## Recorrido por Azure

1. Abre [el grupo de recursos](evidencias/azure/52-azure-grupo-recursos.jpg) y [los contenedores](evidencias/azure/53-adls-contenedores-final.jpg). Señala Azure SQL, Data Factory y las tres capas.
2. En [Author](evidencias/azure/48-adf-author-medallon.jpg), sigue Preparar → EvaluarVolumen → SiHayCambios. En [Monitor](evidencias/azure/49-adf-monitor-historial.jpg), muestra el [disparo diario y sus actividades](evidencias/azure/54-agenda-diaria-adf.json). Las ejecuciones de la agenda del 28 y 29 de noviembre procesaron cero filas.
3. Abre [Copy de movimientos](evidencias/azure/51-adf-copy-movimientos.jpg). Son 500.000 filas en un archivo, dentro del [lote inicial](evidencias/azure/15-bronze-full.json) de 620.250 filas y seis archivos. Señala los [tres rechazos](evidencias/azure/19-medallon-full.json) en Silver.
4. Usa [el detalle del incremental](evidencias/azure/50-adf-monitor-incremental.jpg) y [su registro](evidencias/azure/41-dag-nativo-incremental.json) para seguir dos cambios hasta Publicar y Confirmar. Esa ejecución es anterior a EvaluarVolumen. Cierra con la obligación 1 en Query editor y el [KPI del perfil completo](evidencias/azure/31-medallon-incremental.json).

## 1. Origen SQL

```text
Semilla + parámetros → CSV/JSONL → claves y referencias SQL → revisiones
```

**Problema.** Poder repetir un escenario bancario sin usar datos de clientes. Los montos son asimétricos, el tráfico se concentra en determinadas horas y alrededor del 5% de los scores puede quedar nulo. El caso patrón fuerza un monto extremo, una fecha futura, un importe negativo y un canal desconocido.

**Decisión y comprobación.** Semilla fija, catálogos con referencias y dos formatos. `SELECT COUNT(*)` y hashes del manifiesto prueban volumen y reproducibilidad. Una tabla registra las imágenes de alta y cambio y deja intacto el esquema de negocio.

**En producción.** Validaría distribuciones con estadísticos agregados. Usaría CDC del motor y gestionaría también borrados y cambios de clave.

**Pregunta.** ¿Por qué un campo opcional puede quedar nulo y la clave de cliente no?

## 2. Infraestructura

```text
Azure SQL → Data Factory → ADLS Gen2 Bronze → SQL Silver y Gold → ADLS Gen2
```

**Problema.** Los usuarios de consumo y los procesos de escritura necesitan permisos diferentes.

**Decisión y comprobación.** Azure SQL conserva las seis tablas de origen. Data Factory usa su identidad administrada, un endpoint privado SQL y escritura acotada al contenedor Bronze. Abre Monitor y muestra las 620.250 filas en seis Parquet. El índice distingue las pruebas de Azure de la demo ejecutada en PostgreSQL.

**En producción.** Haría el aprovisionamiento con una identidad de despliegue, presupuestos y entornos aislados. Verificaría que el soporte de auditoría y los permisos de alta disponibilidad siguen el contrato de operación.

**Pregunta.** ¿Qué se arriesga si el Analista recibe lectura para toda la cuenta ADLS?

## 3. Medallón, calidad y KPI

```text
Obligación 1 en SQL → dos imágenes en Bronze → último saldo en Silver
    → bucket y provisión en Gold → grupo del KPI por fecha/producto/segmento/ciudad
```

**Problema.** Aceptar cambios sin perder la versión anterior y dar un resultado consistente a quien calcula cartera.

**Decisión y comprobación.** En Bronze se preserva cada versión, el cursor y el manifiesto de archivos. Silver valida la última versión de cada clave, rechaza las que no pasan y deriva señales sin identificadores directos. El caso `id_oblig=1` inicia con 44 días de mora y 3.200.000 COP. Gold lo clasifica en Rango 2, C, y provisiona 640.000 COP a la tasa de demo del 20%. La actualización lleva 75 días y 3.100.000 COP a Rango 3, D, con provisión de 1.550.000 COP. En el escenario completo, el KPI de Básico, producto 1 y CTG baja del 20,79% al 20,73%. Sigue los importes y el denominador en `02-medallion.json`.

El movimiento 9 muestra la otra línea. En Silver se compara contra los 30 días previos del mismo cliente, excluye ese día del histórico y exige al menos tres observaciones. Gold conserva el flag y convierte 9.500.000 COP a 2.375 USD al tipo sintético. El alta del movimiento 900001 añade 63.000 COP de interés al CLTV de 12 meses de ese cliente en el último mes.

**En producción.** Particionaría por fecha de negocio y recalcularía ventanas afectadas por tardanzas. Usaría tasas de cambio versionadas y HMAC con clave gestionada para proteger identificadores de baja entropía. En local la transacción de Gold permanece abierta hasta que termina calidad. Una segunda conexión registra los resultados para que sobrevivan a una reversión. En la nube haría una prueba explícita de publicación con una versión candidata y una referencia estable para consumo.

**Pregunta.** ¿Por qué puede incrementarse el CLTV sin que aparezca un nuevo cliente?

## 4. Orquestación y alertas

```text
02:00 local → Bronze → alerta de volumen si aplica → Silver → Gold → pruebas → éxito
                    └→ fallo terminal de una tarea tras tres intentos
```

**Problema.** Garantizar el orden y hacer visibles los errores. Un rechazo de datos queda registrado y permite continuar. Un fallo de tarea agota sus intentos y corta dependencias.

**Decisión y comprobación.** El escenario de desarrollo induce un fallo en Silver y comprueba los tres intentos en el historial. Se crea una base de siete lotes de diez filas y se eleva el volumen a 30. El servidor SMTP de demo recibe ese mensaje antes del inicio de Silver. El reporte de éxito da tiempo, volumen por capa y rechazos. En Azure, el DAG nativo y su agenda de desarrollo se verificaron por separado. En Azure Monitor se registraron los disparos. La recepción en Outlook sigue sin confirmación. El [resultado de auditoría](evidencias/azure/55-eventos-auditoria-sql.json) muestra autenticaciones y llamadas RPC en Azure SQL.

**En producción.** Usaría un canal administrado y persistiría las entregas con identificadores de mensaje y reintentos. Separaría métricas de cargas iniciales y periódicas si el contrato de monitoreo permite baselines distintos.

**Pregunta.** ¿Qué usa como promedio la alerta al pasar de siete lotes de diez a uno de treinta?

## 5. Gobierno y seguridad

```text
Administrador → recursos
Ingeniero     → Bronze, Silver y Gold
Analista      → lectura Gold · Bronze y Silver denegados
```

**Problema.** Evitar que los analistas lean identificadores de origen y registrar accesos comprobables.

**Decisión y comprobación.** El Analista de demo se prueba con el rol real de PostgreSQL. La misma cuenta técnica establece el rol por transacción y comprueba el SQLSTATE al leer Bronze o Silver. El registro de la prueba conserva identidad, objeto, hora y resultado. Este registro local surge del programa de pruebas. La auditoría de nube, sus identidades de servicio y la entrega fuera del equipo se comprueban por separado.

**En producción.** Usaría identidades dedicadas para cada actividad y vincularía registros nativos de acceso con IDs de ejecución. El control de permisos se probaría con un segundo inicio de sesión y con rutas alternativas al mismo dato.

**Pregunta.** ¿Qué diferencia hay entre una columna pseudonimizada y un permiso de lectura?

## Guion de seis minutos

1. **0:00–0:45.** Presenta el objetivo de cartera, fraude y rentabilidad y la elección de Banca.
2. **0:45–1:30.** Enseña ER, seis conteos de carga y total de 620.250.
3. **1:30–3:15.** Sigue la obligación 1, el lote de dos revisiones y el recorrido hasta el KPI. Enseña el SHA-256 igual en el lote vacío.
4. **3:15–4:15.** Muestra los tres rechazos de semilla, las nueve verificaciones y el movimiento 9.
5. **4:15–5:20.** Enseña el historial, la alerta del lote de 30 y la evidencia del Analista.
6. **5:20–6:00.** Explica qué se validó en Azure, qué se probó en el laboratorio local y qué fortalecerías en producción.

## Preguntas difíciles

| Pregunta | Respuesta respaldada por el proyecto |
|---|---|
| ¿Qué evita que se pierda un cambio que confirma tarde? | El origen asigna revisiones dentro de un candado compartido con la toma de la cota superior. Bronze captura la cota de cambios confirmados y verifica la última revisión publicada. |
| ¿Qué pasa si se corta el proceso después de escribir Parquet? | Los lectores de archivos parten del manifiesto SQL. La revisión y el manifiesto se confirman juntos. Si el proceso cae antes de la confirmación, pueden quedar archivos huérfanos sin manifiesto. En producción se recogerían con un proceso separado y un margen de antigüedad. |
| ¿Por qué no hace otro MERGE Silver? | Recomponer las ventanas de fraude y el CLTV resultó sencillo con los volúmenes de prueba. El cursor evita releer el origen. Para mayor escala se restringirían recomputaciones por fecha y cliente. |
| ¿Cómo sabes que una reejecución conservó el resultado? | Bronze ingirió cero revisiones y las exportaciones ordenadas de los tres hechos Gold produjeron el mismo SHA-256 al repetir. |
| ¿Qué ve el Analista si falla calidad? | La última versión aprobada. Provocamos un fallo SQL real. Vimos los tres hechos con el mismo SHA-256 y el segmento anterior en Gold, mientras Silver ya tenía el candidato. |
| ¿Es una provisión normativa o un tipo de cambio real? | La tasa de provisión y el cambio de divisa se declaran como supuestos sintéticos, configurables y reproducibles. |
| ¿Por qué CLTV no descuenta el incentivo? | La regla específica de CLTV suma intereses más comisiones cobradas. `ingreso_neto_cop` descuenta incentivos y muestra esa perspectiva por separado. |
| ¿Cómo defines una cuenta activa con estas fuentes? | Es una cuenta observada en un movimiento aprobado en la fecha. Si el negocio requiere todo el saldo de cuentas abiertas, se incorpora un maestro histórico de cuentas. |
| ¿Qué pasa al borrar una fila o restaurar la base? | El ejercicio captura altas y cambios. El cursor compara su frontera con el origen y se detiene si retrocede o cambia. Un diseño de producción agregaría tombstones, identidad de fuente y reconciliación. |
| ¿Cuáles son los límites del caso? | La simulación geográfica usa cinco ciudades colombianas y COP, la mora solo existe como snapshot y el SMTP es local. El portal no ofreció capacidad de prueba de Fabric. Los resultados del despliegue alternativo y sus límites están en la [checklist de Azure](checklist-azure.md). |

## Demo de Azure en cuatro minutos

1. En **Azure SQL → Query editor**, muestra el conteo de las seis tablas y sigue la obligación 1. Es un escenario bancario reproducible a partir de una semilla.
2. En **Data Factory Studio → Monitor**, abre la carga Bronze completa, luego el incremental de dos filas y la corrida vacía. Señala qué avance pertenece a un Run ID y qué ruta corresponde al UUID de lote.
3. En **Query editor**, abre los tres rechazos y el KPI de cartera. La obligación 1 pasa de 44 a 75 días de mora. El KPI del grupo baja de 20,79% a 20,73% porque el saldo cae 100.000 COP y reduce el numerador y el denominador.
4. Abre **Storage account → Containers → Gold** y el resultado de la prueba de acceso ADLS. El paso de Gold funciona y los dos intentos de leer zonas anteriores fallan por permisos. Muestra las notificaciones del laboratorio local y el estado de la agenda de Azure según la checklist.

**Pregunta de defensa.** ¿Por qué la tasa de mora del grupo puede bajar cuando aumenta el número de días de mora de una obligación? La obligación ya era morosa y el cálculo pondera saldos, no días. Bajar su saldo afecta tanto el numerador como el denominador.
