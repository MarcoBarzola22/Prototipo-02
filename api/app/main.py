"""API del conciliador. FastAPI decide; n8n solo orquesta llamando a estos endpoints."""

import csv
import hashlib
import hmac
import io
import json
import logging
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import TypeAdapter
from starlette.concurrency import run_in_threadpool

from app import engine, settings, simulator
from app.db import add_exception, audit, connect, enqueue_reconcile, jsonb, migrate, set_status
from app.extraction import extract, sniff_mime
from app.models import (ApproveIn, CustomerPayerIn, InvoiceIn, ReverseIn, WebhookPayment,
                        WithholdingCertificateIn)
from app.security import verify_signature
from app.validators import identifier_errors

log = logging.getLogger("conciliador")
LAB_LABEL = "Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos"

# Palabras del cliente, por estado.
MESSAGES = {
    "VALIDATED": "Recibimos el pago. Lo estamos conciliando.",
    "PENDING_ACCREDITATION": "Este pago todavía no se acreditó.",
    "AUTO_MATCHED": "El pago está acreditado e imputado.",
    "MANUAL_MATCHED": "El pago se imputó a mano.",
    "PARTIAL_MATCH": "El pago se imputó en parte: queda saldo por cubrir o a favor.",
    "MANUAL_REVIEW": "Hay que revisar este pago a mano.",
    "OBSERVED": "El pago tiene datos para revisar.",
    "FLAGGED_SUSPICIOUS": "Este comprobante tiene señales de alteración. No lo tomes como cobro.",
    "DUPLICATE": "Este pago ya estaba cargado.",
    "REVERSED": "La imputación se revirtió.",
}


class MoneyJSONResponse(JSONResponse):
    """Decimal sale como texto ("1234.50"): el encoder por defecto de FastAPI lo pasaría a float."""

    media_type = "application/json; charset=utf-8"

    def render(self, content: object) -> bytes:
        return json.dumps(content, default=str, ensure_ascii=False).encode("utf-8")


def reply(content: dict, status_code: int = 200) -> MoneyJSONResponse:
    return MoneyJSONResponse({**content, "label": LAB_LABEL}, status_code=status_code)


def require_token(authorization: str | None = Header(None)) -> None:
    expected = f"Bearer {settings.INTERNAL_API_TOKEN}".encode()
    if not authorization or not hmac.compare_digest(authorization.encode(), expected):
        raise HTTPException(401, "Token interno inválido")


internal = [Depends(require_token)]


@asynccontextmanager
async def lifespan(_: FastAPI):
    logging.basicConfig(level=logging.INFO)
    migrate()
    yield


app = FastAPI(title="Conciliador Automático de Transferencias", description=LAB_LABEL, lifespan=lifespan)


@app.exception_handler(engine.Conflict)
async def _conflict(_: Request, exc: engine.Conflict) -> MoneyJSONResponse:
    return reply({"detail": str(exc)}, 409)


@app.exception_handler(LookupError)
async def _not_found(_: Request, exc: LookupError) -> MoneyJSONResponse:
    return reply({"detail": str(exc)}, 404)


async def _body(request: Request, limit: int) -> bytes:
    body = await request.body()
    if len(body) > limit:
        raise HTTPException(413, "El archivo es demasiado grande")
    if not body:
        raise HTTPException(400, "El cuerpo está vacío")
    return body


@app.get("/")
def root() -> MoneyJSONResponse:
    return reply({"service": "reconciliador-api"})


@app.get("/health")
def health() -> MoneyJSONResponse:
    with connect() as conn:
        conn.execute("SELECT 1")
    return reply({"status": "ok"})


# --- Webhook de pagos (simulador MP) ------------------------------------------------

