# Módulos: qué mejorar y qué sumar

> **Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos**

Límites conocidos del prototipo y módulos para ampliarlo. El esfuerzo es relativo (**S** días, **M** una a dos semanas, **L** más), sin precios: los importes son `[PENDIENTE: importes de los servicios de GEPI]`. Lo que hace falta para un cliente real, aunque no sea un módulo, está en [`entrega-cliente.md`](entrega-cliente.md).

## A mejorar

Atajos marcados en el código con `shortcut:` y límites medidos.

| Módulo | Hoy | Propuesta | Esfuerzo |
|---|---|---|---|
| **OCR de montos** (`extraction.py`) | Tesseract local. Ver la medición de abajo. | Fallback PaddleOCR para imágenes con ruido o rotación; recorte de la zona del monto antes del OCR. | M |
| **Etiquetas de extracción** (`extraction.parse_fields`) | Pensadas para los comprobantes sintéticos. | Una plantilla de etiquetas por banco o billetera, cargada como configuración y probada con comprobantes anonimizados de cada uno. | M por banco |
| **Señales de alteración** (`extraction.py`) | Lista corta de editores en metadatos y fechas de modificación. | Sumar los editores que aparezcan en casos reales; análisis de capas y fuentes del PDF; error level analysis en imágenes. Siempre como indicio para una persona, no como prueba. | M |
| **Conexión a la base** (`db.py`) | Una conexión por request. | `psycopg_pool` cuando la carga lo justifique (medirlo antes). | S |
| **Acceso a la pantalla de demo** (`demo.js`) | Token interno de servicio guardado en la pestaña. | Login con usuarios y roles (ver «Usuarios y roles»). | — |
| **Listas de la pantalla** | Muestran los 50 más nuevos; filtros por resultado. | Paginación, búsqueda por referencia, CUIT o monto, y exportación. | S |
| **Aprobación con imputación propia** | La API acepta `allocations`; la pantalla solo aprueba la propuesta del motor. | Editor de imputación en el expediente (elegir facturas y montos, con el saldo a la vista). | M |
| **Motor 1:N** | Solver exacto acotado a 15 facturas; arriba de eso, sugerencia FIFO y decisión humana. | Heurística asistida mejor rankeada (por antigüedad, montos frecuentes del cliente), siempre con aprobación humana. | M |
| **Avisos de n8n** | Mail por excepción nueva. | Resumen diario, canal de chat del equipo, recordatorio de excepciones viejas. | S |

### OCR: qué se midió y qué se hizo

Medición de laboratorio: 20 montos al azar × 4 variantes de imagen (limpia, baja resolución + desenfoque, desenfoque, ruido) = 80 imágenes. Lo que importa es el **monto mal leído con confianza ≥ 0,80**, porque ese no frena solo.

| Variante | Montos mal leídos con confianza alta |
|---|---|
| Tesseract tal cual | 10 de 80 |
| Ampliar la imagen ×2 antes del OCR | 15 de 80 (empeora: se descartó) |
| **Parser estricto de montos (adoptado)** | **1 de 80** |

El error típico es que el OCR lee el punto de miles como coma: `670.488,14` sale como `670,488,14`, y un parser permisivo lo tomaba como `670,48`. El parser estricto no acepta un número ambiguo: el comprobante queda sin monto y va a `MANUAL_REVIEW`. El caso que sigue pasando es un monto al que el OCR le comió los centavos (`670.488,14` leído como `670488`).

Además, si el comprobante y la acreditación verificada de la misma operación difieren, el motor imputa lo acreditado y abre una excepción `OBSERVED` `receipt_amount_mismatch`. Por las dos vías, un error de OCR no mueve dinero: **un comprobante nunca imputa sin acreditación verificada**.

## Para ampliar

| Módulo | Qué suma | Esfuerzo |
|---|---|---|
| **Extractos y CSV bancarios** | Importador por banco (formato de cada extracto) como fuente de acreditación verificada, con la misma deduplicación por operación. Es la vía más directa para clientes que cobran por transferencia bancaria. | M por banco |
| **Reportes de Mercado Pago** | Ingesta de *settlement* y *released money* para conciliar comisiones, retenciones y fechas de liberación contra los webhooks. | M |
| **Webhook productivo de Mercado Pago** | Verificación con la firma real del proveedor (hoy es una firma propia del simulador) y consulta del pago por API antes de aceptarlo. | M |
| **Adaptador ERP** | Importar facturas abiertas y exportar imputaciones; por ejemplo, CSV UTF-8 con BOM para Tango. Uno por ERP. | M por ERP |
| **Ingesta por casillas o carpetas** | n8n lee una casilla de mail o una carpeta compartida y manda cada adjunto a `/receipts/ingest`. n8n solo transporta; la API decide. | S |
| **VLM de respaldo** | Solo para comprobantes con baja confianza persistente, con cobertura contractual y PII anonimizada antes de salir. Nunca decide el match. | M |
| **Usuarios y roles** | Login (por ejemplo OIDC), roles operador / supervisor / auditor, la firma de cada decisión atada al usuario real. | M |
| **Multi-cliente** | Varias empresas en una instalación, con aislamiento de datos por empresa. | L |
| **Reportes** | Exportar conciliaciones, excepciones y auditoría por período (CSV/PDF con la etiqueta que corresponda). | S |
| **Métricas internas** | Tiempos de conciliación, tasa de auto-match, antigüedad de excepciones; servidas solo hacia adentro, nunca un `/metrics` público. | S |
| **Cola con Redis (queue mode de n8n)** | Solo si la concurrencia o la CPU lo justifican con números. Hoy la cola de PostgreSQL alcanza. | M |

---

Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos
