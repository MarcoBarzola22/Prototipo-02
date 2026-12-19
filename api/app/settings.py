"""Parámetros del conciliador. Todo configurable por entorno; los valores por defecto son los del context pack."""

import os
from datetime import timedelta, timezone
from decimal import Decimal

WEBHOOK_HMAC_SECRET = os.environ["WEBHOOK_HMAC_SECRET"].encode("utf-8")
INTERNAL_API_TOKEN = os.environ["INTERNAL_API_TOKEN"]  # n8n -> API (todo menos el webhook, que va por HMAC)
WEBHOOK_SOURCE = "mp_simulado"
REPLAY_WINDOW_SECONDS = int(os.environ.get("REPLAY_WINDOW_SECONDS", "300"))

# Tolerancia de redondeo por moneda (referencia: $0,99 ARS).
TOLERANCE = {
    "ARS": Decimal(os.environ.get("TOLERANCE_ARS", "0.99")),
    "USD": Decimal(os.environ.get("TOLERANCE_USD", "0.00")),
}
MAX_OPEN_INVOICES = int(os.environ.get("MAX_OPEN_INVOICES", "15"))  # tope del solver exacto 1:N

# Scoring (context pack §4). Con menos de AUTO_MATCH_MIN_SCORE no se cierra solo: va a revisión.
SCORE_WEIGHTS = {"amount": 45, "strong_id": 25, "payer_id": 20, "time_window": 10}
AUTO_MATCH_MIN_SCORE = Decimal(os.environ.get("AUTO_MATCH_MIN_SCORE", "70"))
TIME_WINDOW_DAYS = int(os.environ.get("TIME_WINDOW_DAYS", "30"))  # días después del vencimiento
MAX_PAYMENT_AGE_DAYS = int(os.environ.get("MAX_PAYMENT_AGE_DAYS", "365"))

OCR_LANG = os.environ.get("OCR_LANG", "spa")
OCR_MIN_CONFIDENCE = Decimal(os.environ.get("OCR_MIN_CONFIDENCE", "0.80"))

# Habilita POST /simulator/scenario (datos sintéticos de demo). Apagado por defecto.
DEMO_MODE = os.environ.get("DEMO_MODE", "false").strip().lower() in ("1", "true", "yes")

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_WEBHOOK_BYTES = 64 * 1024
MAX_JOB_ATTEMPTS = 5

AR_TZ = timezone(timedelta(hours=-3))  # Argentina no tiene horario de verano desde 2009