@app.post("/webhooks/payments")
async def webhook_payments(request: Request) -> MoneyJSONResponse:
    body = await _body(request, settings.MAX_WEBHOOK_BYTES)
    try:
        ts = verify_signature(request.headers.get("x-signature"), body, settings.WEBHOOK_HMAC_SECRET,
                              settings.REPLAY_WINDOW_SECONDS)
    except ValueError as exc:
        raise HTTPException(401, str(exc)) from None
    try:
        event = WebhookPayment.model_validate(json.loads(body, parse_float=Decimal))
    except ValueError as exc:  # JSON inválido o ValidationError
        raise HTTPException(422, str(exc)) from None
    return reply(await run_in_threadpool(_store_webhook, event, body, ts))


def _store_webhook(event: WebhookPayment, body: bytes, ts: int) -> dict:
    with connect() as conn:
        row = conn.execute(
            "INSERT INTO webhook_events (source, external_event_id, signature_ts, raw_body_sha256, payload)"
            " VALUES (%s, %s, to_timestamp(%s), %s, %s) ON CONFLICT (source, external_event_id) DO NOTHING RETURNING id",
            (settings.WEBHOOK_SOURCE, event.event_id, ts, hashlib.sha256(body).hexdigest(),
             jsonb(event.model_dump(mode="json"))),
        ).fetchone()
        if row is None:  # reenvío: se devuelve el resultado existente
            prev = conn.execute(
                "SELECT w.id AS webhook_event_id, p.id AS payment_id, p.status FROM webhook_events w"
                " LEFT JOIN payments p ON p.webhook_event_id = w.id WHERE w.source = %s AND w.external_event_id = %s",
                (settings.WEBHOOK_SOURCE, event.event_id)).fetchone()
            return {"result": "DUPLICATE", **prev, "message": MESSAGES["DUPLICATE"]}
        event_id = row["id"]
        if event.status != "approved":
            audit(conn, "webhook_event", event_id, "ignored_status", "api", data={"status": event.status})
            return {"result": "ignored", "webhook_event_id": event_id, "reason": f"status={event.status}"}
        pay = conn.execute(
            "INSERT INTO payments (origin_type, webhook_event_id, external_payment_id, coelsa_id, reference, amount,"
            " fee_amount, currency, payer_cuit, payer_cbu, payer_alias, payer_name, operation_at, accredited_at)"
            " VALUES ('api_verified', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT DO NOTHING RETURNING id",
            (event_id, event.payment_id, event.coelsa_id, event.reference, event.amount, event.fee_amount,
             event.currency, event.payer.cuit, event.payer.cbu, event.payer.alias, event.payer.name,
             event.operation_at, event.accredited_at or event.operation_at),
        ).fetchone()
        if pay is None:  # mismo payment_id / COELSA ID con otro event_id
            add_exception(conn, "DUPLICATE", "operation_key_exists", {"payment_id": event.payment_id},
                          webhook_event_id=event_id)
            audit(conn, "webhook_event", event_id, "duplicate_operation", "api", to_status="DUPLICATE")
            return {"result": "DUPLICATE", "webhook_event_id": event_id, "message": MESSAGES["DUPLICATE"]}
        payment_id = pay["id"]
        audit(conn, "payment", payment_id, "created", "api", to_status="RECEIVED", data={"webhook_event_id": event_id})
        set_status(conn, "payment", payment_id, "VALIDATED", "api", {"hmac": "ok"})
        enqueue_reconcile(conn, payment_id)
    return {"result": "accepted", "webhook_event_id": event_id, "payment_id": payment_id,
            "status": "VALIDATED", "message": MESSAGES["VALIDATED"]}


# --- Comprobantes ---------------------------------------------------------------------

@app.post("/receipts/ingest", dependencies=internal)
async def ingest_receipt(request: Request, filename: str | None = None) -> MoneyJSONResponse:
    """Cuerpo = bytes del PDF/PNG/JPEG. El tipo se detecta por contenido, no por el Content-Type."""
    data = await _body(request, settings.MAX_UPLOAD_BYTES)
    if (mime := sniff_mime(data)) is None:
        raise HTTPException(415, "Formato no soportado: subí un PDF, PNG o JPEG")
    return reply(await run_in_threadpool(_ingest_receipt, data, mime, (filename or "")[:255] or None))


