<p>
  <img src="GEPI/brand/kit-gepi6/svg/gepi-horizontal.svg" alt="GEPI" width="200">
</p>

> **Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos**
>
> No es un producto en producción ni usa datos de clientes reales. Todos los CUIT, CBU, nombres y montos del repo son sintéticos.

# Prototipo #02 · Conciliador Automático de Transferencias

Recibe pagos (webhooks con estructura tipo Mercado Pago y comprobantes PDF o imagen), los cruza con facturas abiertas y decide con reglas fijas y explicables: qué se imputa solo, qué queda parcial y qué va a revisión humana. Cada decisión guarda la regla aplicada, el score y los datos usados. No hay IA en la decisión.

**Un comprobante es un aviso, nunca una prueba de cobro.** Un pago que solo tiene comprobante queda en `PENDING_ACCREDITATION` hasta que entra la acreditación verificada; recién ahí se imputa.

## Cómo está armado

| Servicio | Qué hace |
|---|---|
| `reconciliador-api` (FastAPI) | Decide. Verifica HMAC y anti-replay, deduplica, valida CUIT/CBU/CVU, extrae comprobantes con OCR local (Tesseract) y corre el motor. Es el único que escribe en las tablas contables. |
| `postgres` | Fuente de verdad. Idempotencia y concurrencia con `UNIQUE`, `ON CONFLICT`, advisory locks y `FOR UPDATE SKIP LOCKED`. `audit_log` es append-only y las conciliaciones no se borran: se revierten con un asiento compensatorio. |
| `n8n` + `n8n-runners` | Orquesta. Cron, avisos, formulario de aprobación humana y Error Workflow. Siempre llama a la API; nunca decide un match ni calcula montos. |

Puertos publicados solo en `127.0.0.1`: API en `8000` y n8n en `5678`. PostgreSQL no se publica.

### Motor rules-first (orden fijo)

1. Duplicados: mismo evento, mismo archivo (SHA-256) o misma operación (COELSA ID / `payment_id`).
2. Integridad: dígito verificador de CUIT y CBU, fecha plausible.
3. Exacto 1:1: referencia fuerte + monto exacto.
4. Tolerancia de redondeo: $0,99 en ARS y 0 en USD (configurable).
5. Retenciones o comisiones explicadas por un certificado o por la liquidación neta.
6. 1:N exacto, acotado a 15 facturas abiertas por cliente. Si hay más, pasa a revisión asistida.
7. Pagadores autorizados (`customer_payers`) o cola manual con sugerencia FIFO.

Score: monto 45, identificador fuerte 25, pagador 20, ventana de fechas 10. Con menos de 70 no se cierra solo.

Estados (lista cerrada): `RECEIVED`, `EXTRACTED`, `VALIDATED`, `PENDING_ACCREDITATION`, `AUTO_MATCHED`, `MANUAL_MATCHED`, `PARTIAL_MATCH`, `OBSERVED`, `MANUAL_REVIEW`, `FLAGGED_SUSPICIOUS`, `DUPLICATE`, `REVERSED`. Cada transición queda en `audit_log`.

## Cómo levantarlo

Requisitos: Docker con Compose v2.

```sh
cp .env.example .env
# Reemplazá cada "cambiar" por un secreto propio, por ejemplo:
python -c "import secrets; print(secrets.token_hex(32))"

docker compose up -d --build
docker compose ps          # los servicios tienen que quedar "healthy"
curl http://127.0.0.1:8000/health
```

Las migraciones (`db/migrations/*.sql`) se aplican solas cuando arranca la API.

## Tests

```sh
docker compose --profile test run --rm tests
```

Corre pytest en un contenedor aparte, contra el PostgreSQL y la API levantados. Exige el 100 % de cobertura en los validadores. La imagen de la API no lleva pytest.

- `api/tests/golden/engine_cases.json`: golden set del motor (22 casos legibles: exacto, redondeo, retención, comisión, 1:N, ambiguos, sin cliente, pagador autorizado, integridad, comprobante sin acreditar, duplicado).
- `test_engine.py`: golden set, aprobación humana y reversión, sobre la base real con `ROLLBACK`.
- `test_webhooks.py`: HMAC inválido, replay, reenvío, ráfaga de 20 envíos concurrentes, workers concurrentes, importación CSV todo-o-nada.
- `test_receipts.py`: PDF nativo, OCR de imagen, PDF e imagen alterados, OCR degradado y el gate de acreditación.
- `test_db.py`: migraciones versionadas, guardas append-only, restricciones de dominio y advisory lock de 64 bits.

Los tests HTTP dejan datos sintéticos en la base local, con un sufijo único por corrida.

## Endpoints

