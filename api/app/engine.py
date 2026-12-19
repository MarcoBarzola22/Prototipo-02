"""Motor rules-first. Orden fijo (AGENTS.md); cada paso puede cortar la cascada. Determinista, sin IA.

1. Idempotencia / duplicados  2. Integridad  3. Exacto 1:1  4. Tolerancia  5. Retenciones / comisiones
6. 1:N / N:1 acotado  7. Pagadores autorizados o cola manual.

Cada decisión queda en `reconciliations` con regla, score y datos usados. Solo AUTO_MATCHED,
MANUAL_MATCHED y PARTIAL_MATCH imputan (items + saldo de facturas). Un `receipt_only` nunca imputa:
queda en PENDING_ACCREDITATION con la propuesta guardada.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from itertools import combinations

import psycopg

from app import settings
from app.db import add_exception, audit, jsonb, lock_key, set_status
from app.validators import identifier_errors

APPLIED = frozenset({"AUTO_MATCHED", "MANUAL_MATCHED", "PARTIAL_MATCH"})
EXCEPTION_STATUSES = frozenset({"OBSERVED", "MANUAL_REVIEW", "FLAGGED_SUSPICIOUS"})
ZERO = Decimal("0.00")


class Conflict(Exception):
    """La operación no corresponde al estado actual (se responde 409)."""


@dataclass
class Decision:
    status: str
    rule: str
    score: Decimal = ZERO
    evidence: dict = field(default_factory=dict)
    allocations: list[dict] = field(default_factory=list)  # {invoice_id, invoice_number, applied, closed_extra, ...}
    credit: Decimal = ZERO  # saldo a favor del cliente
    certificate_ids: list[int] = field(default_factory=list)


def _alloc(invoice: dict, applied: Decimal, closed_extra: Decimal = ZERO) -> dict:
    """closed_extra: lo que cierra la factura sin salir del pago (redondeo, retención, comisión)."""
    return {"invoice_id": invoice["id"], "invoice_number": invoice["invoice_number"], "applied": applied,
            "closed_extra": closed_extra, "issue_date": invoice["issue_date"], "due_date": invoice["due_date"]}


def _fifo(invoices: list[dict], amount: Decimal) -> tuple[list[dict], Decimal]:
    """Sugerencia para revisión humana: imputa por vencimiento; el excedente queda como saldo a favor."""
    allocations, left = [], amount
    for inv in invoices:
        if left <= 0:
            break
        applied = min(left, inv["open_amount"])
        allocations.append(_alloc(inv, applied))
        left -= applied
    return allocations, left


def _exact_subsets(invoices: list[dict], amount: Decimal) -> list[tuple[dict, ...]]:
    """Combinaciones de menor tamaño que suman exacto. Hasta 2: con 2 ya es ambiguo."""
    for size in range(1, len(invoices) + 1):
        found = []
        for combo in combinations(invoices, size):
            if sum((i["open_amount"] for i in combo), ZERO) == amount:
                found.append(combo)
                if len(found) == 2:
                    return found
        if found:
            return found
    return []


def _score(p: dict, allocations: list[dict], amount_ok: bool, strong_id: bool, payer_ok: bool) -> tuple[Decimal, dict]:
    in_window = False
    if p["operation_at"] and allocations:
        op_date = p["operation_at"].astimezone(settings.AR_TZ).date()
        start = min(a["issue_date"] for a in allocations)
        end = max(a["due_date"] or a["issue_date"] for a in allocations) + timedelta(days=settings.TIME_WINDOW_DAYS)
        in_window = start <= op_date <= end
    w = settings.SCORE_WEIGHTS
    parts = {"amount": w["amount"] if amount_ok else 0, "strong_id": w["strong_id"] if strong_id else 0,
             "payer_id": w["payer_id"] if payer_ok else 0, "time_window": w["time_window"] if in_window else 0}
    return Decimal(sum(parts.values())), parts


def _conclude(p: dict, ctx: dict, rule: str, allocations: list[dict], *, amount_ok: bool, strong_id: bool,
              payer_ok: bool, credit: Decimal = ZERO, certificate_ids: list[int] | None = None,
              extra: dict | None = None) -> Decision:
    score, breakdown = _score(p, allocations, amount_ok, strong_id, payer_ok)
    if not amount_ok:
        status = "PARTIAL_MATCH"
    elif score >= settings.AUTO_MATCH_MIN_SCORE:
        status = "AUTO_MATCHED"
    else:
        status = "MANUAL_REVIEW"
    evidence = {**ctx, **(extra or {}), "score_breakdown": breakdown}
    # Gate de fuente: un comprobante es un aviso, nunca prueba de cobro.
    if status in APPLIED and p["origin_type"] != "api_verified":
        evidence["status_if_accredited"] = status
        status = "PENDING_ACCREDITATION"
    if ctx.get("customer_via") == "authorized_payer":
        rule = f"authorized_payer/{rule}"
    return Decision(status, rule, score, evidence, allocations, credit, certificate_ids or [])


def _flag_amount_mismatch(conn: psycopg.Connection, receipt: dict, verified: dict) -> None:
    """El comprobante no imputa: se usa el monto verificado. Si difieren (OCR mal leído, comprobante alterado
    o pago distinto al avisado), queda una excepción OBSERVED para que lo mire una persona."""
    if (receipt["amount"], receipt["currency"]) != (verified["amount"], verified["currency"]):
        add_exception(conn, "OBSERVED", "receipt_amount_mismatch",
                      {"receipt_amount": receipt["amount"], "receipt_currency": receipt["currency"],
                       "verified_amount": verified["amount"], "verified_currency": verified["currency"],
                       "verified_payment_id": verified["id"]}, payment_id=receipt["id"])


def reconcile_payment(conn: psycopg.Connection, payment_id: int, actor: str = "engine") -> dict | None:
    p = conn.execute("SELECT * FROM payments WHERE id = %s FOR UPDATE", (payment_id,)).fetchone()
    if p is None or p["status"] != "VALIDATED":  # 1. ya decidido: corte inmediato
        return None
    return _record(conn, p, _decide(conn, p), actor)


def _decide(conn: psycopg.Connection, p: dict) -> Decision:
    base = {"payment": {k: p[k] for k in ("origin_type", "amount", "fee_amount", "currency", "reference",
                                          "coelsa_id", "external_payment_id", "payer_cuit", "payer_cbu", "operation_at")}}

    # 1. Duplicados: la misma operación (COELSA ID / payment_id) ya entró por la otra vía.
    twins = conn.execute(
        "SELECT id, origin_type, status, amount, currency FROM payments WHERE id <> %s AND origin_type <> %s"
        " AND (coelsa_id = %s OR external_payment_id = %s) ORDER BY id FOR UPDATE",
        (p["id"], p["origin_type"], p["coelsa_id"], p["external_payment_id"]),
    ).fetchall()
    if p["origin_type"] == "receipt_only" and twins:
        conn.execute("UPDATE payments SET accreditation_payment_id = %s WHERE id = %s", (twins[0]["id"], p["id"]))
        _flag_amount_mismatch(conn, receipt=p, verified=twins[0])
        return Decision("DUPLICATE", "duplicate_of_verified_payment", Decimal(100),
                        {**base, "verified_payment_id": twins[0]["id"]})
    for twin in twins:  # p es api_verified: el comprobante que avisó antes queda como aviso duplicado
        if twin["status"] in ("VALIDATED", "PENDING_ACCREDITATION"):
            conn.execute("UPDATE payments SET accreditation_payment_id = %s WHERE id = %s", (p["id"], twin["id"]))
            set_status(conn, "payment", twin["id"], "DUPLICATE", "engine", {"verified_payment_id": p["id"]})
            _flag_amount_mismatch(conn, receipt=twin, verified=p)

    # 2. Integridad (moneda y monto > 0 ya los garantizan el modelo y la base).
    if errors := identifier_errors(p["payer_cuit"], p["payer_cbu"]):
        return Decision("FLAGGED_SUSPICIOUS", "integrity_identifier", ZERO, {**base, "errors": errors})
    now = datetime.now(timezone.utc)
    if p["operation_at"] and not (now - timedelta(days=settings.MAX_PAYMENT_AGE_DAYS)
                                  <= p["operation_at"] <= now + timedelta(days=1)):
        return Decision("OBSERVED", "integrity_date", ZERO, {**base, "error": "Fecha de operación fuera de rango"})

    # Cliente: por referencia de factura, por CUIT del pagador o (paso 7) por pagador autorizado.
    ref = p["reference"]
    ref_hits = conn.execute(
        "SELECT id, customer_cuit FROM invoices WHERE currency = %s AND open_amount > 0"
        " AND (reference = %s OR invoice_number = %s)", (p["currency"], ref, ref)).fetchall() if ref else []
    if len(ref_hits) > 1:
        return Decision("MANUAL_REVIEW", "ambiguous_reference", ZERO, {**base, "invoice_ids": [r["id"] for r in ref_hits]})
    authorized = [r["customer_cuit"] for r in conn.execute(
        "SELECT DISTINCT customer_cuit FROM customer_payers WHERE payer_cuit = %s OR payer_cbu = %s",
        (p["payer_cuit"], p["payer_cbu"])).fetchall()]
    if ref_hits:
        customer, via = ref_hits[0]["customer_cuit"], "reference"
    elif p["payer_cuit"] and conn.execute(
            "SELECT 1 FROM invoices WHERE customer_cuit = %s AND currency = %s AND open_amount > 0 LIMIT 1",
            (p["payer_cuit"], p["currency"])).fetchone():
        customer, via = p["payer_cuit"], "payer_cuit"
    elif len(authorized) == 1:
        customer, via = authorized[0], "authorized_payer"
    elif authorized:
        return Decision("MANUAL_REVIEW", "ambiguous_authorized_payer", ZERO, {**base, "customers": authorized})
    else:
        return Decision("MANUAL_REVIEW", "no_customer", ZERO, base)

    # Serializa las imputaciones del cliente; las filas se bloquean siempre por id (sin deadlocks).
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (lock_key(f"customer:{customer}"),))
    open_invoices = conn.execute(
        "SELECT * FROM invoices WHERE customer_cuit = %s AND currency = %s AND open_amount > 0 ORDER BY id FOR UPDATE",
        (customer, p["currency"])).fetchall()
    open_invoices.sort(key=lambda i: (i["due_date"] or date.max, i["issue_date"], i["id"]))
    inv = next((i for i in open_invoices if ref_hits and i["id"] == ref_hits[0]["id"]), None)
    payer_ok = p["payer_cuit"] == customer or customer in authorized
    ctx = {**base, "customer_cuit": customer, "customer_via": via,
           "open_invoice_ids": [i["id"] for i in open_invoices], "tolerance": settings.TOLERANCE[p["currency"]]}
    amount, tol = p["amount"], settings.TOLERANCE[p["currency"]]

    if inv:
        diff = inv["open_amount"] - amount  # > 0: pagó de menos
        # 3. Exacto 1:1
        if diff == 0:
            return _conclude(p, ctx, "exact_1_1", [_alloc(inv, amount)], amount_ok=True, strong_id=True, payer_ok=payer_ok)
        # 4. Tolerancia de redondeo
        if abs(diff) <= tol:
            return _conclude(p, ctx, "rounding_tolerance", [_alloc(inv, min(amount, inv["open_amount"]), max(diff, ZERO))],
                             amount_ok=True, strong_id=True, payer_ok=payer_ok, credit=max(-diff, ZERO),
                             extra={"rounding_difference": diff})
        # 5. Retenciones / comisiones
        certs = conn.execute(
            "SELECT id, amount FROM withholding_certificates WHERE invoice_id = %s AND currency = %s"
            " AND payment_id IS NULL ORDER BY id FOR UPDATE", (inv["id"], p["currency"])).fetchall()
        certs_total = sum((c["amount"] for c in certs), ZERO)
        explained = amount + p["fee_amount"] + certs_total
        if diff > 0 and explained != amount and abs(inv["open_amount"] - explained) <= tol:
            return _conclude(p, ctx, "withholding_or_fee", [_alloc(inv, amount, diff)], amount_ok=True, strong_id=True,
                             payer_ok=payer_ok, certificate_ids=[c["id"] for c in certs],
                             extra={"fee_amount": p["fee_amount"], "certificates_total": certs_total})

    # 6. 1:N acotado por cliente
    if len(open_invoices) > settings.MAX_OPEN_INVOICES:
        allocations, credit = _fifo(open_invoices, amount)
        return Decision("MANUAL_REVIEW", "one_to_many_over_limit", ZERO,
                        {**ctx, "limit": settings.MAX_OPEN_INVOICES}, allocations, credit)
    matches = _exact_subsets(open_invoices, amount)
    if len(matches) == 1:
        allocations = [_alloc(i, i["open_amount"]) for i in matches[0]]
        return _conclude(p, ctx, "one_to_one_amount" if len(allocations) == 1 else "one_to_many", allocations,
                         amount_ok=True, strong_id=inv is not None and inv in matches[0], payer_ok=payer_ok)
    if matches:
        return Decision("MANUAL_REVIEW", "ambiguous_combination", ZERO,
                        {**ctx, "candidates": [[i["id"] for i in m] for m in matches]})
    if inv:  # N:1: pago parcial de la factura referenciada (o con excedente como saldo a favor)
        applied = min(amount, inv["open_amount"])
        return _conclude(p, ctx, "partial_reference", [_alloc(inv, applied)], amount_ok=False, strong_id=True,
                         payer_ok=payer_ok, credit=amount - applied)

    # 7. Sin regla que cierre: cola manual con sugerencia FIFO
    allocations, credit = _fifo(open_invoices, amount)
    return Decision("MANUAL_REVIEW", "no_match", ZERO, ctx, allocations, credit)


def _record(conn: psycopg.Connection, p: dict, d: Decision, actor: str) -> dict:
    applied = d.status in APPLIED
    total = sum((a["applied"] for a in d.allocations), ZERO)
    evidence = {**d.evidence, "proposal": {"allocations": d.allocations, "credit": d.credit,
                                           "certificate_ids": d.certificate_ids}}
    rec_id = conn.execute(
        "INSERT INTO reconciliations (payment_id, status, rule, score, evidence, matched_amount, currency, actor)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (p["id"], d.status, d.rule, d.score, jsonb(evidence), total if applied else ZERO, p["currency"], actor),
    ).fetchone()["id"]
    audit(conn, "reconciliation", rec_id, "decision", actor, to_status=d.status,
          data={"payment_id": p["id"], "rule": d.rule, "score": d.score})
    if applied:
        for a in d.allocations:
            conn.execute("INSERT INTO reconciliation_items (reconciliation_id, invoice_id, applied_amount) VALUES (%s, %s, %s)",
                         (rec_id, a["invoice_id"], a["applied"]))
            conn.execute("UPDATE invoices SET open_amount = open_amount - %s WHERE id = %s",
                         (a["applied"] + a["closed_extra"], a["invoice_id"]))
        if d.certificate_ids:
            conn.execute("UPDATE withholding_certificates SET payment_id = %s WHERE id = ANY(%s)", (p["id"], d.certificate_ids))
        conn.execute("UPDATE payments SET unapplied_amount = %s WHERE id = %s", (d.credit, p["id"]))
    set_status(conn, "payment", p["id"], d.status, actor, {"reconciliation_id": rec_id, "rule": d.rule})
    if d.status in EXCEPTION_STATUSES:
        add_exception(conn, d.status, d.rule, {"reconciliation_id": rec_id}, payment_id=p["id"])
    return {"payment_id": p["id"], "reconciliation_id": rec_id, "status": d.status, "rule": d.rule,
            "score": d.score, "credit": d.credit}


def approve(conn: psycopg.Connection, reconciliation_id: int, actor: str,
            allocations: list[dict] | None = None) -> dict:
    """Aprobación humana: aplica la propuesta del motor o las imputaciones que indique la persona."""
    r = conn.execute("SELECT * FROM reconciliations WHERE id = %s", (reconciliation_id,)).fetchone()
    if r is None:
        raise LookupError("No existe esa conciliación.")
    p = conn.execute("SELECT * FROM payments WHERE id = %s FOR UPDATE", (r["payment_id"],)).fetchone()
    latest = conn.execute("SELECT max(id) AS id FROM reconciliations WHERE payment_id = %s", (p["id"],)).fetchone()["id"]
    if p["status"] != "MANUAL_REVIEW" or latest != r["id"]:
        raise Conflict("Esta decisión ya no está pendiente de revisión.")
    if p["origin_type"] != "api_verified":
        raise Conflict("Este pago todavía no se acreditó.")
    proposal = r["evidence"].get("proposal", {})
    if allocations is None:
        allocations = [{"invoice_id": a["invoice_id"], "applied": Decimal(a["applied"]),
                        "closed_extra": Decimal(a["closed_extra"])} for a in proposal.get("allocations", [])]
        certificate_ids = proposal.get("certificate_ids", [])
    else:
        allocations = [{**a, "closed_extra": ZERO} for a in allocations]
        certificate_ids = []
    if not allocations:
        raise Conflict("No hay una propuesta para aprobar: indicá a qué facturas va el pago.")

    ids = sorted({a["invoice_id"] for a in allocations})
    invoices = {i["id"]: i for i in conn.execute(
        "SELECT * FROM invoices WHERE id = ANY(%s) ORDER BY id FOR UPDATE", (ids,)).fetchall()}
    for a in allocations:
        inv = invoices.get(a["invoice_id"])
        if inv is None or inv["currency"] != p["currency"]:
            raise Conflict(f"La factura {a['invoice_id']} no existe o está en otra moneda.")
        if a["applied"] + a["closed_extra"] > inv["open_amount"]:
            raise Conflict(f"La factura {inv['invoice_number']} ya no tiene ese saldo abierto.")
    total = sum((a["applied"] for a in allocations), ZERO)
    if len(ids) != len(allocations) or total > p["amount"]:
        raise Conflict("Las imputaciones repiten facturas o superan el monto del pago.")

    d = Decision("MANUAL_MATCHED", "manual_approval", r["score"], {"approved_from": r["id"]},
                 [_alloc(invoices[a["invoice_id"]], a["applied"], a["closed_extra"]) for a in allocations],
                 p["amount"] - total, certificate_ids)
    result = _record(conn, p, d, actor)
    conn.execute("UPDATE exceptions SET resolved_at = now(), resolved_by = %s WHERE payment_id = %s AND resolved_at IS NULL",
                 (actor, p["id"]))
    return result


def reverse(conn: psycopg.Connection, reconciliation_id: int, actor: str, reason: str) -> dict:
    """Asiento compensatorio REVERSED: nada se borra."""
    r = conn.execute("SELECT * FROM reconciliations WHERE id = %s FOR UPDATE", (reconciliation_id,)).fetchone()
    if r is None:
        raise LookupError("No existe esa conciliación.")
    if r["status"] not in APPLIED:
        raise Conflict("Solo se revierte una conciliación que imputó el pago.")
    if conn.execute("SELECT 1 FROM reconciliations WHERE reverses_id = %s", (r["id"],)).fetchone():
        raise Conflict("Esta conciliación ya se revirtió.")
    p = conn.execute("SELECT * FROM payments WHERE id = %s FOR UPDATE", (r["payment_id"],)).fetchone()
    proposal = r["evidence"].get("proposal", {})
    extras = {a["invoice_id"]: Decimal(a["closed_extra"]) for a in proposal.get("allocations", [])}
    items = conn.execute("SELECT * FROM reconciliation_items WHERE reconciliation_id = %s ORDER BY invoice_id",
                         (r["id"],)).fetchall()
    conn.execute("SELECT id FROM invoices WHERE id = ANY(%s) ORDER BY id FOR UPDATE", ([i["invoice_id"] for i in items],))

    rev_id = conn.execute(
        "INSERT INTO reconciliations (payment_id, status, rule, score, evidence, matched_amount, currency, reverses_id, actor)"
        " VALUES (%s, 'REVERSED', 'reversal', %s, %s, %s, %s, %s, %s) RETURNING id",
        (p["id"], r["score"], jsonb({"reason": reason, "reversed_reconciliation_id": r["id"]}),
         -r["matched_amount"], r["currency"], r["id"], actor),
    ).fetchone()["id"]
    for item in items:
        conn.execute("INSERT INTO reconciliation_items (reconciliation_id, invoice_id, applied_amount) VALUES (%s, %s, %s)",
                     (rev_id, item["invoice_id"], -item["applied_amount"]))
        conn.execute("UPDATE invoices SET open_amount = open_amount + %s WHERE id = %s",
                     (item["applied_amount"] + extras.get(item["invoice_id"], ZERO), item["invoice_id"]))
    if proposal.get("certificate_ids"):
        conn.execute("UPDATE withholding_certificates SET payment_id = NULL WHERE id = ANY(%s) AND payment_id = %s",
                     (proposal["certificate_ids"], p["id"]))
    conn.execute("UPDATE payments SET unapplied_amount = 0 WHERE id = %s", (p["id"],))
    audit(conn, "reconciliation", r["id"], "reversed", actor, r["status"], "REVERSED",
          {"reversal_id": rev_id, "reason": reason})
    set_status(conn, "payment", p["id"], "REVERSED", actor, {"reversal_id": rev_id, "reason": reason})
    return {"payment_id": p["id"], "reconciliation_id": rev_id, "status": "REVERSED", "reversed": r["id"]}
