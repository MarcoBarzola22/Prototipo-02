"""Pantalla de demo, endpoints de lectura y simulador de laboratorio (HTTP real)."""

from app.simulator import run_scenario
from conftest import API_URL, LAB_LABEL, SECRET, TOKEN

EXPECTED = {
    "exacto_1_1": "AUTO_MATCHED", "uno_a_n": "AUTO_MATCHED", "redondeo": "AUTO_MATCHED", "parcial": "PARTIAL_MATCH",
    "retencion": "AUTO_MATCHED", "pagador_autorizado": "AUTO_MATCHED", "sin_cliente": "MANUAL_REVIEW",
    "comprobante_pendiente": "PENDING_ACCREDITATION", "comprobante_acreditado": "DUPLICATE",
    "comprobante_monto_distinto": "DUPLICATE", "acreditacion_c3": "AUTO_MATCHED", "acreditacion_c4": "AUTO_MATCHED",
}


def test_pantalla_de_demo_lleva_la_etiqueta(api):
    r = api.http.get("/demo/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert LAB_LABEL in r.text
    for asset in ("demo.js", "demo.css", "logo-gepi-white.svg", "fonts/martian-mono-latin.woff2"):
        assert api.http.get(f"/demo/{asset}").status_code == 200, asset


def test_endpoints_de_lectura(api):
    for path in ("/summary", "/payments?limit=5", "/invoices?limit=5"):
        assert api.call("GET", path, headers={"Authorization": "Bearer malo"})[0] == 401
        status, body = api.call("GET", path)
        assert status == 200 and body["label"] == LAB_LABEL
    summary = api.call("GET", "/summary")[1]
    assert all(isinstance(row["amount"], str) for row in summary["payments_by_status"])
    assert summary["messages"]["PENDING_ACCREDITATION"] == "Este pago todavía no se acreditó."
    payments = api.call("GET", "/payments?status=AUTO_MATCHED&limit=3")[1]["items"]
    assert all(p["status"] == "AUTO_MATCHED" and isinstance(p["amount"], str) for p in payments)


def test_simulador_deja_cada_caso_en_su_estado(api):
    result = run_scenario(API_URL, TOKEN, SECRET)
    assert result["statuses"] == EXPECTED
    assert result["receipt_flagged"] == "FLAGGED_SUSPICIOUS" and result["resend"] == "DUPLICATE"
    mismatch = [e for e in api.call("GET", "/exceptions")[1]["items"]
                if e["payment_id"] == result["cases"]["comprobante_monto_distinto"]]
    assert [e["reason_code"] for e in mismatch] == ["receipt_amount_mismatch"]


def test_escenario_desde_la_pantalla_respeta_demo_mode(api):
    status, body = api.call("POST", "/simulator/scenario")
    if api.call("GET", "/summary")[1]["demo_mode"]:
        assert status == 200 and body["statuses"] == EXPECTED
    else:
        assert status == 404