Todos, salvo el webhook y `/health`, piden `Authorization: Bearer <INTERNAL_API_TOKEN>`. Los montos viajan como texto (`"1234.50"`), nunca como float. Cada respuesta lleva la etiqueta de laboratorio en `label`.

| Método y ruta | Uso |
|---|---|
| `POST /webhooks/payments` | Evento de pago firmado (ver abajo). Responde enseguida y deja el pago en cola. |
| `POST /receipts/ingest?filename=` | Cuerpo = bytes del PDF, PNG o JPEG. El tipo se detecta por el contenido. |
| `POST /invoices/import` | Facturas en JSON (lista) o CSV UTF-8 (`Content-Type: text/csv`). Si una fila falla, no entra ninguna. |
| `POST /reconcile/run?limit=50` | Procesa la cola. Lo dispara n8n. |
| `GET /exceptions` | Excepciones abiertas, con el mensaje para el cliente y la conciliación a aprobar. |
| `GET /payments/{id}` | Pago, decisiones y su rastro en `audit_log`. |
| `POST /reconciliations/{id}/approve` | `{"actor": "...", "allocations"?: [{"invoice_id": 1, "applied": "100.00"}]}`. Sin `allocations` aplica la propuesta del motor. |
| `POST /reconciliations/{id}/reverse` | `{"actor": "...", "reason": "..."}`. Asiento compensatorio `REVERSED`. |
| `GET /health` | Estado de la API y la base. |

**Firma del webhook:** header `X-Signature: ts=<unix>,v1=<hex>`, donde `v1 = HMAC_SHA256(WEBHOOK_HMAC_SECRET, "<ts>." + cuerpo_crudo)`. Se rechaza si el `ts` está a más de 300 s del reloj del servidor.

## n8n

Los workflows están en `n8n/workflows/`:

- `conciliador.json`: cada 5 minutos (o con «Ejecutar ahora») llama a `/reconcile/run`, lee `/exceptions` y avisa por mail las excepciones nuevas. El formulario «Aprobar conciliación» (`/form/aprobar-conciliacion`, con usuario y contraseña) lleva la decisión humana a `/approve` o `/reverse`.
- `error-handler.json`: Error Workflow que avisa por mail cuando falla una ejecución. `conciliador.json` lo referencia en `settings.errorWorkflow`.

Importalos en este orden (el error handler primero, para que exista su ID):

```sh
docker compose cp n8n/workflows/. n8n:/tmp/workflows/
docker compose exec n8n n8n import:workflow --separate --input=/tmp/workflows/
```

Después, en la interfaz de n8n (`http://127.0.0.1:5678`): cargá una credencial SMTP en los nodos de mail, una credencial Basic Auth en el formulario, cambiá `operaciones@example.com` por la casilla del equipo y activá los dos workflows. La URL y el token de la API llegan por las variables `RECONCILIADOR_API_URL` y `RECONCILIADOR_API_TOKEN` del `docker-compose.yml`.

## Límites conocidos

- **OCR:** con una imagen de baja resolución, Tesseract puede leer mal el monto con confianza por encima del umbral (en el golden set, `1.234,56` leído como `1.234,00` con 0,86). Por eso un comprobante nunca imputa sin acreditación verificada. El caso queda documentado como `xfail` en `test_receipts.py`.
- **Extracción:** las etiquetas que busca están pensadas para los comprobantes sintéticos; cada banco real necesita las suyas.
- **Señales de alteración:** metadatos de editores conocidos y fechas de modificación. Son indicios para revisión humana, no una prueba.
- **Validadores:** verifican formato y dígito verificador, no titularidad ni que la cuenta esté activa.
- Pagadores autorizados y certificados de retención todavía no tienen endpoint de carga: en el laboratorio se cargan por SQL.
- Una conexión a la base por request (sin pool) y sin interfaz web propia.

## Exclusiones contractuales

1. GEPI no garantiza acreditación ni responde por mercadería o crédito liberados solo con un comprobante sin confirmación bancaria o de API.
2. Altas de Interbanking, firmas bancarias o cambios de terceros no son imputables a GEPI y se cotizan aparte.
3. Los criterios fiscales (retenciones y percepciones de ARCA o rentas) y el encuadre legal de los datos corresponden al estudio contable y legal del cliente.
4. El solver exacto 1:N se acota por parámetro (hasta 15 facturas abiertas); carteras mayores pasan a heurística asistida.

Este prototipo no integra bancos de forma directa ni usa APIs bancarias abiertas. El Sistema de Finanzas Abiertas (SFA) no tiene todavía una reglamentación técnica operativa.

## Contacto

[PENDIENTE: canal de contacto de GEPI]

---

Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos
