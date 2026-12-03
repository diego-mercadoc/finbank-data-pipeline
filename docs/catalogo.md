# Catálogo y linaje

Tipos de la implementación PostgreSQL. Las fechas de negocio se expresan en el calendario del escenario y las marcas de ejecución se registran en UTC. Los montos financieros y los identificadores persistentes se tratan como restringidos aun en los datos de demostración.

## Política Silver

- Se rechazan claves, fechas, montos o atributos obligatorios ausentes según las reglas de `pipelines/silver.sql`. Se conserva la revisión y el motivo de rechazo. Los nulos opcionales se conservan en el tipo original y se incluyen en el reporte. Gold representa canal de alta ausente como `SIN_DATO` y deja nula una tasa cuyo denominador es cero.
- El nombre completo, el documento, la cuenta y el dispositivo se convierten en SHA-256. La fecha de nacimiento se sustituye por edad al corte. Los hashes permiten correlación y se consideran seudónimos. Los identificadores sintéticos de cliente se conservan para unir hechos y dimensiones.
- `score_buro`, `calif_riesgo`, `latitud`, `longitud`, `canal_adquis`, `id_dispositivo` y `plazo_max_meses` admiten nulos. Un plazo nulo en un producto sin crédito representa que no aplica. Las estadísticas de fraude se conservan nulas cuando no hay historia suficiente para calcularlas.

## Silver

| Tabla | Campo | Tipo | Origen y descripción | Sensibilidad |
|---|---|---|---|---|
| clientes | id_cli | integer | TB_CLIENTES_CORE, clave de cliente | Seudónimo |
| clientes | nombre_completo_hash | text | Hash de nomb_cli y apell_cli concatenados | Seudónimo |
| clientes | documento_hash | text | Hash de tip_doc y num_doc | Seudónimo |
| clientes | edad | integer | Años entre fec_nac y fecha de corte | Cuasiidentificador |
| clientes | ciudad_res, depto_res | text | Ciudad y región de residencia | Cuasiidentificador |
| clientes | cod_segmento | text | Segmento de origen B/S/P/E | Comercial |
| clientes | score_buro | integer | Puntaje de buró, opcional | Financiera |
| clientes | estado_cli, canal_adquis | text | Estado y medio de alta, canal opcional | Comercial |
| productos | cod_prod | integer | TB_PRODUCTOS_CAT, clave de producto | Catálogo |
| productos | desc_prod, tip_prod | text | Etiqueta y familia de producto | Catálogo |
| productos | tasa_ea | numeric(8,4) | Tasa efectiva anual como proporción | Financiera |
| productos | plazo_max_meses | integer | Plazo máximo aplicable | Catálogo |
| productos | cuota_min, comision_admin | numeric(16,2) | Cuota mínima y cargo administrativo en COP | Financiera |
| productos | estado_prod | text | Estado del producto | Catálogo |
| sucursales | cod_suc | integer | TB_SUCURSALES_RED, clave de punto | Catálogo |
| sucursales | nom_suc, tip_punto | text | Nombre y tipo de punto de atención | Catálogo |
| sucursales | ciudad, depto | text | Ciudad y región del punto | Catálogo |
| sucursales | latitud, longitud | numeric(9,6) | Coordenadas sintéticas opcionales | Geográfica |
| sucursales | activo | boolean | Indicador de disponibilidad | Catálogo |
| movimientos | id_mov | bigint | TB_MOV_FINANCIEROS, clave de movimiento | Financiera |
| movimientos | id_cli, cod_prod | integer | Referencias válidas a cliente y producto | Seudónimo, catálogo |
| movimientos | cuenta_hash, dispositivo_hash | text | Hashes de num_cuenta e id_dispositivo | Seudónimos |
| movimientos | fec_mov, hra_mov | date, time | Fecha y hora del movimiento | Financiera |
| movimientos | vr_mov | numeric(16,2) | Importe positivo en COP | Financiera |
| movimientos | tip_mov, cod_canal, cod_ciudad, cod_estado_mov | text | Tipo, canal, lugar y estado | Financiera |
| movimientos | media_30d, sigma_30d | numeric | Media y desviación muestral en COP de los 30 días anteriores | Financiera |
| movimientos | n_30d, frecuencia_diaria, canal_n_30d | bigint | Observaciones previas, movimientos del día y usos previos del mismo canal | Financiera |
| movimientos | horario_habil, ind_sospechoso | boolean | Bandera laboral y alerta estadística | Financiera |
| obligaciones | id_oblig, id_cli, cod_prod | integer | TB_OBLIGACIONES, claves de obligación, cliente y producto | Financiera, seudónimo, catálogo |
| obligaciones | vr_aprobado, vr_desembolsado, sdo_capital, vr_cuota | numeric(16,2) | Aprobación, desembolso, capital pendiente y cuota en COP | Financiera |
| obligaciones | fec_desembolso, fec_venc | date | Fecha inicial y vencimiento | Financiera |
| obligaciones | dias_mora_act, num_cuotas_pend | integer | Atraso actual y cuotas pendientes | Financiera |
| obligaciones | calif_riesgo | text | Calificación opcional reportada | Financiera |
| comisiones | id_comision, id_cli, cod_prod | integer | TB_COMISIONES_LOG, claves de cargo, cliente y producto | Financiera, seudónimo, catálogo |
| comisiones | fec_cobro | date | Fecha de cobro o programación | Financiera |
| comisiones | vr_comision | numeric(16,2) | Importe del cargo en COP | Financiera |
| comisiones | tip_comision, estado_cobro | text | Concepto y estado efectivo | Financiera |

