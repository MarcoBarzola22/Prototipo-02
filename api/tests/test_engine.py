"""Motor rules-first contra el golden set (tests/golden/engine_cases.json), sobre PostgreSQL real con ROLLBACK."""

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from app import engine
from conftest import bad_cuit, cuit

CASES = json.loads((Path(__file__).parent / "golden" / "engine_cases.json").read_text(encoding="utf-8"))["cases"]
EXCEPTION_STATUSES = {"OBSERVED", "MANUAL_REVIEW", "FLAGGED_SUSPICIOUS"}


def people(run: str) -> dict:
    n = int(run)
    return {"customer": cuit("30", n), "customer2": cuit("33", n), "other": cuit("20", n),
            "unknown": cuit("23", n), "bad_cuit": bad_cuit(cuit("27", n))}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def insert_payment(db, run: str, origin: str, *, amount: str, currency: str = "ARS", fee: str = "0.00",
                   reference: str | None = None, payer_cuit: str | None = None, coelsa: str | None = None,
                   operation_at: datetime | None = None, status: str = "VALIDATED") -> int:
    operation_at = operation_at or datetime.now(timezone.utc)
    tag = f"{run}-{origin}-{coelsa}-{amount}"
    if origin == "api_verified":
        event_id = db.execute(
            "INSERT INTO webhook_events (source, external_event_id, signature_ts, raw_body_sha256, payload)"
            " VALUES ('pytest', %s, now(), %s, '{}') RETURNING id", (f"evt-{tag}", _sha(tag))).fetchone()["id"]
        links = {"webhook_event_id": event_id, "receipt_id": None, "external_payment_id": f"pay-{tag}",
                 "accredited_at": operation_at}
    else:
        receipt_id = db.execute(
            "INSERT INTO receipts (sha256_hash, mime_type, size_bytes, status) VALUES (%s, 'application/pdf', 1, 'VALIDATED')"
            " RETURNING id", (_sha(tag),)).fetchone()["id"]
        links = {"webhook_event_id": None, "receipt_id": receipt_id, "external_payment_id": None, "accredited_at": None}
    return db.execute(
        "INSERT INTO payments (origin_type, webhook_event_id, receipt_id, external_payment_id, coelsa_id, reference,"
        " amount, fee_amount, currency, payer_cuit, operation_at, accredited_at, status)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (origin, links["webhook_event_id"], links["receipt_id"], links["external_payment_id"], coelsa, reference,
         Decimal(amount), Decimal(fee), currency, payer_cuit, operation_at, links["accredited_at"], status),
    ).fetchone()["id"]


def build(db, case: dict, run: str) -> tuple[int, dict]:
    """Carga facturas, certificados, pagadores y el pago del caso. Devuelve (payment_id, {clave: invoice_id})."""
    who = people(run)
    today = date.today()
    invoices = {}
    for spec in case["invoices"]:
        keys = [f"{spec['key']}_{i}" for i in range(1, spec["count"] + 1)] if "count" in spec else [spec["key"]]
        for key in keys:
            invoices[key] = db.execute(
                "INSERT INTO invoices (customer_cuit, customer_name, invoice_number, reference, issue_date, due_date,"
                " amount, currency, open_amount) VALUES (%s, 'Cliente Sintético SA', %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (who[spec.get("customer", "customer")], f"{run}-{key}",
                 f"{run}-{spec['ref']}" if spec.get("ref") else None, today - timedelta(days=10),
                 today + timedelta(days=20), Decimal(spec["amount"]), spec.get("currency", "ARS"), Decimal(spec["amount"])),
            ).fetchone()["id"]
    for cert in case.get("certificates", []):
        db.execute(
            "INSERT INTO withholding_certificates (customer_cuit, certificate_number, tax_type, amount, currency, issue_date,"
            " invoice_id) VALUES (%s, %s, 'IIBB (sintético)', %s, 'ARS', %s, %s)",
            (who["customer"], f"CERT-{run}-{cert['invoice']}", Decimal(cert["amount"]), today, invoices[cert["invoice"]]))
    for spec in case.get("payers", []):
        payer, _, customer = spec.partition("@")
        db.execute("INSERT INTO customer_payers (customer_cuit, payer_cuit, payer_name) VALUES (%s, %s, 'Tercero Sintético')",
                   (who[customer or "customer"], who[payer]))
    p = case["payment"]
    common = {"reference": f"{run}-{p['ref']}" if p.get("ref") else None, "coelsa": f"CO{run}",
              "payer_cuit": who[p.get("payer", "customer")], "currency": p.get("currency", "ARS")}
    if twin := case.get("twin"):
        insert_payment(db, run, twin["origin"], amount=twin.get("amount", p["amount"]), status=twin["status"], **common)
    operation_at = datetime.now(timezone.utc) - timedelta(days=p.get("days_ago", 0))
    payment_id = insert_payment(db, run, p.get("origin", "api_verified"), amount=p["amount"], fee=p.get("fee", "0.00"),
                                operation_at=operation_at, **common)
    return payment_id, invoices


