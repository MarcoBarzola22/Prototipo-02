# Arquitectura

> **Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos**

Cómo está armado el conciliador y por qué. El contrato de dominio está en [`prototipo-02-conciliador-context.md`](prototipo-02-conciliador-context.md); si algo de acá choca con ese documento, gana el context pack.

## Componentes

```mermaid
flowchart LR
    subgraph Entradas
        WH["Webhook tipo Mercado Pago<br/>(firmado HMAC)"]
        RC["Comprobante PDF / imagen"]
        CSV["Facturas JSON / CSV<br/>Pagadores · Certificados"]
    end
    subgraph Docker Compose
        API["reconciliador-api<br/>FastAPI · decide"]
        PG[("postgres<br/>fuente de verdad")]
        N8N["n8n + n8n-runners<br/>orquesta"]
    end
    DEMO["Pantalla de demo<br/>/demo/"]
    WH --> API
    RC --> API
    CSV --> API
    API <--> PG
    N8N -- "HTTP + token" --> API
    DEMO -- "HTTP + token" --> API
    N8N -- "mails" --> OPS["Equipo de operaciones"]
```

| Servicio | Imagen (versión fijada) | Responsabilidad |
|---|---|---|
| `postgres` | `postgres:17.12-alpine3.25` | Fuente de verdad. Dos bases: `conciliador` (la API) y `n8n`. No publica puertos. |
| `reconciliador-api` | `python:3.12.16-slim-bookworm` (build propio, target `api`) | HMAC, deduplicación, validadores, extracción/OCR, motor y **toda** escritura contable. Sirve la pantalla de demo. Publicado en `127.0.0.1:8000`. |
| `n8n` | `n8nio/n8n:2.50.16` | Cron, avisos por mail, formulario de aprobación humana, Error Workflow. Publicado en `127.0.0.1:5678`. |
| `n8n-runners` | `n8nio/runners:2.50.16-d99541e` | Ejecuta los nodos Code de n8n en modo externo. |
| `tests` | build propio, target `test`, perfil `test` | pytest contra la base y la API levantadas. Solo corre a pedido. |

### Frontera n8n / FastAPI

- **FastAPI decide**: valida, deduplica, extrae, aplica las reglas y escribe en PostgreSQL.
- **n8n orquesta**: llama a endpoints de la API (`/reconcile/run`, `/exceptions`, `/reconciliations/{id}/approve|reverse`) y avisa. Nunca decide un match, nunca calcula montos y no tiene credenciales de la base `conciliador`.
- La pantalla de demo es otro cliente de la misma API: no tiene lógica de negocio propia, solo muestra lo que la API ya guardó.

## Estructura del repo

```text
api/
  app/
    main.py          endpoints HTTP (FastAPI)
    engine.py        motor rules-first, aprobar y revertir
    extraction.py    PDF nativo (pdfplumber), OCR (Tesseract), señales de alteración
    validators.py    CUIT/CUIL mod 11, CBU/CVU doble mod 10
    security.py      firma y verificación HMAC
    db.py            conexión, advisory locks, migraciones
    models.py        modelos Pydantic de entrada (Decimal, nunca float)
    settings.py      parámetros desde variables de entorno
    simulator.py     escenario sintético por HTTP (CLI y botón de la demo)
    static/demo/     pantalla de demo (HTML + CSS + JS, sin build)
  tests/             pytest + golden set
db/
  init/              crea las bases y usuarios al primer arranque
  migrations/        SQL versionado, se aplica al arrancar la API
n8n/workflows/       workflows exportados como JSON
docs/                esta documentación
```

## Flujo de un webhook

```mermaid
sequenceDiagram
    participant P as Proveedor (simulado)
    participant A as API
    participant DB as PostgreSQL
    participant N as n8n
    P->>A: POST /webhooks/payments + X-Signature
    A->>A: HMAC sobre el cuerpo crudo, ventana de 300 s
    A->>DB: INSERT webhook_events ON CONFLICT DO NOTHING
    alt evento nuevo
        A->>DB: INSERT payments (RECEIVED → VALIDATED) + job_queue
        A-->>P: 200 (menos de 2 s)
    else reenvío
        A-->>P: 200 con el resultado existente (sin duplicar)
    end
    N->>A: POST /reconcile/run (cada 5 min)
    A->>DB: toma trabajos con FOR UPDATE SKIP LOCKED
    A->>DB: pg_advisory_xact_lock(cliente) + cascada + reconciliations + audit_log
    N->>A: GET /exceptions
    N-->>N: avisa por mail las nuevas
```

