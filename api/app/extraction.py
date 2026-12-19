"""Extracción local de comprobantes: PDF nativo -> texto; imagen o PDF escaneado -> OCR con Tesseract.

Sin VLM ni API externa. Las señales de alteración son indicios para revisión humana, no una prueba.
"""

import io
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal

import pdfplumber
import pytesseract
from PIL import Image

from app.settings import AR_TZ, OCR_LANG

# shortcut: lista corta de editores conocidos en metadatos; sumar los que aparezcan en casos reales.
EDITOR_MARKERS = ("photoshop", "gimp", "canva", "ilovepdf", "smallpdf", "sejda", "pdfescape", "paint")

# Formato argentino: 1.234.567,89. El número tiene que estar completo: si sigue pegado a más dígitos
# ("670,488,14": el OCR confundió el punto de miles con la coma) es ambiguo y no se toma (va a revisión).
_NUM = r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)(?![.,]?\d)"
_AMOUNT = re.compile(r"(?:importe|monto|total)\b[^\n\d]*?(US\$|U\$S|USD|ARS|\$)?\s*" + _NUM, re.I)
_CUIT = re.compile(r"\b(\d{2})[-\s]?(\d{8})[-\s]?(\d)\b")
_CBU = re.compile(r"\b(\d{22})\b")
_COELSA = re.compile(r"(?:coelsa|id\s+de\s+operaci[oó]n|c[oó]digo\s+de\s+identificaci[oó]n)[^:\n]*:\s*([A-Za-z0-9\-]{6,64})", re.I)
_REFERENCE = re.compile(r"(?:referencia|concepto)[^:\n]*:\s*([^\n]+)", re.I)
_DATE = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})(?:\D{1,5}(\d{2}):(\d{2}))?")
_PAYER_HINT = re.compile(r"orden|origen|emisor|remitente|pagador", re.I)


@dataclass
class Extraction:
    method: str          # pdf_text | pdf_ocr | ocr
    text: str
    confidence: Decimal  # 0..1
    fields: dict
    flags: list[str]     # señales de alteración


def sniff_mime(data: bytes) -> str | None:
    """Tipo real por magic bytes: no se confía en el Content-Type del cliente."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


def extract(data: bytes, mime: str) -> Extraction:
    return _from_pdf(data) if mime == "application/pdf" else _from_image(data)


def _editor_flags(*values: object) -> list[str]:
    text = " ".join(str(v) for v in values if v).lower()
    return [f"edited_with:{m}" for m in EDITOR_MARKERS if m in text]


def _from_pdf(data: bytes) -> Extraction:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        meta = pdf.metadata or {}
        flags = _editor_flags(meta.get("Producer"), meta.get("Creator"))
        if meta.get("ModDate") and meta.get("CreationDate") and meta["ModDate"] != meta["CreationDate"]:
            flags.append("pdf_modified_after_creation")
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        if text.strip():
            return Extraction("pdf_text", text, Decimal("1.000"), parse_fields(text), flags)
        images = [page.to_image(resolution=300).original for page in pdf.pages]  # PDF escaneado
    text, confidence = _ocr(images)
    return Extraction("pdf_ocr", text, confidence, parse_fields(text), flags)


def _from_image(data: bytes) -> Extraction:
    image = Image.open(io.BytesIO(data))
    flags = _editor_flags(image.info.get("Software"), image.getexif().get(305))  # 305 = EXIF Software
    text, confidence = _ocr([image])
    return Extraction("ocr", text, confidence, parse_fields(text), flags)


def _ocr(images: list[Image.Image]) -> tuple[str, Decimal]:
    pages, confidences = [], []
    for image in images:
        data = pytesseract.image_to_data(image.convert("L"), lang=OCR_LANG, output_type=pytesseract.Output.DICT)
        lines: dict[tuple, list[str]] = {}
        for i, word in enumerate(data["text"]):
            conf = float(data["conf"][i])
            if word.strip() and conf >= 0:
                lines.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(word)
                confidences.append(conf)
        pages.append("\n".join(" ".join(words) for words in lines.values()))
    mean = sum(confidences) / len(confidences) / 100 if confidences else 0
    return "\n".join(pages), Decimal(str(round(mean, 3)))


def _money(raw: str) -> Decimal:
    return Decimal(raw.replace(".", "").replace(",", ".")).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def _first_on_labelled_line(lines: list[str], label: str, pattern: re.Pattern) -> re.Match | None:
    """Busca en líneas con la etiqueta, prefiriendo las que hablan del ordenante/origen."""
    hits = [(bool(_PAYER_HINT.search(line)), m) for line in lines
            if re.search(label, line, re.I) for m in [pattern.search(line)] if m]
    preferred = [m for is_payer, m in hits if is_payer]
    return (preferred or [m for _, m in hits] or [None])[0]


def parse_fields(text: str) -> dict:
    """Campos del comprobante. shortcut: etiquetas pensadas para el golden set sintético; cada banco real necesita las suyas."""
    lines = text.splitlines()
    fields: dict = {"currency": "ARS"}
    if m := _AMOUNT.search(text):
        fields["amount"] = _money(m.group(2))
        if m.group(1) and m.group(1).upper() in ("US$", "U$S", "USD"):
            fields["currency"] = "USD"
    if m := _first_on_labelled_line(lines, r"cuit|cuil", _CUIT):
        fields["payer_cuit"] = "".join(m.groups())
    if m := _first_on_labelled_line(lines, r"cbu|cvu", _CBU):
        fields["payer_cbu"] = m.group(1)
    if m := _COELSA.search(text):
        fields["coelsa_id"] = m.group(1)
    if m := _REFERENCE.search(text):
        fields["reference"] = m.group(1).strip()[:128]
    if m := _DATE.search(text):
        day, month, year, hour, minute = m.groups()
        try:
            fields["operation_at"] = datetime(int(year), int(month), int(day), int(hour or 0), int(minute or 0), tzinfo=AR_TZ)
        except ValueError:
            pass
    return fields