def open_amounts(db, invoices: dict) -> dict:
    rows = db.execute("SELECT id, open_amount FROM invoices WHERE id = ANY(%s)", (list(invoices.values()),)).fetchall()
    by_id = {r["id"]: r["open_amount"] for r in rows}
    return {key: by_id[i] for key, i in invoices.items()}


def assert_audited(db, payment_id: int) -> None:
    """Cada transición queda en audit_log: el último to_status coincide con el estado actual."""
    status = db.execute("SELECT status FROM payments WHERE id = %s", (payment_id,)).fetchone()["status"]
    last = db.execute("SELECT to_status FROM audit_log WHERE entity_type = 'payment' AND entity_id = %s"
                      " AND to_status IS NOT NULL ORDER BY id DESC LIMIT 1", (payment_id,)).fetchone()
    assert last and last["to_status"] == status


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_golden(db, run, case):
    payment_id, invoices = build(db, case, run)
    result = engine.reconcile_payment(db, payment_id)
    expect = case["expect"]

    assert (result["status"], result["rule"]) == (expect["status"], expect["rule"]), case["description"]
    if "score" in expect:
        assert result["score"] == Decimal(expect["score"])
    if "credit" in expect:
        assert result["credit"] == Decimal(expect["credit"])
    for key, amount in expect.get("open", {}).items():
        assert open_amounts(db, invoices)[key] == Decimal(amount), key

    rec = db.execute("SELECT * FROM reconciliations WHERE id = %s", (result["reconciliation_id"],)).fetchone()
    assert rec["rule"] == expect["rule"] and rec["evidence"]["payment"]  # explicable: guarda los datos usados
    if "proposal_total" in expect:
        total = sum(Decimal(a["applied"]) for a in rec["evidence"]["proposal"]["allocations"])
        assert total == Decimal(expect["proposal_total"])
    if "status_if_accredited" in expect:
        assert rec["evidence"]["status_if_accredited"] == expect["status_if_accredited"]
        assert rec["matched_amount"] == 0
    if expect.get("certificates_linked"):
        assert db.execute("SELECT count(*) AS n FROM withholding_certificates WHERE payment_id = %s",
                          (payment_id,)).fetchone()["n"] == 1

    items = db.execute("SELECT coalesce(sum(applied_amount), 0) AS s FROM reconciliation_items WHERE reconciliation_id = %s",
                       (rec["id"],)).fetchone()["s"]
    assert items == (rec["matched_amount"] if result["status"] in engine.APPLIED else 0)
    reasons = [r["reason_code"] for r in db.execute(
        "SELECT reason_code FROM exceptions WHERE payment_id = %s AND resolved_at IS NULL", (payment_id,))]
    expected = ([expect["rule"]] if result["status"] in EXCEPTION_STATUSES else []) + (
        [expect["exception"]] if "exception" in expect else [])
    assert sorted(reasons) == sorted(expected)
    assert_audited(db, payment_id)

    # Idempotencia: volver a correr el motor sobre el mismo pago no decide de nuevo.
    assert engine.reconcile_payment(db, payment_id) is None
    assert db.execute("SELECT count(*) AS n FROM reconciliations WHERE payment_id = %s", (payment_id,)).fetchone()["n"] == 1


def case(case_id: str) -> dict:
    return next(c for c in CASES if c["id"] == case_id)


# --- Aprobación humana y reversión ---------------------------------------------------

def test_aprobar_propuesta_fifo(db, run):
    payment_id, invoices = build(db, case("sin_combinacion_exacta"), run)
    rec = engine.reconcile_payment(db, payment_id)
    result = engine.approve(db, rec["reconciliation_id"], "operador-demo")
    assert result["status"] == "MANUAL_MATCHED"
    assert open_amounts(db, invoices) == {"A": Decimal("400.00"), "B": Decimal("300.00")}
    assert db.execute("SELECT count(*) AS n FROM exceptions WHERE payment_id = %s AND resolved_at IS NULL",
                      (payment_id,)).fetchone()["n"] == 0
    assert_audited(db, payment_id)
    with pytest.raises(engine.Conflict, match="ya no está pendiente"):
        engine.approve(db, rec["reconciliation_id"], "operador-demo")


def test_aprobar_con_imputacion_manual(db, run):
    payment_id, invoices = build(db, case("sin_combinacion_exacta"), run)
    rec = engine.reconcile_payment(db, payment_id)["reconciliation_id"]
    with pytest.raises(engine.Conflict, match="superan el monto"):
        engine.approve(db, rec, "op", [{"invoice_id": invoices["B"], "applied": Decimal("100.01")}])
    with pytest.raises(engine.Conflict, match="repiten facturas"):
        engine.approve(db, rec, "op", [{"invoice_id": invoices["B"], "applied": Decimal("50.00")}] * 2)
    with pytest.raises(engine.Conflict, match="no existe"):
        engine.approve(db, rec, "op", [{"invoice_id": 0, "applied": Decimal("1.00")}])
    result = engine.approve(db, rec, "op", [{"invoice_id": invoices["B"], "applied": Decimal("60.00")}])
    assert result["credit"] == Decimal("40.00")
    assert open_amounts(db, invoices)["B"] == Decimal("240.00")


