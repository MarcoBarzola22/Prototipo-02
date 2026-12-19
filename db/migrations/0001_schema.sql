-- Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos
-- Esquema base. Fuente: docs/prototipo-02-conciliador-context.md §4 y §5.
-- Montos: NUMERIC(18,2). Moneda siempre explícita. Sin FLOAT.

-- Lista cerrada de estados canónicos (AGENTS.md). Para agregar uno, primero el context pack.
CREATE DOMAIN recon_status AS text CHECK (VALUE IN (
  'RECEIVED', 'EXTRACTED', 'VALIDATED', 'PENDING_ACCREDITATION',
  'AUTO_MATCHED', 'MANUAL_MATCHED', 'PARTIAL_MATCH', 'OBSERVED',
  'MANUAL_REVIEW', 'FLAGGED_SUSPICIOUS', 'DUPLICATE', 'REVERSED'
));
CREATE DOMAIN currency_code AS char(3) CHECK (VALUE IN ('ARS', 'USD'));
CREATE DOMAIN money_amount  AS numeric(18,2);
CREATE DOMAIN cuit_digits   AS char(11) CHECK (VALUE ~ '^[0-9]{11}$');
CREATE DOMAIN cbu_digits    AS char(22) CHECK (VALUE ~ '^[0-9]{22}$'); -- CBU o CVU
CREATE DOMAIN sha256_hex    AS char(64) CHECK (VALUE ~ '^[0-9a-f]{64}$');

-- Ingesta ---------------------------------------------------------------

CREATE TABLE webhook_events (
  id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  source             text        NOT NULL,          -- ej. 'mp_simulado'
  external_event_id  text        NOT NULL,
  signature_ts       timestamptz NOT NULL,          -- ts firmado, para anti-replay
  raw_body_sha256    sha256_hex  NOT NULL,
  payload            jsonb       NOT NULL,
  received_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (source, external_event_id)
);

CREATE TABLE receipts (
  id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  sha256_hash           sha256_hex   NOT NULL UNIQUE,
  filename              text,
  mime_type             text         NOT NULL,
  size_bytes            integer      NOT NULL CHECK (size_bytes > 0),
  status                recon_status NOT NULL DEFAULT 'RECEIVED',
  extraction            jsonb,                      -- texto, campos y método (pdf_text / ocr)
  extraction_confidence numeric(4,3) CHECK (extraction_confidence BETWEEN 0 AND 1),
  created_at            timestamptz  NOT NULL DEFAULT now()
);

-- Un comprobante es un aviso, nunca prueba de cobro: origin_type lo separa.
CREATE TABLE payments (
  id                       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  origin_type              text          NOT NULL CHECK (origin_type IN ('api_verified', 'receipt_only')),
  webhook_event_id         bigint        REFERENCES webhook_events (id),
  receipt_id               bigint        REFERENCES receipts (id),
  external_payment_id      text,                    -- payment_id del proveedor
  coelsa_id                text,
  reference                text,
  amount                   money_amount  NOT NULL CHECK (amount > 0),
  currency                 currency_code NOT NULL,
  payer_cuit               cuit_digits,
  payer_cbu                cbu_digits,
  payer_alias              text,
  payer_name               text,
  operation_at             timestamptz,
  accredited_at            timestamptz,             -- solo con evento verificado
  accreditation_payment_id bigint        REFERENCES payments (id), -- receipt_only confirmado por un api_verified
  unapplied_amount         money_amount  NOT NULL DEFAULT 0 CHECK (unapplied_amount >= 0), -- saldo a favor
  status                   recon_status  NOT NULL DEFAULT 'RECEIVED',
  created_at               timestamptz   NOT NULL DEFAULT now(),
  CHECK (
    (origin_type = 'api_verified' AND webhook_event_id IS NOT NULL AND receipt_id IS NULL) OR
    (origin_type = 'receipt_only' AND receipt_id IS NOT NULL AND webhook_event_id IS NULL)
  ),
  CHECK (origin_type = 'api_verified' OR accredited_at IS NULL),
  CHECK (unapplied_amount <= amount)
);
-- Clave de operación: el mismo pago no entra dos veces por la misma vía.
CREATE UNIQUE INDEX payments_op_payment_id ON payments (origin_type, external_payment_id) WHERE external_payment_id IS NOT NULL;
CREATE UNIQUE INDEX payments_op_coelsa_id  ON payments (origin_type, coelsa_id)           WHERE coelsa_id IS NOT NULL;
CREATE UNIQUE INDEX payments_receipt       ON payments (receipt_id)                       WHERE receipt_id IS NOT NULL;
CREATE UNIQUE INDEX payments_webhook_event ON payments (webhook_event_id)                 WHERE webhook_event_id IS NOT NULL;
CREATE INDEX payments_status ON payments (status);
CREATE INDEX payments_payer  ON payments (payer_cuit);

-- Facturas (mock / CSV) -------------------------------------------------

CREATE TABLE invoices (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  customer_cuit  cuit_digits   NOT NULL,
  customer_name  text          NOT NULL,
  invoice_number text          NOT NULL,
  reference      text,
  issue_date     date          NOT NULL,
  due_date       date,
  amount         money_amount  NOT NULL CHECK (amount > 0),
  currency       currency_code NOT NULL,
  open_amount    money_amount  NOT NULL CHECK (open_amount >= 0),
  created_at     timestamptz   NOT NULL DEFAULT now(),
  UNIQUE (customer_cuit, invoice_number),
  CHECK (open_amount <= amount)
);
CREATE INDEX invoices_open ON invoices (customer_cuit, currency) WHERE open_amount > 0;
CREATE INDEX invoices_reference ON invoices (reference) WHERE reference IS NOT NULL;

