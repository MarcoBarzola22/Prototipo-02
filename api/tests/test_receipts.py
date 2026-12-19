"""Comprobantes: PDF nativo, OCR de imagen, alteraciones, OCR degradado y gate de acreditación (HTTP real)."""

import io
import random
from datetime import date
from decimal import Decimal

import pytest
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from PIL.PngImagePlugin import PngInfo

from app.extraction import extract
from app.settings import OCR_MIN_CONFIDENCE
from conftest import bad_cuit, cuit, pdf, receipt_lines
from test_webhooks import event, invoice


def png(lines: list[str], *, noise: float = 0, scale: float = 1, blur: float = 0, software: str | None = None) -> bytes:
    """Captura sintética. noise/scale/blur degradan la imagen de forma determinista."""
    font = ImageFont.load_default(size=28)
    image = Image.new("L", (1100, 60 + 44 * len(lines)), 255)
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text((40, 30 + 44 * i), line, fill=0, font=font)
    if scale != 1:
        size = image.size
        image = image.resize((int(size[0] * scale), int(size[1] * scale))).resize(size)
    if blur:
        image = image.filter(ImageFilter.GaussianBlur(blur))
    if noise:
        rnd, px = random.Random(7), image.load()
        for _ in range(int(image.size[0] * image.size[1] * noise)):
            px[rnd.randrange(image.size[0]), rnd.randrange(image.size[1])] = rnd.choice((0, 255))
    info = PngInfo()
    if software:
        info.add_text("Software", software)
    out = io.BytesIO()
    image.save(out, "PNG", pnginfo=info)
    return out.getvalue()


def lines(run: str, amount: str = "1.234,56", payer: str | None = None) -> list[str]:
    return receipt_lines(amount, payer or cuit("30", int(run)), f"CO{run}", f"REF-{run}")


def open_amount(committed, run: str) -> object:
    return committed.execute("SELECT open_amount FROM invoices WHERE reference = %s", (f"REF-{run}",)).fetchone()["open_amount"]


def test_comprobante_avisa_pero_no_imputa_hasta_la_acreditacion(api, run, committed):
    api.call("POST", "/invoices/import", json=[invoice(run, 1, "1234.56", f"REF-{run}")])
    status, body = api.receipt(pdf(lines(run)), f"comp-{run}.pdf")
    assert status == 200 and body["result"] == "accepted", body
    assert body["fields"]["amount"] == "1234.56" and body["fields"]["coelsa_id"] == f"CO{run}"
    assert "todavía no se acreditó" in body["message"]
    receipt_payment = body["payment_id"]

    api.reconcile()
    detail = api.payment(receipt_payment)
    assert detail["payment"]["status"] == "PENDING_ACCREDITATION"
    assert detail["payment"]["origin_type"] == "receipt_only"
    assert detail["message"] == "Este pago todavía no se acreditó."
    assert detail["reconciliations"][0]["evidence"]["status_if_accredited"] == "AUTO_MATCHED"
    assert open_amount(committed, run) == Decimal("1234.56")  # el aviso no mueve saldos

    # Llega la acreditación verificada con el mismo COELSA ID.
    verified = api.webhook(event(run, 1, amount="1234.56", coelsa_id=f"CO{run}", reference=f"REF-{run}"))[1]["payment_id"]
    api.reconcile()
    assert api.payment(verified)["payment"]["status"] == "AUTO_MATCHED"
    linked = api.payment(receipt_payment)["payment"]
    assert linked["status"] == "DUPLICATE" and linked["accreditation_payment_id"] == verified
    assert open_amount(committed, run) == 0  # imputado una sola vez


def test_mismo_archivo_por_sha256(api, run):
    data = pdf(lines(run))
    first = api.receipt(data)[1]
    status, again = api.receipt(data)
    assert again["result"] == "DUPLICATE" and again["receipt_id"] == first["receipt_id"]


def test_formato_no_soportado(api):
    assert api.receipt(b"no soy un PDF")[0] == 415
    assert api.call("POST", "/receipts/ingest", content=b"")[0] == 400


def test_pdf_editado_con_photoshop(api, run):
    status, body = api.receipt(pdf(lines(run), info={"Producer": "Adobe Photoshop 25.0"}))
    assert body["result"] == "FLAGGED_SUSPICIOUS" and body["reason"] == "tampering_signals"
    assert "señales de alteración" in body["message"]


def test_pdf_modificado_despues_de_creado(api, run):
    info = {"CreationDate": "D:20261201100000-03'00'", "ModDate": "D:20261215180000-03'00'"}
    status, body = api.receipt(pdf(lines(run), info=info))
    assert body["result"] == "FLAGGED_SUSPICIOUS"
    flags = api.call("GET", "/exceptions")[1]["items"]
    assert any(e["receipt_id"] == body["receipt_id"] and "pdf_modified_after_creation" in e["detail"]["flags"] for e in flags)


def test_imagen_editada_con_gimp(api, run):
    status, body = api.receipt(png(lines(run), software="GIMP 2.10.38"))
    assert body["result"] == "FLAGGED_SUSPICIOUS" and body["reason"] == "tampering_signals"


def test_ocr_de_imagen_limpia(api, run):
    status, body = api.receipt(png(lines(run)), f"captura-{run}.png")
    assert body["result"] == "accepted", body
    assert body["fields"]["amount"] == "1234.56"
    assert body["fields"]["payer_cuit"] == cuit("30", int(run))


def test_ocr_degradado_va_a_revision_manual(api, run):
    status, body = api.receipt(png(lines(run), noise=0.08))
    assert body["result"] == "MANUAL_REVIEW" and body["reason"] == "low_ocr_confidence"
    assert "payment_id" not in body  # no genera pago hasta que lo revise una persona


def test_cuit_invalido_en_comprobante(api, run):
    status, body = api.receipt(pdf(lines(run, payer=bad_cuit(cuit("20", int(run))))))
    assert body["result"] == "FLAGGED_SUSPICIOUS" and body["reason"] == "invalid_identifier"


def test_comprobante_sin_monto(api, run):
    status, body = api.receipt(pdf(["Comprobante de transferencia", f"Referencia: REF-{run}", f"Fecha: {date.today():%d/%m/%Y}"]))
    assert body["result"] == "MANUAL_REVIEW" and body["reason"] == "missing_amount"


def test_pdf_corrupto_no_se_pierde(api, run):
    status, body = api.receipt(b"%PDF-1.4\n" + run.encode() + b" basura sin estructura")
    assert body["result"] == "MANUAL_REVIEW" and body["reason"] == "extraction_failed"


def test_comprobante_sin_cliente_no_se_aprueba(api, run):
    """Un receipt_only en revisión manual no se puede aprobar: no hay prueba de cobro."""
    stranger = cuit("23", int(run))
    payment_id = api.receipt(pdf(lines(run, amount="77,70", payer=stranger)))[1]["payment_id"]
    api.reconcile()
    rec = api.payment(payment_id)["reconciliations"][-1]
    assert rec["status"] == "MANUAL_REVIEW"
    status, body = api.call("POST", f"/reconciliations/{rec['id']}/approve",
                            json={"actor": "op", "allocations": [{"invoice_id": 1, "applied": "77.70"}]})
    assert status == 409 and body["detail"] == "Este pago todavía no se acreditó."


@pytest.mark.xfail(strict=True, reason="Límite conocido: con baja resolución Tesseract lee '1.234,00' con confianza 0,86, "
                                       "por encima del umbral 0,80. El gate de acreditación evita que eso impute dinero.")
def test_ocr_baja_resolucion_no_deberia_aceptar_un_monto_mal_leido():
    fixed = ["Comprobante de transferencia", "Fecha: 18/12/2026 10:30", "Importe: $ 1.234,56",
             "CUIT/CUIL ordenante: 20-11111111-2", "ID COELSA: CO12345678", "Referencia: REF-PRUEBA-1"]
    ex = extract(png(fixed, scale=0.3, blur=1), "image/png")
    assert ex.confidence < OCR_MIN_CONFIDENCE or ex.fields.get("amount") == Decimal("1234.56")
