"""Webhooks, facturas, auth y concurrencia contra la API levantada (HTTP real)."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

from conftest import AR, LAB_LABEL, SECRET, cuit
from app.security import sign


def event(run: str, n: int, amount: str = "1000.00", **kw) -> dict:
    return {"event_id": f"evt-{run}-{n}", "payment_id": f"pay-{run}-{n}", "status": "approved", "amount": amount,
            "currency": "ARS", "operation_at": datetime.now(AR).isoformat(), "payer": {"cuit": cuit("30", int(run))}, **kw}


def invoice(run: str, n: int, amount: str, ref: str | None = None) -> dict:
    today = date.today().isoformat()
    return {"customer_cuit": cuit("30", int(run)), "customer_name": "Cliente Sintético SA", "invoice_number": f"{run}-{n}",
            "reference": ref, "issue_date": today, "due_date": today, "amount": amount, "currency": "ARS"}


def test_etiqueta_de_laboratorio(api):
    status, body = api.call("GET", "/")
    assert status == 200 and body["label"] == LAB_LABEL
    status, body = api.call("GET", "/exceptions")
    assert body["label"] == LAB_LABEL


def test_token_interno(api):
    for headers in ({"Authorization": "Bearer malo"}, {"Authorization": ""}):
        assert api.call("GET", "/exceptions", headers=headers)[0] == 401


def test_flujo_webhook_a_auto_matched(api, run):
    status, body = api.call("POST", "/invoices/import", json=[invoice(run, 1, "1000.00", f"REF-{run}")])
    assert status == 200 and body["inserted"] == 1
    status, body = api.webhook(event(run, 1, reference=f"REF-{run}"))
    assert status == 200 and body["result"] == "accepted" and body["status"] == "VALIDATED"
    api.reconcile()
    detail = api.payment(body["payment_id"])
    assert detail["payment"]["status"] == "AUTO_MATCHED"
    assert detail["payment"]["amount"] == "1000.00"  # montos como texto, nunca float
    assert detail["reconciliations"][0]["rule"] == "exact_1_1"
    assert [a["to_status"] for a in detail["audit_log"]] == ["RECEIVED", "VALIDATED", "AUTO_MATCHED"]


def test_reenvio_devuelve_resultado_existente(api, run):
    first = api.webhook(event(run, 1))[1]
    status, again = api.webhook(event(run, 1))
    assert status == 200 and again["result"] == "DUPLICATE" and again["payment_id"] == first["payment_id"]


def test_mismo_payment_id_con_otro_evento(api, run):
    api.webhook(event(run, 1))
    status, body = api.webhook({**event(run, 1), "event_id": f"evt-{run}-otro"})
    assert body["result"] == "DUPLICATE" and "payment_id" not in body


def test_estado_no_aprobado_se_ignora(api, run):
    status, body = api.webhook(event(run, 1, status="pending"))
    assert body["result"] == "ignored"


def test_firma_invalida_y_replay(api, run):
    assert api.webhook(event(run, 1), secret=b"otro-secreto")[0] == 401
    assert api.webhook(event(run, 2), ts=int(time.time()) - 3600)[0] == 401
    raw = json.dumps(event(run, 3)).encode()
    assert api.call("POST", "/webhooks/payments", content=raw)[0] == 401  # sin header
    # Cuerpo alterado después de firmar
    ts = int(time.time())
    hdr = {"X-Signature": f"ts={ts},v1={sign(SECRET, ts, raw)}"}
    assert api.call("POST", "/webhooks/payments", content=raw.replace(b"1000.00", b"9000.00"), headers=hdr)[0] == 401


def test_montos_sin_float_ni_redondeo_implicito(api, run):
    raw = json.dumps(event(run, 1)).replace('"1000.00"', "1000.005").encode()
    assert api.webhook(raw)[0] == 422
    assert api.webhook(event(run, 2, amount="-5.00"))[0] == 422
    assert api.webhook(event(run, 3, currency="EUR"))[0] == 422
    raw = json.dumps(event(run, 4)).replace('"1000.00"', "1000.10").encode()  # número JSON: se lee como Decimal
    status, body = api.webhook(raw)
    assert status == 200
    assert api.payment(body["payment_id"])["payment"]["amount"] == "1000.10"


def test_rafaga_concurrente_cero_duplicados(api, run, committed):
    raw = json.dumps(event(run, 1, amount="10.00")).encode()
    ts = int(time.time())
    hdr = {"X-Signature": f"ts={ts},v1={sign(SECRET, ts, raw)}", "Content-Type": "application/json"}
    with ThreadPoolExecutor(20) as pool:
        out = list(pool.map(lambda _: api.call("POST", "/webhooks/payments", content=raw, headers=hdr), range(20)))
    assert sum(1 for _, b in out if b["result"] == "accepted") == 1
    assert len({b["payment_id"] for _, b in out}) == 1
    assert committed.execute("SELECT count(*) AS n FROM payments WHERE external_payment_id = %s",
                             (f"pay-{run}-1",)).fetchone()["n"] == 1


def test_workers_concurrentes_no_duplican_imputaciones(api, run, committed):
    """Varios /reconcile/run en paralelo: cada pago se decide una sola vez (SKIP LOCKED + advisory lock)."""
    api.call("POST", "/invoices/import", json=[invoice(run, n, "100.00", f"R-{run}-{n}") for n in range(8)])
    ids = [api.webhook(event(run, n, amount="100.00", reference=f"R-{run}-{n}"))[1]["payment_id"] for n in range(8)]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: api.reconcile(), range(4)))
    rows = committed.execute("SELECT payment_id, count(*) AS n FROM reconciliations WHERE payment_id = ANY(%s)"
                             " GROUP BY payment_id", (ids,)).fetchall()
    assert {r["payment_id"]: r["n"] for r in rows} == {i: 1 for i in ids}
    assert committed.execute("SELECT count(*) AS n FROM invoices WHERE customer_cuit = %s AND open_amount < 0",
                             (cuit("30", int(run)),)).fetchone()["n"] == 0


def test_import_facturas_csv_todo_o_nada(api, run):
    csv_text = (Path(__file__).parent / "golden" / "invoices.csv").read_text(encoding="utf-8").replace("{run}", run)
    status, body = api.call("POST", "/invoices/import", content=csv_text.encode(), headers={"Content-Type": "text/csv"})
    assert status == 200 and body == {**body, "received": 3, "inserted": 3}
    status, body = api.call("POST", "/invoices/import", content=csv_text.encode(), headers={"Content-Type": "text/csv"})
    assert body["skipped_existing"] == 3
    bad = [invoice(run, 90, "10.00"), {**invoice(run, 91, "10.00"), "customer_cuit": "30123456780"}]
    assert api.call("POST", "/invoices/import", json=bad)[0] == 422
    assert api.call("POST", "/invoices/import", json=[invoice(run, 90, "10.00")])[1]["inserted"] == 1  # la buena no había entrado


def test_aprobacion_y_reversion_por_api(api, run):
    api.call("POST", "/invoices/import", json=[invoice(run, 1, "500.00"), invoice(run, 2, "300.00")])
    payment_id = api.webhook(event(run, 1, amount="100.00"))[1]["payment_id"]
    api.reconcile()
    exceptions = api.call("GET", "/exceptions")[1]["items"]
    mine = next(e for e in exceptions if e["payment_id"] == payment_id)
    assert mine["reason_code"] == "no_match" and mine["message"] == "Hay que revisar este pago a mano."
    status, body = api.call("POST", f"/reconciliations/{mine['reconciliation_id']}/approve", json={"actor": "operador-demo"})
    assert status == 200 and body["status"] == "MANUAL_MATCHED"
    assert all(e["payment_id"] != payment_id for e in api.call("GET", "/exceptions")[1]["items"])
    status, body = api.call("POST", f"/reconciliations/{body['reconciliation_id']}/reverse",
                            json={"actor": "operador-demo", "reason": "prueba"})
    assert status == 200 and body["status"] == "REVERSED"
    status, again = api.call("POST", f"/reconciliations/{body['reversed']}/reverse", json={"actor": "op", "reason": "x"})
    assert status == 409
    assert api.call("POST", "/reconciliations/999999999/approve", json={"actor": "op"})[0] == 404


def test_latencia_webhook_menor_a_2_segundos(api, run):
    """Context pack §6: respuesta < 2 s (MP corta a los 22 s). Envío suelto y p95 de 20 envíos concurrentes distintos."""
    started = time.perf_counter()
    status, _ = api.webhook(event(run, 0, amount="10.00"))
    single = time.perf_counter() - started
    assert status == 200 and single < 2, single

    def timed(n: int) -> float:
        t0 = time.perf_counter()
        assert api.webhook(event(run, n, amount="10.00"))[0] == 200
        return time.perf_counter() - t0

    with ThreadPoolExecutor(20) as pool:
        durations = sorted(pool.map(timed, range(1, 21)))
    p95 = durations[int(len(durations) * 0.95) - 1]
    assert p95 < 2, durations


def test_carga_de_pagadores_y_certificados(api, run):
    customer, payer = cuit("30", int(run)), cuit("20", int(run))
    api.call("POST", "/invoices/import", json=[invoice(run, 1, "1000.00", f"RET-{run}")])
    payers = [{"customer_cuit": customer, "payer_cuit": payer, "payer_name": "Tercero Sintético"}]
    assert api.call("POST", "/customer-payers", json=payers)[1]["inserted"] == 1
    assert api.call("POST", "/customer-payers", json=payers)[1]["skipped_existing"] == 1
    assert api.call("POST", "/customer-payers", json=[{"customer_cuit": customer}])[0] == 422  # sin CUIT ni CBU
    assert api.call("POST", "/customer-payers", json=[{"customer_cuit": customer, "payer_cbu": "0" * 21 + "1"}])[0] == 422

    cert = {"customer_cuit": customer, "certificate_number": f"C-{run}", "tax_type": "IIBB (sintético)", "amount": "30.00",
            "currency": "ARS", "issue_date": date.today().isoformat(), "invoice_number": f"{run}-1"}
    missing = {**cert, "certificate_number": f"C-{run}-2", "invoice_number": "no-existe"}
    assert api.call("POST", "/withholding-certificates", json=[cert, missing])[0] == 422  # todo o nada
    assert api.call("POST", "/withholding-certificates", json=[cert])[1]["inserted"] == 1
    # El certificado explica la diferencia: el pago neto cierra la factura.
    payment_id = api.webhook(event(run, 1, amount="970.00", reference=f"RET-{run}"))[1]["payment_id"]
    api.reconcile()
    detail = api.payment(payment_id)
    assert (detail["payment"]["status"], detail["reconciliations"][-1]["rule"]) == ("AUTO_MATCHED", "withholding_or_fee")