-- Conciliación ----------------------------------------------------------

-- Sin DELETE (ver 0002): se revierte con un asiento compensatorio REVERSED.
CREATE TABLE reconciliations (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  payment_id     bigint        NOT NULL REFERENCES payments (id),
  status         recon_status  NOT NULL,
  rule           text          NOT NULL,              -- regla aplicada
  score          numeric(5,2)  NOT NULL CHECK (score BETWEEN 0 AND 100),
  evidence       jsonb         NOT NULL,              -- datos usados en la decisión
  matched_amount money_amount  NOT NULL,
  currency       currency_code NOT NULL,
  reverses_id    bigint        UNIQUE REFERENCES reconciliations (id),
  actor          text          NOT NULL DEFAULT 'engine',
  created_at     timestamptz   NOT NULL DEFAULT now(),
  CHECK ((status = 'REVERSED') = (reverses_id IS NOT NULL))
);
CREATE INDEX reconciliations_payment ON reconciliations (payment_id);

-- Puente N:M. En un asiento REVERSED los importes van en negativo.
CREATE TABLE reconciliation_items (
  id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  reconciliation_id bigint       NOT NULL REFERENCES reconciliations (id),
  invoice_id        bigint       NOT NULL REFERENCES invoices (id),
  applied_amount    money_amount NOT NULL CHECK (applied_amount <> 0),
  UNIQUE (reconciliation_id, invoice_id)
);
CREATE INDEX reconciliation_items_invoice ON reconciliation_items (invoice_id);

CREATE TABLE exceptions (
  id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  payment_id       bigint       REFERENCES payments (id),
  receipt_id       bigint       REFERENCES receipts (id),
  webhook_event_id bigint       REFERENCES webhook_events (id),
  status           recon_status NOT NULL CHECK (status IN ('OBSERVED', 'MANUAL_REVIEW', 'FLAGGED_SUSPICIOUS', 'DUPLICATE')),
  reason_code      text         NOT NULL,
  detail           jsonb        NOT NULL DEFAULT '{}',
  resolved_at      timestamptz,
  resolved_by      text,
  created_at       timestamptz  NOT NULL DEFAULT now(),
  CHECK (num_nonnulls(payment_id, receipt_id, webhook_event_id) >= 1),
  CHECK ((resolved_at IS NULL) = (resolved_by IS NULL))
);
CREATE INDEX exceptions_open ON exceptions (created_at) WHERE resolved_at IS NULL;

-- Append-only (ver 0002). Cada transición de estado deja una fila.
CREATE TABLE audit_log (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  entity_type text         NOT NULL,                  -- 'payment', 'receipt', 'reconciliation', ...
  entity_id   bigint       NOT NULL,
  action      text         NOT NULL,
  from_status recon_status,
  to_status   recon_status,
  actor       text         NOT NULL,
  data        jsonb        NOT NULL DEFAULT '{}',
  created_at  timestamptz  NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX audit_log_entity ON audit_log (entity_type, entity_id);

-- Extensiones de cliente real -------------------------------------------

CREATE TABLE customer_payers (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  customer_cuit cuit_digits NOT NULL,
  payer_cuit    cuit_digits,
  payer_cbu     cbu_digits,
  payer_name    text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  CHECK (num_nonnulls(payer_cuit, payer_cbu) >= 1),
  UNIQUE NULLS NOT DISTINCT (customer_cuit, payer_cuit, payer_cbu)
);
CREATE INDEX customer_payers_cuit ON customer_payers (payer_cuit);
CREATE INDEX customer_payers_cbu  ON customer_payers (payer_cbu);

CREATE TABLE withholding_certificates (
  id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  customer_cuit      cuit_digits   NOT NULL,
  certificate_number text          NOT NULL,
  tax_type           text          NOT NULL,          -- texto libre: el criterio fiscal es del estudio contable
  amount             money_amount  NOT NULL CHECK (amount > 0),
  currency           currency_code NOT NULL,
  issue_date         date          NOT NULL,
  invoice_id         bigint        REFERENCES invoices (id),
  payment_id         bigint        REFERENCES payments (id),
  created_at         timestamptz   NOT NULL DEFAULT now(),
  UNIQUE (customer_cuit, certificate_number)
);

-- Cola de trabajo -------------------------------------------------------
-- Consumo: WHERE finished_at IS NULL AND dead_at IS NULL AND run_after <= now()
--          ORDER BY id FOR UPDATE SKIP LOCKED. dead_at marca la DLQ.
CREATE TABLE job_queue (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind        text        NOT NULL,                   -- ej. 'reconcile_payment'
  dedupe_key  text        NOT NULL,
  payload     jsonb       NOT NULL DEFAULT '{}',
  attempts    integer     NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  run_after   timestamptz NOT NULL DEFAULT now(),     -- backoff
  last_error  text,
  finished_at timestamptz,
  dead_at     timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (kind, dedupe_key)
);
CREATE INDEX job_queue_ready ON job_queue (run_after, id) WHERE finished_at IS NULL AND dead_at IS NULL;
