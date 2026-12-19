"""Simulador de laboratorio: genera datos 100 % sintéticos y los manda a la API como lo haría un tercero.

Webhooks firmados con HMAC (estructura tipo Mercado Pago), comprobantes PDF y facturas, todo por HTTP.
Uso:  python -m app.simulator [--url http://127.0.0.1:8000]
"""

import argparse
import json
import os
import random
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone

from app.security import sign

AR = timezone(timedelta(hours=-3))
_CUIT_WEIGHTS = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)


# --- Generadores sintéticos (también los usan los tests) ------------------------------

def cuit(prefix: str, body: int) -> str:
    """CUIT/CUIL sintético con dígito verificador válido."""
    s = f"{prefix}{body % 10**8:08d}"
    dv = 11 - sum(int(d) * w for d, w in zip(s, _CUIT_WEIGHTS)) % 11
    dv = 0 if dv == 11 else dv
    return s + str(dv) if dv != 10 else cuit(prefix, body + 1)


def bad_cuit(valid: str) -> str:
    """Mismo CUIT con el dígito verificador cambiado."""
    return valid[:10] + str((int(valid[10]) + 1) % 10)


def cbu(entity: str = "285", branch: str = "0590", account: str = "0000000123456") -> str:
    """CBU sintético con los dos dígitos verificadores válidos (entity 000 = CVU)."""
    def m10(d: str, w: tuple[int, ...]) -> int:
        return (10 - sum(int(a) * b for a, b in zip(d, w)) % 10) % 10
    b1 = entity + branch
    b1 += str(m10(b1, (7, 1, 3, 9, 7, 1, 3)))
    return b1 + account + str(m10(account, (3, 9, 7, 1, 3, 9, 7, 1, 3, 9, 7, 1, 3)))


def pdf(lines: list[str], info: dict | None = None) -> bytes:
    """PDF mínimo con texto nativo. `info` arma el diccionario /Info (Producer, fechas)."""
    content = "BT /F1 12 Tf 50 780 Td 16 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    if info:
        objs.append("<< " + " ".join(f"/{k} ({v})" for k, v in info.items()) + " >>")
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    trailer = f"/Size {len(objs) + 1} /Root 1 0 R" + (f" /Info {len(objs)} 0 R" if info else "")
    out += f"trailer\n<< {trailer} >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def receipt_lines(amount: str, payer_cuit: str, coelsa: str, reference: str, when: datetime | None = None) -> list[str]:
    """Texto de un comprobante de transferencia sintético. amount en formato argentino ('1.234,56')."""
    when = when or datetime.now(AR)
    return ["Comprobante de transferencia", f"Fecha: {when:%d/%m/%Y %H:%M}", f"Importe: $ {amount}",
            f"CUIT/CUIL ordenante: {payer_cuit[:2]}-{payer_cuit[2:10]}-{payer_cuit[10]}",
            f"CBU origen: {cbu()}", f"ID COELSA: {coelsa}", f"Referencia: {reference}"]


# --- Cliente HTTP mínimo (stdlib) -----------------------------------------------------