def test_aprobar_sin_propuesta(db, run):
    payment_id, _ = build(db, case("sin_cliente"), run)
    rec = engine.reconcile_payment(db, payment_id)["reconciliation_id"]
    with pytest.raises(engine.Conflict, match="No hay una propuesta"):
        engine.approve(db, rec, "op")


def test_comprobante_no_se_aprueba(db, run):
    c = {**case("sin_cliente"), "payment": {**case("sin_cliente")["payment"], "origin": "receipt_only"}}
    payment_id, invoices = build(db, c, run)
    rec = engine.reconcile_payment(db, payment_id)
    assert rec["status"] == "MANUAL_REVIEW"
    with pytest.raises(engine.Conflict, match="todavía no se acreditó"):
        engine.approve(db, rec["reconciliation_id"], "op", [{"invoice_id": invoices["A"], "applied": Decimal("123.45")}])


def test_acreditacion_posterior_marca_el_comprobante(db, run):
    """El comprobante avisó primero; cuando entra el pago verificado, el aviso queda DUPLICATE y el verificado imputa."""
    c = case("comprobante_sin_acreditacion")
    receipt_payment, invoices = build(db, c, run)
    assert engine.reconcile_payment(db, receipt_payment)["status"] == "PENDING_ACCREDITATION"
    who = people(run)
    verified = insert_payment(db, run, "api_verified", amount="1000.00", reference=f"{run}-A", payer_cuit=who["customer"],
                              coelsa=f"CO{run}")
    assert engine.reconcile_payment(db, verified)["status"] == "AUTO_MATCHED"
    row = db.execute("SELECT status, accreditation_payment_id FROM payments WHERE id = %s", (receipt_payment,)).fetchone()
    assert row == {"status": "DUPLICATE", "accreditation_payment_id": verified}
    assert open_amounts(db, invoices)["A"] == 0  # imputado una sola vez
    assert_audited(db, receipt_payment)


def test_acreditacion_con_monto_distinto_avisa(db, run):
    """Comprobante primero ($1.000, PENDING); la acreditación trae $1.000,50: imputa lo verificado y avisa la diferencia."""
    receipt_payment, invoices = build(db, case("comprobante_sin_acreditacion"), run)
    engine.reconcile_payment(db, receipt_payment)
    verified = insert_payment(db, run, "api_verified", amount="1000.50", reference=f"{run}-A",
                              payer_cuit=people(run)["customer"], coelsa=f"CO{run}")
    result = engine.reconcile_payment(db, verified)
    assert (result["status"], result["rule"], result["credit"]) == ("AUTO_MATCHED", "rounding_tolerance", Decimal("0.50"))
    exc = db.execute("SELECT status, detail FROM exceptions WHERE payment_id = %s AND reason_code = 'receipt_amount_mismatch'",
                     (receipt_payment,)).fetchone()
    assert exc["status"] == "OBSERVED"
    assert (exc["detail"]["receipt_amount"], exc["detail"]["verified_amount"]) == ("1000.00", "1000.50")


def test_reversion_restaura_saldo_y_certificado(db, run):
    payment_id, invoices = build(db, case("retencion_con_certificado"), run)
    rec = engine.reconcile_payment(db, payment_id)["reconciliation_id"]
    result = engine.reverse(db, rec, "operador-demo", "imputación equivocada")
    assert result["status"] == "REVERSED"
    assert open_amounts(db, invoices)["A"] == Decimal("1000.00")  # vuelve también lo cerrado por la retención
    assert db.execute("SELECT payment_id FROM withholding_certificates WHERE invoice_id = %s",
                      (invoices["A"],)).fetchone()["payment_id"] is None
    net = db.execute("SELECT sum(i.applied_amount) AS s FROM reconciliation_items i JOIN reconciliations r"
                     " ON r.id = i.reconciliation_id WHERE r.payment_id = %s", (payment_id,)).fetchone()["s"]
    assert net == 0  # asiento original + compensatorio
    assert db.execute("SELECT count(*) AS n FROM reconciliations WHERE payment_id = %s", (payment_id,)).fetchone()["n"] == 2
    assert_audited(db, payment_id)
    with pytest.raises(engine.Conflict, match="ya se revirtió"):
        engine.reverse(db, rec, "operador-demo", "otra vez")
    with pytest.raises(engine.Conflict, match="Solo se revierte"):
        engine.reverse(db, result["reconciliation_id"], "operador-demo", "revertir la reversión")


def test_reversion_inexistente(db):
    with pytest.raises(LookupError):
        engine.reverse(db, 0, "op", "x")
    with pytest.raises(LookupError):
        engine.approve(db, 0, "op")