def _ingest_receipt(data: bytes, mime: str, filename: str | None) -> dict:
    digest = hashlib.sha256(data).hexdigest()
    with connect() as conn:
        row = conn.execute(
            "INSERT INTO receipts (sha256_hash, filename, mime_type, size_bytes) VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (sha256_hash) DO NOTHING RETURNING id", (digest, filename, mime, len(data))).fetchone()
        if row is None:
            prev = conn.execute(
                "SELECT r.id AS receipt_id, r.status, p.id AS payment_id, p.status AS payment_status FROM receipts r"
                " LEFT JOIN payments p ON p.receipt_id = r.id WHERE r.sha256_hash = %s", (digest,)).fetchone()
            audit(conn, "receipt", prev["receipt_id"], "duplicate_upload", "api", data={"filename": filename})
            return {"result": "DUPLICATE", **prev, "message": "Este comprobante ya se había cargado."}
        rid = row["id"]
        audit(conn, "receipt", rid, "created", "api", to_status="RECEIVED", data={"sha256": digest, "filename": filename})

        try:
            ex = extract(data, mime)
        except Exception as exc:  # archivo corrupto o ilegible: no se pierde, va a revisión
            log.exception("Falló la extracción del comprobante %s", rid)
            set_status(conn, "receipt", rid, "MANUAL_REVIEW", "api", {"reason": "extraction_failed"})
            add_exception(conn, "MANUAL_REVIEW", "extraction_failed", {"error": str(exc)[:500]}, receipt_id=rid)
            return {"result": "MANUAL_REVIEW", "receipt_id": rid, "reason": "extraction_failed",
                    "message": MESSAGES["MANUAL_REVIEW"]}
        conn.execute("UPDATE receipts SET extraction = %s, extraction_confidence = %s WHERE id = %s",
                     (jsonb({"method": ex.method, "fields": ex.fields, "flags": ex.flags, "text": ex.text[:5000]}),
                      ex.confidence, rid))
        set_status(conn, "receipt", rid, "EXTRACTED", "api", {"method": ex.method, "confidence": ex.confidence})

        f = ex.fields
        problem = None
        if ex.flags:
            problem = ("FLAGGED_SUSPICIOUS", "tampering_signals", {"flags": ex.flags})
        elif ex.confidence < settings.OCR_MIN_CONFIDENCE:
            problem = ("MANUAL_REVIEW", "low_ocr_confidence", {"confidence": ex.confidence})
        elif not f.get("amount"):
            problem = ("MANUAL_REVIEW", "missing_amount", {})
        elif errors := identifier_errors(f.get("payer_cuit"), f.get("payer_cbu")):
            problem = ("FLAGGED_SUSPICIOUS", "invalid_identifier", {"errors": errors})
        if problem:
            status, reason, detail = problem
            set_status(conn, "receipt", rid, status, "api", {"reason": reason})
            add_exception(conn, status, reason, detail, receipt_id=rid)
            return {"result": status, "receipt_id": rid, "reason": reason, "fields": f, "message": MESSAGES[status]}

        set_status(conn, "receipt", rid, "VALIDATED", "api")
        pay = conn.execute(
            "INSERT INTO payments (origin_type, receipt_id, coelsa_id, reference, amount, currency, payer_cuit,"
            " payer_cbu, operation_at) VALUES ('receipt_only', %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT DO NOTHING RETURNING id",
            (rid, f.get("coelsa_id"), f.get("reference"), f["amount"], f["currency"], f.get("payer_cuit"),
             f.get("payer_cbu"), f.get("operation_at")),
        ).fetchone()
        if pay is None:  # otro comprobante con el mismo COELSA ID
            set_status(conn, "receipt", rid, "DUPLICATE", "api", {"reason": "operation_key_exists"})
            add_exception(conn, "DUPLICATE", "operation_key_exists", {"coelsa_id": f.get("coelsa_id")}, receipt_id=rid)
            return {"result": "DUPLICATE", "receipt_id": rid, "message": MESSAGES["DUPLICATE"]}
        payment_id = pay["id"]
        audit(conn, "payment", payment_id, "created", "api", to_status="RECEIVED", data={"receipt_id": rid})
        set_status(conn, "payment", payment_id, "VALIDATED", "api", {"origin_type": "receipt_only"})
        enqueue_reconcile(conn, payment_id)
    return {"result": "accepted", "receipt_id": rid, "payment_id": payment_id, "status": "VALIDATED", "fields": f,
            "message": f"Recibimos el comprobante. {MESSAGES['PENDING_ACCREDITATION']}"}


# --- Facturas -------------------------------------------------------------------------

async def _rows(request: Request, model: type) -> list:
    """Lista JSON o CSV UTF-8 (encabezados = campos del modelo). Todo o nada: si una fila falla, 422 y no entra ninguna."""
    body = await _body(request, settings.MAX_UPLOAD_BYTES)
    try:
        if request.headers.get("content-type", "").startswith("text/csv"):
            rows = [{k.strip(): (v.strip() or None) for k, v in r.items() if k}
                    for r in csv.DictReader(io.StringIO(body.decode("utf-8-sig")))]
        else:
            rows = json.loads(body, parse_float=Decimal)
        return TypeAdapter(list[model]).validate_python(rows)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post("/invoices/import", dependencies=internal)
async def import_invoices(request: Request) -> MoneyJSONResponse:
    """Facturas pendientes. Montos con punto decimal."""
    return reply(await run_in_threadpool(_insert_invoices, await _rows(request, InvoiceIn)))


def _insert_invoices(invoices: list[InvoiceIn]) -> dict:
    inserted = 0
    with connect() as conn:
        for i in invoices:
            inserted += conn.execute(
                "INSERT INTO invoices (customer_cuit, customer_name, invoice_number, reference, issue_date, due_date,"
                " amount, currency, open_amount) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (customer_cuit, invoice_number) DO NOTHING",
                (i.customer_cuit, i.customer_name, i.invoice_number, i.reference, i.issue_date, i.due_date,
                 i.amount, i.currency, i.amount)).rowcount
    return {"received": len(invoices), "inserted": inserted, "skipped_existing": len(invoices) - inserted}


@app.post("/customer-payers", dependencies=internal)
async def import_customer_payers(request: Request) -> MoneyJSONResponse:
    """Terceros autorizados a pagar por un cliente (paso 7 del motor)."""
    return reply(await run_in_threadpool(_insert_payers, await _rows(request, CustomerPayerIn)))


def _insert_payers(payers: list[CustomerPayerIn]) -> dict:
    inserted = 0
    with connect() as conn:
        for p in payers:
            inserted += conn.execute(
                "INSERT INTO customer_payers (customer_cuit, payer_cuit, payer_cbu, payer_name) VALUES (%s, %s, %s, %s)"
                " ON CONFLICT DO NOTHING", (p.customer_cuit, p.payer_cuit, p.payer_cbu, p.payer_name)).rowcount
    return {"received": len(payers), "inserted": inserted, "skipped_existing": len(payers) - inserted}


@app.post("/withholding-certificates", dependencies=internal)
async def import_certificates(request: Request) -> MoneyJSONResponse:
    """Certificados de retención (paso 5). invoice_number vincula la factura del mismo cliente."""
    return reply(await run_in_threadpool(_insert_certificates, await _rows(request, WithholdingCertificateIn)))