El webhook responde enseguida y deja el pago en cola (*thin webhook*); el motor corre aparte. Así la respuesta queda muy por debajo del límite de 22 s de Mercado Pago, y un pico de pagos no frena la recepción.

## Comprobante y acreditación

```mermaid
sequenceDiagram
    participant C as Cliente
    participant A as API
    participant DB as PostgreSQL
    C->>A: POST /receipts/ingest (PDF o imagen)
    A->>DB: INSERT receipts por SHA-256 (si ya existe, DUPLICATE)
    A->>A: texto nativo u OCR, señales de alteración, validadores
    alt alterado, ilegible o confianza baja
        A->>DB: FLAGGED_SUSPICIOUS / MANUAL_REVIEW + exceptions
    else legible
        A->>DB: payment receipt_only → motor → PENDING_ACCREDITATION
    end
    Note over A,DB: Un comprobante nunca mueve saldos
    C->>A: llega el webhook verificado de la misma operación
    A->>DB: el pago verificado se imputa; el comprobante queda DUPLICATE enlazado
    A->>DB: si los montos difieren, excepción OBSERVED receipt_amount_mismatch
```

`payments.origin_type` distingue `api_verified` de `receipt_only`. Solo un `api_verified` llega a `AUTO_MATCHED` o `MANUAL_MATCHED`.

## Decisión humana

```mermaid
sequenceDiagram
    participant O as Operador
    participant UI as n8n (formulario) o pantalla de demo
    participant A as API
    participant DB as PostgreSQL
    O->>UI: aprueba la propuesta o revierte, con nombre y motivo
    UI->>A: POST /reconciliations/{id}/approve | reverse
    A->>DB: lock del cliente, nueva fila en reconciliations
    Note over A,DB: Revertir no borra: agrega un asiento compensatorio REVERSED
    A->>DB: audit_log con actor, motivo y datos
```

## Motor rules-first

Orden fijo; cada paso puede cortar la cascada. Lo implementa `engine.reconcile_payment`.

| Paso | Regla (`reconciliations.rule`) | Qué resuelve |
|---|---|---|
| 1. Duplicados | `duplicate_of_verified_payment` | Mismo evento, mismo archivo (SHA-256) o misma operación (COELSA ID / `payment_id`). |
| 2. Integridad | `integrity_identifier`, `integrity_date` | Dígito verificador de CUIT/CBU, fecha plausible. Moneda y monto > 0 se validan al entrar. |
| 3. Exacto 1:1 | `exact_1_1` | Referencia fuerte + monto exacto. |
| 4. Tolerancia | `rounding_tolerance` | Diferencia de redondeo hasta `TOLERANCE_ARS` ($ 0,99) / `TOLERANCE_USD` (0). |
| 5. Retención o comisión | `withholding_or_fee` | Diferencia explicada por un certificado cargado o por la comisión de la liquidación. |
| 6. 1:N | `one_to_one_amount`, `one_to_many`, `partial_reference`, `ambiguous_combination`, `one_to_many_over_limit` | Combinación exacta de facturas del cliente, acotada a `MAX_OPEN_INVOICES` (15). Si hay más, sugiere y decide una persona. |
| 7. Fallback | `authorized_payer/…`, `no_customer`, `no_match`, `ambiguous_reference`, `ambiguous_authorized_payer` | Identifica al cliente por un pagador autorizado (`customer_payers`) o manda a la cola manual. |

**Score** (`AUTO_MATCH_MIN_SCORE`, 70 por defecto): monto 45, identificador fuerte 25, CUIT del pagador 20, ventana de fechas 10. Con menos de 70 no se cierra solo. Cada decisión guarda `rule`, `score` y `evidence` (con `score_breakdown`); la pantalla de demo lo muestra tal cual.

Sin IA ni LLM en la decisión: el motor es determinista y el mismo input da la misma salida.

## Estados

