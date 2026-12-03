# Cambios

| Fecha en Ciudad de México | Autor | Cambio verificado |
|---|---|---|
| 2026-11-26 | FinBank | Modeló seis tablas bancarias, perfiles de generación determinista, restricciones SQL y archivos CSV/JSONL. Cargó 8.132 filas de desarrollo y 620.250 filas de volumen completo. |
| 2026-11-26 | FinBank | Implementó cursor de altas y cambios, archivo Parquet tipado, medallón local, reglas de cartera, fraude y CLTV. Añadió reintentos, alertas SMTP locales y pruebas de acceso. |
| 2026-11-26 | FinBank | Validó los perfiles completos desde un clon limpio, comprobó las tres entregas SMTP y agregó evidencias, catálogo y guion. Preparó el bootstrap de Fabric y abrió el registro gratuito de Azure. |
| 2026-11-26 | FinBank | Confirmó el acceso al portal de Azure y Entra ID Free. Preparó el DDL y cargador inicial para Fabric SQL Database y verificó los contratos y manifiestos offline. |
| 2026-11-26 | FinBank | Reunió la publicación de dimensiones y hechos Gold con la aprobación de calidad, y registró las alertas antes de entregarlas. Añadió ejecuciones de rechazo, reenvío, replay y concurrencia. |
| 2026-11-27 | FinBank | Ejecutó la carga SQL, Bronze y staging de 620.250 filas en Azure. Validó Silver y Gold con nueve pruebas, permisos SQL y ADLS, incremental de dos filas, replay de origen de cero y eventos de Data Factory. Documentó los pasos para revisar las ejecuciones en el portal. |