def _insert_certificates(certs: list[WithholdingCertificateIn]) -> dict:
    inserted = 0
    with connect() as conn:  # si una factura no existe, la excepción deshace todo el lote
        for c in certs:
            invoice_id = None
            if c.invoice_number:
                row = conn.execute("SELECT id FROM invoices WHERE customer_cuit = %s AND invoice_number = %s",
                                   (c.customer_cuit, c.invoice_number)).fetchone()
                if row is None:
                    raise HTTPException(422, f"No existe la factura {c.invoice_number} de ese cliente")
                invoice_id = row["id"]
            inserted += conn.execute(
                "INSERT INTO withholding_certificates (customer_cuit, certificate_number, tax_type, amount, currency,"
                " issue_date, invoice_id) VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (c.customer_cuit, c.certificate_number, c.tax_type, c.amount, c.currency, c.issue_date, invoice_id)).rowcount
    return {"received": len(certs), "inserted": inserted, "skipped_existing": len(certs) - inserted}


# --- Conciliación (worker disparado por n8n) -------------------------------------------

@app.post("/reconcile/run", dependencies=internal)
def reconcile_run(limit: int = 50) -> MoneyJSONResponse:
    """Procesa la cola con FOR UPDATE SKIP LOCKED; los fallos reintentan con backoff y, agotados, van a la DLQ."""
    results, failed, dead = [], 0, 0
    for _ in range(max(1, min(limit, 500))):
        with connect() as conn:
            job = conn.execute(
                "SELECT * FROM job_queue WHERE finished_at IS NULL AND dead_at IS NULL AND run_after <= now()"
                " ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED").fetchone()
            if job is None:
                break
            try:
                with conn.transaction():  # savepoint: si falla, se deshace solo lo del motor
                    result = engine.reconcile_payment(conn, job["payload"]["payment_id"])
                conn.execute("UPDATE job_queue SET finished_at = now(), attempts = attempts + 1 WHERE id = %s", (job["id"],))
                if result:
                    results.append({**result, "message": MESSAGES.get(result["status"])})
            except Exception as exc:
                log.exception("Falló el job %s", job["id"])
                attempts = job["attempts"] + 1
                is_dead = attempts >= settings.MAX_JOB_ATTEMPTS
                conn.execute(
                    "UPDATE job_queue SET attempts = %s, last_error = %s, run_after = now() + make_interval(secs => %s),"
                    " dead_at = CASE WHEN %s THEN now() END WHERE id = %s",
                    (attempts, repr(exc)[:2000], 30 * 2 ** attempts, is_dead, job["id"]))
                failed += 1
                dead += is_dead
    return reply({"processed": len(results), "failed": failed, "dead_lettered": dead, "results": results})


@app.get("/exceptions", dependencies=internal)
def list_exceptions(limit: int = 200) -> MoneyJSONResponse:
    """Las más nuevas primero: un atraso de excepciones viejas sin resolver no tapa las nuevas."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT e.id, e.status, e.reason_code, e.detail, e.created_at, e.payment_id, e.receipt_id,"
            " e.webhook_event_id, p.amount, p.currency, p.reference, p.origin_type, p.status AS payment_status,"
            " (SELECT max(r.id) FROM reconciliations r WHERE r.payment_id = e.payment_id) AS reconciliation_id"
            " FROM exceptions e LEFT JOIN payments p ON p.id = e.payment_id"
            " WHERE e.resolved_at IS NULL ORDER BY e.id DESC LIMIT %s", (max(1, min(limit, 500)),)).fetchall()
    return reply({"items": [{**r, "message": MESSAGES.get(r["status"])} for r in rows]})


@app.get("/summary", dependencies=internal)
def summary() -> MoneyJSONResponse:
    """Tablero: pagos por estado y moneda, excepciones abiertas y facturas con saldo."""
    with connect() as conn:
        payments = conn.execute("SELECT status, currency, count(*) AS count, sum(amount) AS amount FROM payments"
                                " GROUP BY status, currency ORDER BY status, currency").fetchall()
        invoices = conn.execute("SELECT currency, count(*) AS count, sum(open_amount) AS open_amount FROM invoices"
                                " WHERE open_amount > 0 GROUP BY currency ORDER BY currency").fetchall()
        open_exceptions = conn.execute("SELECT count(*) AS n FROM exceptions WHERE resolved_at IS NULL").fetchone()["n"]
    return reply({"payments_by_status": payments, "open_invoices": invoices, "open_exceptions": open_exceptions,
                  "messages": MESSAGES, "demo_mode": settings.DEMO_MODE})


@app.get("/payments", dependencies=internal)
def list_payments(status: str | None = None, limit: int = 100) -> MoneyJSONResponse:
    """Lo más nuevo primero, con la última decisión del motor."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT p.id, p.origin_type, p.amount, p.currency, p.status, p.reference, p.payer_cuit, p.coelsa_id,"
            " p.unapplied_amount, p.created_at, r.id AS reconciliation_id, r.rule, r.score"
            " FROM payments p LEFT JOIN LATERAL (SELECT id, rule, score FROM reconciliations"
            "  WHERE payment_id = p.id ORDER BY id DESC LIMIT 1) r ON true"
            " WHERE %(status)s::text IS NULL OR p.status = %(status)s ORDER BY p.id DESC LIMIT %(limit)s",
            {"status": status, "limit": max(1, min(limit, 500))}).fetchall()
    return reply({"items": [{**r, "message": MESSAGES.get(r["status"])} for r in rows]})