```mermaid
stateDiagram-v2
    [*] --> RECEIVED
    RECEIVED --> EXTRACTED: comprobante leído
    RECEIVED --> VALIDATED: webhook
    EXTRACTED --> VALIDATED
    RECEIVED --> DUPLICATE
    EXTRACTED --> FLAGGED_SUSPICIOUS
    EXTRACTED --> MANUAL_REVIEW: OCR dudoso
    VALIDATED --> AUTO_MATCHED
    VALIDATED --> PARTIAL_MATCH
    VALIDATED --> MANUAL_REVIEW
    VALIDATED --> PENDING_ACCREDITATION: solo comprobante
    VALIDATED --> DUPLICATE
    PENDING_ACCREDITATION --> DUPLICATE: llegó la acreditación
    MANUAL_REVIEW --> MANUAL_MATCHED: aprobación humana
    AUTO_MATCHED --> REVERSED
    MANUAL_MATCHED --> REVERSED
    PARTIAL_MATCH --> REVERSED
```

Lista cerrada: `RECEIVED`, `EXTRACTED`, `VALIDATED`, `PENDING_ACCREDITATION`, `AUTO_MATCHED`, `MANUAL_MATCHED`, `PARTIAL_MATCH`, `OBSERVED`, `MANUAL_REVIEW`, `FLAGGED_SUSPICIOUS`, `DUPLICATE`, `REVERSED`. `OBSERVED` se usa en excepciones que piden mirar algo sin frenar el dinero (por ejemplo, `receipt_amount_mismatch`). Toda transición queda en `audit_log`.

## Modelo de datos

```mermaid
erDiagram
    webhook_events ||--o| payments : origina
    receipts ||--o| payments : origina
    payments ||--o| payments : "acreditado por"
    payments ||--o{ reconciliations : decide
    reconciliations ||--o| reconciliations : revierte
    reconciliations ||--o{ reconciliation_items : imputa
    invoices ||--o{ reconciliation_items : recibe
    payments ||--o{ exceptions : genera
    receipts ||--o{ exceptions : genera
    invoices ||--o{ withholding_certificates : explica
    payments ||--o{ audit_log : registra
    job_queue }o--|| payments : procesa
```

| Tabla | Clave de idempotencia o regla |
|---|---|
| `webhook_events` | `UNIQUE (source, external_event_id)` |
| `receipts` | `UNIQUE (sha256_hash)` |
| `payments` | `origin_type` `api_verified` / `receipt_only`; montos `NUMERIC(18,2)` |
| `invoices` | saldo `open_amount` que solo baja con imputaciones |
| `reconciliations` | sin `DELETE` (trigger); se revierte con una fila `REVERSED` que apunta a la original (`reverses_id UNIQUE`) |
| `reconciliation_items` | qué factura recibió cuánto |
| `exceptions` | motivo (`reason_code`), detalle y estado abierto/resuelto |
| `audit_log` | append-only (triggers bloquean `UPDATE` y `DELETE`) |
| `customer_payers` | terceros autorizados a pagar por un cliente |
| `withholding_certificates` | certificados de retención que explican diferencias |
| `job_queue` | cola con `FOR UPDATE SKIP LOCKED`, backoff y DLQ |

Las migraciones están en `db/migrations/` y se aplican al arrancar la API, una sola vez cada una.

## Garantías

- **Dinero:** `NUMERIC(18,2)` en la base y `decimal.Decimal` en Python; el JSON entra con `parse_float=Decimal` y sale como texto. Redondeo explícito `ROUND_HALF_EVEN`. La pantalla de demo formatea y suma montos desde el texto, sin float.
- **Idempotencia:** `INSERT … ON CONFLICT DO NOTHING` y se devuelve el resultado existente. Reenvíos y ráfagas concurrentes: 0 duplicados contables (probado en `test_webhooks.py`).
- **Concurrencia:** `pg_advisory_xact_lock` con clave de 64 bits derivada de SHA-256 por cliente; los workers toman la cola con `SKIP LOCKED`.
- **Auditoría:** cada transición en `audit_log`, con actor y datos usados.

## Seguridad

- **Webhook:** `X-Signature: ts=<unix>,v1=<hex>`, HMAC-SHA256 sobre `"<ts>." + cuerpo crudo` con `WEBHOOK_HMAC_SECRET`; se rechaza fuera de una ventana de 300 s (anti-replay) y se compara en tiempo constante.
- **Resto de la API:** `Authorization: Bearer <INTERNAL_API_TOKEN>`. Es un token de servicio, no un usuario: ver [`entrega-cliente.md`](entrega-cliente.md).
- **Puertos:** API y n8n publicados solo en `127.0.0.1`; PostgreSQL no se publica. No hay `/metrics`.
- **Secretos:** en `.env`, fuera de git. En el repo solo está `.env.example`.
- **Simulador:** `POST /simulator/scenario` responde 404 salvo con `DEMO_MODE=true`.

---

Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos
