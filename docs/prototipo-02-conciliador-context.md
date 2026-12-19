# GEPI Software — Context Pack: Prototipo #02 (Conciliador Automático de Transferencias)

**Estado:** Documento base unificado (Laboratorio GEPI + transición a Cliente Real).  
**Stack de referencia:** `n8n` (self-hosted, 2.x con task runners externos) + `Python / FastAPI` + `PostgreSQL` + `Docker Compose`.  
**Principios GEPI:** 100 % propiedad del código e infraestructura a nombre del cliente, entregas por hitos verificables, enfoque *rules-first* y tono B2B rioplatense sobrio.

---

## 1. Encuadre comercial y alcance (Laboratorio vs. Cliente Real)

- **Regla de oro de evidencia:** Un comprobante (PDF/imagen/captura) es *aviso e imputación*, nunca prueba definitiva de acreditación. La fuente de verdad de cobro es el evento verificado por API/webhook (ej. Mercado Pago), extracto bancario o reporte de liquidación.
- **Realidad Argentina:** No prometer APIs bancarias abiertas universales ni homologaciones inmediatas; el Sistema de Finanzas Abiertas (SFA, Decreto 353/2025) no tenía reglamentación técnica ni cronograma operativo cerrado al 14/11/2026. En la práctica local conviven Mercado Pago, extractos/CSV y canales corporativos como Interbanking.
- **Etiqueta de laboratorio:** Toda demo del Prototipo #02 lleva etiqueta visible de *"Prototipo Funcional / Benchmark Interno"* y datos sintéticos.

| Dimensión | MVP Laboratorio (Prototipo #02) | Cliente Real (Hitos 2–3) |
| :--- | :--- | :--- |
| **Ingesta priorizada** | Webhooks simulados (estructura MP + HMAC) y lote de PDFs/imágenes de prueba | Webhooks productivos + extractos/CSV bancarios + reportes MP (*settlement* / *released money*) |
| **ERP / Facturas** | Mock/CSV de facturas pendientes | Adaptadores por banco/ERP (ej. CSV UTF-8 BOM para Tango, exportación formateada) |
| **Anti-fraude** | Hash SHA-256, validadores mod 10/11, reglas de inconsistencia y cola manual | Gate estricto de acreditación antes de liberar mercadería/crédito + heurísticas PDF/imagen |
| **Privacidad / Legal** | 100 % sintético/anonimizado | Retención fiscal prudente (hasta 10 años según Ley 11.683) + Ley 25.326 / AAIP y transferencias internacionales |

### Exclusiones contractuales obligatorias (propuestas / clientes)
1. GEPI no garantiza acreditación ni responde por mercadería/crédito liberados solo con un comprobante sin confirmación bancaria/API.
2. Altas de Interbanking, firmas bancarias o cambios de terceros no son imputables a GEPI y se cotizan aparte.
3. Criterios fiscales (retenciones/percepciones ARCA/rentas) y encuadre legal de datos corresponden al estudio contable/legal del cliente.
4. El solver exacto 1:N se acota por parámetro (ej. hasta 15 facturas abiertas); carteras mayores pasan a heurística asistida.

---

## 2. Arquitectura y frontera de responsabilidades

```text
[Webhook MP / Simulado]   ──┐
[PDF / Imagen / WhatsApp] ──┼─► FastAPI (HMAC raw body, SHA-256, validadores, cascada OCR, rules-first)
[CSV / Extracto Bancario] ──┘           │
                                        ▼
                               PostgreSQL (ACID, NUMERIC(18,2), idempotencia, audit_log)
                                        ▲
                                        │
                        n8n Self-Hosted (cron, alertas, aprobaciones, Error Workflow)
```

- **FastAPI (núcleo):** validación HMAC sobre *raw body* + anti-replay, *thin webhook*, deduplicación atómica, validadores argentinos (CUIT mod 11, CBU/CVU mod 10), cascada de extracción, motor *rules-first*, persistencia en PostgreSQL.
- **n8n (orquestación):** programación/cron, ingestión secundaria de casillas/archivos, notificaciones (Telegram/Slack/Email), flujos de aprobación humana y *Error Workflows*.
- **Operación local/VPS:** Docker Compose con versiones fijadas, `n8n` + `n8nio/runners` (modo externo) + `postgres` + `reconciliador-api`; en VPS sumar proxy inverso (Caddy) sin exponer puertos internos ni `/metrics`. `Redis` (*queue mode*) solo cuando la concurrencia/CPU lo justifique.

---

## 3. Pipeline de ingesta y extracción (Local-First)

1. **Deduplicación cruda:** calcular `sha256` del archivo o clave `(source, external_event_id)` antes de procesar.
2. **Cascada documental (priorizando privacidad y costo):**
   - *PDF nativo:* extracción de texto/coordenadas local (ej. PyMuPDF/pdfplumber).
   - *Imagen / escaneo:* preprocesado básico y OCR local (Tesseract -> fallback PaddleOCR si hay ruido/rotación).
   - *Fallback asistido (VLM/API externa):* solo si hay baja confianza persistente y cobertura contractual/anonimización de PII.
3. **Validadores deterministas (no garantizan titularidad ni estado activo):**
   - **CUIT/CUIL (11 dígitos, mod 11):** prefijos válidos y dígito verificador (dejar documentado como regla configurable ante casos históricos/excepcionales de reasignación).
   - **CBU/CVU (22 dígitos, doble mod 10):** bloques 1 y 2; `CVU` inicia con `000`. Alias: solo formato (sin consulta pública abierta).

---

## 4. Motor *rules-first*, estados y scoring

### Orden de evaluación
1. **Idempotencia / duplicados:** corte inmediato si ya existe evento, hash o clave de operación.
2. **Integridad estructural:** moneda (`ARS`/`USD`), monto `> 0`, fechas plausibles, checksums.
3. **Match exacto 1:1:** identificador fuerte (COELSA ID / `payment_id` / referencia) + monto exacto.
4. **Match con tolerancia menor:** redondeo acotado (ej. hasta `$0,99 ARS` como referencia configurable).
5. **Retenciones / comisiones:** diferencias explicadas por certificado o liquidación neta (*settlement*).
6. **Match compuesto (1:N / N:1):** acotado por cliente y límite de facturas abiertas; excedentes a saldo a favor.
7. **Fallback léxico / terceros:** historial de pagadores autorizados (`customer_payers`) o cola manual.

### Estados canónicos (unificados)
- **Ingesta/proceso:** `RECEIVED`, `EXTRACTED`, `VALIDATED`, `PENDING_ACCREDITATION`
- **Resolución:** `AUTO_MATCHED`, `MANUAL_MATCHED`, `PARTIAL_MATCH`, `OBSERVED`, `MANUAL_REVIEW`, `FLAGGED_SUSPICIOUS`, `DUPLICATE`, `REVERSED`

### Scoring inicial (configurable)
- Sugerencia base: monto/tolerancia (45), identificador fuerte (25), CUIT/CBU/CVU emisor (20), ventana temporal (10).
- **Gate de fuente:** sin acreditación verificada, no puede cerrarse como `AUTO_MATCHED` definitivo si la política lo prohíbe.

---

## 5. Modelo de datos mínimo (PostgreSQL)

- Usar `NUMERIC(18,2)` para montos (nunca `FLOAT`).
- Tablas base: `webhook_events`, `receipts` (con `sha256_hash` único), `payments` (con `origin_type`), `invoices`, `reconciliations` (sin `DELETE`; reversión compensatoria), `reconciliation_items` (N:M), `exceptions`, `audit_log` (*append-only*).
- Extensiones de cliente real: `customer_payers`, `withholding_certificates`.
- Concurrencia: `UNIQUE` constraints + `pg_advisory_xact_lock` (clave 64 bits derivada de SHA-256, evitando `hashtext` de 32 bits) + cola con `FOR UPDATE SKIP LOCKED` y *backoff* + DLQ.

---

## 6. Criterios de aceptación (MVP Lab) y *Golden Set*

- **Idempotencia:** reenvíos y ráfagas concurrentes producen 0 duplicados contables.
- **Validaciones:** 100 % de cobertura en tests unitarios de CBU/CVU y CUIT.
- **Respuesta webhook:** `< 2 s` en simulador (muy por debajo del límite de 22 s de MP).
- **Auditoría:** cada transición queda registrada en `audit_log`.
- **Golden set sintético:** match exacto, parcial/redondeo, sin referencia/ambigua, duplicados/HMAC inválido, PDF/imagen alterado, OCR degradado.

---

## 7. Prompt listo para pegar en Claude (construcción del Prototipo #02)

```text
Construí el MVP del Prototipo #02 (Conciliador Automático de Transferencias) para GEPI Software siguiendo este contexto:

1. Stack: Docker Compose con PostgreSQL, FastAPI (Python 3.12+, Pydantic v2, Decimal/NUMERIC) y n8n self-hosted (con workflow JSON exportable o webhook contract claro).
2. Entradas del MVP:
   - POST /webhooks/payments (simulador Mercado Pago con firma HMAC sobre raw body, anti-replay e idempotencia).
   - POST /receipts/ingest (PDF/imagen con hash SHA-256, extracción local base y validadores CUIT/CBU/CVU).
   - POST /invoices/import (CSV/JSON de facturas pendientes).
3. Motor rules-first:
   - Cascada de reglas deterministas (duplicados, integridad, 1:1, tolerancia, retenciones/comisiones, 1:N acotado, revisión manual).
   - Estados canónicos: RECEIVED, EXTRACTED, VALIDATED, PENDING_ACCREDITATION, AUTO_MATCHED, MANUAL_MATCHED, PARTIAL_MATCH, OBSERVED, MANUAL_REVIEW, FLAGGED_SUSPICIOUS, DUPLICATE, REVERSED.
   - Tabla puente N:M en reconciliaciones y audit_log append-only.
4. Entregables: estructura de repo limpia, migraciones/DDL, endpoints + tests (pytest con golden set sintético), mocks de prueba y README con etiqueta "Prototipo Funcional / Benchmark Interno".
5. Restricciones: no prometer integración bancaria directa; separar claramente origin_type (api_verified vs receipt_only).
```