## Gold

| Tabla o vista | Campo | Tipo | Origen y descripción | Sensibilidad |
|---|---|---|---|---|
| dim_clientes | id_cli | integer | Silver clientes, llave de análisis | Seudónimo |
| dim_clientes | nombre_completo_hash | text | Silver clientes, nombre unificado con hash | Seudónimo |
| dim_clientes | edad | integer | Silver clientes, edad al corte | Cuasiidentificador |
| dim_clientes | segmento | text | Etiqueta de cod_segmento | Comercial |
| dim_clientes | ciudad, region | text | Residencia y región en Silver clientes | Cuasiidentificador |
| dim_clientes | estado, canal_adquisicion | text | Estado del cliente y canal, con categoría faltante | Comercial |
| dim_productos | cod_prod | integer | Silver productos, clave de catálogo | Catálogo |
| dim_productos | producto, familia | text | Descripción y agrupación crédito, ahorro o transaccional | Catálogo |
| dim_productos | tasa_mensual | numeric | Tasa equivalente mensual derivada de tasa_ea | Financiera |
| dim_productos | plazo_max_meses | integer | Límite de plazo aplicable | Catálogo |
| dim_productos | cuota_min_cop, comision_admin_cop | numeric(16,2) | Cuota y comisión en COP | Financiera |
| dim_productos | estado | text | Estado del producto | Catálogo |
| dim_geografia | ciudad, region | text | Pares distintos de Silver sucursales | Catálogo |
| dim_canal | canal, tipo | text | APP y WEB digitales, tipos de punto de Silver sucursales | Catálogo |
| fact_transacciones | fecha, id_mov | date, bigint | Silver movimientos, fecha y clave. Particionado por mes | Financiera |
| fact_transacciones | id_cli, cod_prod | integer | Cliente y producto validados | Seudónimo, catálogo |
| fact_transacciones | cuenta_hash | text | Hash de cuenta de Silver movimientos | Seudónimo |
| fact_transacciones | ciudad, canal, tipo, estado | text | Ciudad, canal, tipo y estado de la transacción | Financiera |
| fact_transacciones | monto_cop, monto_usd | numeric(16,2) | Importe y conversión sintética | Financiera |
| fact_transacciones | horario_habil, ind_sospechoso | boolean | Indicadores calculados en Silver movimientos | Financiera |
| fact_transacciones | media_30d, sigma_30d | numeric | Media y dispersión histórica | Financiera |
| fact_transacciones | n_30d, frecuencia_diaria, canal_n_30d | bigint | Conteos históricos y del día | Financiera |
| fact_cartera | fecha, id_oblig | date, integer | Corte y obligación vigente | Financiera |
| fact_cartera | id_cli, cod_prod | integer | Cliente y producto de Silver obligaciones | Seudónimo, catálogo |
| fact_cartera | segmento, ciudad | text | Atributos de Gold dim_clientes | Comercial |
| fact_cartera | dias_mora | integer | Días de mora vigentes | Financiera |
| fact_cartera | bucket_mora, clasificacion | text | Tramo de atraso y clase A/B/C/D/E | Financiera |
| fact_cartera | saldo_cop, provision_cop | numeric(16,2) | Capital pendiente y provisión sintética | Financiera |
| fact_cartera | activa | boolean | Capital y cuotas pendientes positivos | Financiera |
| fact_rentabilidad_cliente | periodo, id_cli | date, integer | Mes calendario y cliente Gold | Financiera, seudónimo |
| fact_rentabilidad_cliente | intereses_cop, comisiones_cop | numeric | Interés aprobado y comisión cobrada en el mes | Financiera |
| fact_rentabilidad_cliente | incentivos_cop, ingreso_total_cop | numeric | Incentivos aprobados e ingreso bruto del mes | Financiera |
| fact_rentabilidad_cliente | ingreso_neto_cop, cltv_12m_cop | numeric | Ingreso tras incentivos y bruto de 12 meses | Financiera |
| kpis_diarios_cartera | fecha, cod_prod, segmento, ciudad | date, integer, text, text | Agrupación de Gold fact_cartera | Agregada |
| kpis_diarios_cartera | obligaciones_activas, clientes_mora | bigint | Conteos de obligaciones y clientes con mora | Agregada |
| kpis_diarios_cartera | cartera_cop, cartera_mora_cop, tasa_mora_pct | numeric | Saldos total, vencido y cociente porcentual | Agregada |
| agregado_regulatorio_diario | fecha, cod_prod, ciudad, canal | date, integer, text, text | Agrupación de Gold fact_transacciones | Agregada |
| agregado_regulatorio_diario | transacciones, cuentas_activas_observadas | bigint | Movimientos y cuentas únicas aprobadas | Agregada |
| agregado_regulatorio_diario | volumen_aprobado_cop | numeric | Monto aprobado agregado | Agregada |
| cuentas_activas_por_producto | fecha, cod_prod, cuentas_activas_observadas | date, integer, bigint | Hashes de cuentas únicas con actividad aprobada sin doble conteo entre canales | Agregada |
| perfil_comercial | id_cli, segmento, ciudad | integer, text, text | Gold dim_clientes, identificación y atributos | Seudónimo, comercial |
| perfil_comercial | productos_usados, pagos | bigint | Productos con aprobaciones y cantidad de pagos | Financiera |
| perfil_comercial | ultimo_pago, peor_riesgo | date, text | Último pago aprobado y mayor clase A–E del último corte | Financiera |

## Linaje calculado

| Campo Gold | Ruta y cálculo | Propósito |
|---|---|---|
| fact_cartera.bucket_mora | TB_OBLIGACIONES.dias_mora_act → última revisión Bronze → días válidos en Silver → tramos 0, 1–30, 31–60, 61–90 y más de 90 | Identificar deterioro por corte |
| fact_cartera.provision_cop | TB_OBLIGACIONES.sdo_capital y dias_mora_act → tipos y validaciones Silver → saldo por tasa sintética del tramo | Cuantificar provisión simulada |
| kpis_diarios_cartera.tasa_mora_pct | TB_OBLIGACIONES y TB_CLIENTES_CORE → saldo vigente y atributos → 100 × suma de saldo activo con mora / suma de saldo activo | Comparar riesgo de cartera por producto, segmento y ciudad |
| fact_transacciones.ind_sospechoso | TB_MOV_FINANCIEROS.vr_mov, fec_mov, id_cli → ventana de 30 días previos → media y desviación muestral → monto > media + 3σ y n≥3 | Señalar eventos atípicos |
| fact_rentabilidad_cliente.cltv_12m_cop | TB_MOV_FINANCIEROS y TB_COMISIONES_LOG → interés aprobado y comisión cobrada → calendario mensual completo con ceros → suma por cliente de 12 meses calendario | Comparar rentabilidad |
| dim_productos.tasa_mensual | TB_PRODUCTOS_CAT.tasa_ea → validación Silver → (1 + efectiva anual)^(1/12) − 1 | Comparar tasas sobre una base mensual |

Mora se calcula sobre obligaciones activas con saldo y cuotas pendientes. Para el horario hábil se usan días laborables de 08:00 a antes de 18:00. La alerta de fraude usa solo el monto para el umbral requerido e incluye la frecuencia, el canal y las señales de horario como contexto. Los documentos, nombres, fechas de nacimiento, cuentas e identificadores de dispositivo en bruto solo se conservan aguas arriba de Silver.