class Client:
    def __init__(self, url: str, token: str, secret: bytes) -> None:
        self.url, self.token, self.secret = url.rstrip("/"), token, secret

    def call(self, method: str, path: str, body: bytes | None = None, headers: dict | None = None) -> dict:
        h = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json", **(headers or {})}
        req = urllib.request.Request(self.url + path, data=body, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return {"http_status": e.code, **json.loads(e.read() or b"{}")}

    def post_json(self, path: str, payload: object) -> dict:
        return self.call("POST", path, json.dumps(payload).encode())

    def webhook(self, event: dict) -> dict:
        raw, ts = json.dumps(event).encode(), int(time.time())
        return self.call("POST", "/webhooks/payments", raw, {"X-Signature": f"ts={ts},v1={sign(self.secret, ts, raw)}"})

    def receipt(self, data: bytes, filename: str) -> dict:
        return self.call("POST", f"/receipts/ingest?filename={filename}", data, {"Content-Type": "application/pdf"})


# --- Escenario de demo -----------------------------------------------------------------

def run_scenario(url: str, token: str, secret: bytes, seed: int | None = None) -> dict:
    """Carga un escenario completo y concilia. Devuelve {caso: payment_id} y el resultado de cada paso.

    Cada corrida usa un sufijo propio: se puede repetir sin chocar con la anterior.
    """
    run = seed if seed is not None else random.randrange(10**6)
    tag = f"{run:06d}"
    api = Client(url, token, secret)
    now = datetime.now(AR)
    today = date.today()
    andina, plata, norte = cuit("30", run * 10 + 1), cuit("30", run * 10 + 2), cuit("33", run * 10 + 3)
    tercero, desconocido = cuit("20", run * 10 + 4), cuit("27", run * 10 + 5)

    def inv(customer: str, name: str, n: str, amount: str, ref: bool = True, currency: str = "ARS") -> dict:
        return {"customer_cuit": customer, "customer_name": name, "invoice_number": f"{tag}-{n}",
                "reference": f"FAC-{tag}-{n}" if ref else None, "issue_date": (today - timedelta(days=7)).isoformat(),
                "due_date": (today + timedelta(days=23)).isoformat(), "amount": amount, "currency": currency}

    A, B, C = "Distribuidora Andina SA (sintético)", "Ferretería del Plata SRL (sintético)", "Estudio Norte SA (sintético)"
    steps: dict[str, object] = {}
    steps["facturas"] = api.post_json("/invoices/import", [
        inv(andina, A, "A1", "1000.00"), inv(andina, A, "A2", "500.00", ref=False), inv(andina, A, "A3", "250.00", ref=False),
        inv(andina, A, "A4", "2000.50"), inv(plata, B, "B1", "3000.00"), inv(plata, B, "B2", "10000.00"),
        inv(norte, C, "C1", "4500.00", ref=False), inv(norte, C, "C2", "1234.56"), inv(norte, C, "C3", "800.00"),
        inv(norte, C, "C4", "1450.00"),
    ])
    steps["certificados"] = api.post_json("/withholding-certificates", [
        {"customer_cuit": plata, "certificate_number": f"RET-{tag}-1", "tax_type": "IIBB (sintético)", "amount": "300.00",
         "currency": "ARS", "issue_date": today.isoformat(), "invoice_number": f"{tag}-B2"}])
    steps["pagadores"] = api.post_json("/customer-payers", [
        {"customer_cuit": norte, "payer_cuit": tercero, "payer_name": "Tercero Autorizado (sintético)"}])

    def event(n: str, amount: str, payer: str, ref: str | None = None, **kw) -> dict:
        return {"event_id": f"evt-{tag}-{n}", "payment_id": f"pay-{tag}-{n}", "status": "approved", "amount": amount,
                "currency": "ARS", "operation_at": now.isoformat(), "reference": ref, "payer": {"cuit": payer}, **kw}

    cases: dict[str, int | None] = {}
    webhooks = {
        "exacto_1_1": event("1", "1000.00", andina, f"FAC-{tag}-A1"),
        "uno_a_n": event("2", "750.00", andina),
        "redondeo": event("3", "2000.00", andina, f"FAC-{tag}-A4"),
        "parcial": event("4", "1800.00", plata, f"FAC-{tag}-B1"),
        "retencion": event("5", "9700.00", plata, f"FAC-{tag}-B2"),
        "pagador_autorizado": event("6", "4500.00", tercero),
        "sin_cliente": event("7", "321.00", desconocido),
    }
    for name, evt in webhooks.items():
        cases[name] = api.webhook(evt).get("payment_id")
    steps["reenvio_duplicado"] = api.webhook(webhooks["exacto_1_1"])  # mismo evento: DUPLICATE, sin pago nuevo

    receipts = {  # caso: (monto en el comprobante, factura, COELSA)
        "comprobante_pendiente": ("1.234,56", "C2", f"CO{tag}C2"),
        "comprobante_acreditado": ("800,00", "C3", f"CO{tag}C3"),
        "comprobante_monto_distinto": ("1.500,00", "C4", f"CO{tag}C4"),
    }
    for name, (amount, invoice, coelsa) in receipts.items():
        r = api.receipt(pdf(receipt_lines(amount, norte, coelsa, f"FAC-{tag}-{invoice}")), f"{name}-{tag}.pdf")
        cases[name] = r.get("payment_id")
    altered = pdf(receipt_lines("9.999,00", norte, f"CO{tag}X", f"FAC-{tag}-C1"), info={"Producer": "Adobe Photoshop 25.0"})
    steps["comprobante_alterado"] = api.receipt(altered, f"alterado-{tag}.pdf")
    steps["conciliacion_1"] = api.call("POST", "/reconcile/run?limit=500")

    # Llegan las acreditaciones verificadas de dos comprobantes (una con monto distinto al del comprobante).
    cases["acreditacion_c3"] = api.webhook(event("8", "800.00", norte, f"FAC-{tag}-C3", coelsa_id=f"CO{tag}C3")).get("payment_id")
    cases["acreditacion_c4"] = api.webhook(event("9", "1450.00", norte, f"FAC-{tag}-C4", coelsa_id=f"CO{tag}C4")).get("payment_id")
    steps["conciliacion_2"] = api.call("POST", "/reconcile/run?limit=500")

    statuses = {name: (api.call("GET", f"/payments/{pid}")["payment"]["status"] if pid else None) for name, pid in cases.items()}
    return {"run": tag, "cases": cases, "statuses": statuses,
            "receipt_flagged": steps["comprobante_alterado"].get("result"),
            "resend": steps["reenvio_duplicado"].get("result")}


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulador de laboratorio (datos sintéticos).")
    parser.add_argument("--url", default=os.environ.get("API_URL", "http://127.0.0.1:8000"))
    args = parser.parse_args()
    result = run_scenario(args.url, os.environ["INTERNAL_API_TOKEN"], os.environ["WEBHOOK_HMAC_SECRET"].encode())
    print("Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos")
    print(f"Escenario {result['run']}")
    for name, status in result["statuses"].items():
        print(f"  {name:28} {status}")
    print(f"  {'comprobante_alterado':28} {result['receipt_flagged']}")
    print(f"  {'reenvio_duplicado':28} {result['resend']}")


if __name__ == "__main__":
    main()
