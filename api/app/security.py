"""Firma HMAC-SHA256 del webhook sobre el raw body, con anti-replay por ventana de tiempo.

Contrato del simulador: header `X-Signature: ts=<unix>,v1=<hex>`, donde
v1 = HMAC_SHA256(secreto, f"{ts}." + raw_body). El replay dentro de la ventana
lo corta la idempotencia (UNIQUE source + external_event_id).
"""

import hashlib
import hmac
import time


def sign(secret: bytes, ts: int, body: bytes) -> str:
    return hmac.new(secret, str(ts).encode("ascii") + b"." + body, hashlib.sha256).hexdigest()


def verify_signature(header: str | None, body: bytes, secret: bytes, window_seconds: int,
                     now: float | None = None) -> int:
    """Devuelve el ts firmado o levanta ValueError con el motivo."""
    if not header:
        raise ValueError("Falta el header X-Signature")
    parts = dict(p.strip().split("=", 1) for p in header.split(",") if "=" in p)
    try:
        ts = int(parts["ts"])
        signature = parts["v1"]
    except (KeyError, ValueError):
        raise ValueError("X-Signature mal formado") from None
    if not hmac.compare_digest(sign(secret, ts, body).encode(), signature.encode()):
        raise ValueError("Firma inválida")
    if abs((time.time() if now is None else now) - ts) > window_seconds:
        raise ValueError("Firma fuera de la ventana de tiempo (posible replay)")
    return ts