@app.get("/invoices", dependencies=internal)
def list_invoices(open: bool = True, limit: int = 100) -> MoneyJSONResponse:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, customer_cuit, customer_name, invoice_number, reference, issue_date, due_date, amount, currency,"
            " open_amount FROM invoices WHERE NOT %s OR open_amount > 0 ORDER BY id DESC LIMIT %s",
            (open, max(1, min(limit, 500)))).fetchall()
    return reply({"items": rows})


@app.get("/payments/{payment_id}", dependencies=internal)
def get_payment(payment_id: int) -> MoneyJSONResponse:
    with connect() as conn:
        payment = conn.execute("SELECT * FROM payments WHERE id = %s", (payment_id,)).fetchone()
        if payment is None:
            raise LookupError("No existe ese pago.")
        recs = conn.execute("SELECT * FROM reconciliations WHERE payment_id = %s ORDER BY id", (payment_id,)).fetchall()
        trail = conn.execute("SELECT * FROM audit_log WHERE entity_type = 'payment' AND entity_id = %s ORDER BY id",
                             (payment_id,)).fetchall()
    return reply({"payment": payment, "message": MESSAGES.get(payment["status"]), "reconciliations": recs,
                  "audit_log": trail})


@app.post("/reconciliations/{reconciliation_id}/approve", dependencies=internal)
def approve_reconciliation(reconciliation_id: int, body: ApproveIn) -> MoneyJSONResponse:
    allocations = [a.model_dump() for a in body.allocations] if body.allocations is not None else None
    with connect() as conn:
        result = engine.approve(conn, reconciliation_id, body.actor, allocations)
    return reply({**result, "message": MESSAGES["MANUAL_MATCHED"]})


@app.post("/reconciliations/{reconciliation_id}/reverse", dependencies=internal)
def reverse_reconciliation(reconciliation_id: int, body: ReverseIn) -> MoneyJSONResponse:
    with connect() as conn:
        result = engine.reverse(conn, reconciliation_id, body.actor, body.reason)
    return reply({**result, "message": MESSAGES["REVERSED"]})


# --- Demo de laboratorio --------------------------------------------------------------

@app.post("/simulator/scenario", dependencies=internal)
def simulator_scenario() -> MoneyJSONResponse:
    """Carga un escenario sintético completo. Solo con DEMO_MODE=true."""
    if not settings.DEMO_MODE:
        raise HTTPException(404, "El simulador está apagado (DEMO_MODE=false)")
    return reply(simulator.run_scenario("http://127.0.0.1:8000", settings.INTERNAL_API_TOKEN, settings.WEBHOOK_HMAC_SECRET))


app.mount("/demo", StaticFiles(directory=Path(__file__).parent / "static" / "demo", html=True), name="demo")
