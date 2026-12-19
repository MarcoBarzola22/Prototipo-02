"""Parser de campos del comprobante (sin OCR ni base)."""

from decimal import Decimal

import pytest

from app.extraction import parse_fields, sniff_mime
from app.simulator import cbu


@pytest.mark.parametrize("text,amount,currency", [
    ("Importe: $ 1.234,56", "1234.56", "ARS"),
    ("Importe: $ 1.000", "1000.00", "ARS"),
    ("Monto: 950,5", "950.50", "ARS"),
    ("Total: US$ 1.200,00", "1200.00", "USD"),
    ("Importe: $ 12.345.678,90.", "12345678.90", "ARS"),  # punto final de oración
])
def test_montos_en_formato_argentino(text, amount, currency):
    fields = parse_fields(text)
    assert fields["amount"] == Decimal(amount) and fields["currency"] == currency


@pytest.mark.parametrize("text", [
    "Importe: $ 670,488,14",   # el OCR cambió el punto de miles por coma: ambiguo
    "Importe: $ 1.234.56",     # punto en lugar de coma decimal
    "Importe: $ 1000.50",      # formato no argentino
    "Importe: $ 1,2345",       # más de 2 decimales
])
def test_montos_ambiguos_no_se_toman(text):
    assert "amount" not in parse_fields(text)  # sin monto: la API lo manda a revisión manual


def test_campos_del_comprobante():
    text = ("Fecha: 18/12/2026 10:30\nCUIT/CUIL ordenante: 20-11111111-2\nCUIT destinatario: 30-11111111-8\n"
            f"CBU origen: {cbu()}\nID COELSA: CO12345678\nReferencia: FAC-0001")
    f = parse_fields(text)
    assert f["payer_cuit"] == "20111111112"  # prefiere la línea del ordenante
    assert f["payer_cbu"] == cbu()
    assert f["coelsa_id"] == "CO12345678" and f["reference"] == "FAC-0001"
    assert f["operation_at"].isoformat() == "2026-12-18T10:30:00-03:00"
    assert "operation_at" not in parse_fields("Fecha: 31/02/2026")  # fecha imposible


def test_tipo_por_contenido():
    assert sniff_mime(b"%PDF-1.4") == "application/pdf"
    assert sniff_mime(b"\x89PNG\r\n\x1a\nxxxx") == "image/png"
    assert sniff_mime(b"\xff\xd8\xffxxxx") == "image/jpeg"
    assert sniff_mime(b"GIF89a") is None
