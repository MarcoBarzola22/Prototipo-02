"""Fixtures comunes. Datos 100 % sintéticos: CUIT/CBU generados con dígito verificador válido.

Dos modos:
- Motor y base: conexión propia con ROLLBACK al final (no deja datos).
- HTTP contra la API levantada (API_URL): datos con sufijo único por corrida, para no chocar con otras corridas.
"""

import json
import os
import random
import time

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row

from app.security import sign
from app.simulator import AR, bad_cuit, cbu, cuit, pdf, receipt_lines  # noqa: F401  (los tests importan desde acá)

API_URL = os.environ.get("API_URL", "http://reconciliador-api:8000")
TOKEN = os.environ["INTERNAL_API_TOKEN"]
SECRET = os.environ["WEBHOOK_HMAC_SECRET"].encode()
LAB_LABEL = "Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos"


class Api:
    def __init__(self) -> None:
        self.http = httpx.Client(base_url=API_URL, timeout=60, headers={"Authorization": f"Bearer {TOKEN}"})

    def call(self, method: str, path: str, **kw) -> tuple[int, dict]:
        r = self.http.request(method, path, **kw)
        return r.status_code, r.json()

    def webhook(self, event: dict | bytes, ts: int | None = None, secret: bytes = SECRET) -> tuple[int, dict]:
        raw = event if isinstance(event, bytes) else json.dumps(event).encode()
        ts = ts or int(time.time())
        return self.call("POST", "/webhooks/payments", content=raw,
                         headers={"X-Signature": f"ts={ts},v1={sign(secret, ts, raw)}", "Content-Type": "application/json"})

    def receipt(self, data: bytes, name: str = "comprobante") -> tuple[int, dict]:
        return self.call("POST", f"/receipts/ingest?filename={name}", content=data,
                         headers={"Content-Type": "application/octet-stream"})

    def reconcile(self) -> dict:
        status, body = self.call("POST", "/reconcile/run", params={"limit": 500})
        assert status == 200, body
        return body

    def payment(self, payment_id: int) -> dict:
        status, body = self.call("GET", f"/payments/{payment_id}")
        assert status == 200, body
        return body


@pytest.fixture(scope="session")
def api() -> Api:
    return Api()


@pytest.fixture
def run() -> str:
    """Sufijo único por test: referencias, números de factura y CUIT sintéticos no se repiten entre corridas."""
    return f"{random.randrange(10**8):08d}"


@pytest.fixture
def db():
    """Conexión con ROLLBACK al final: el test no deja datos."""
    conn = psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


@pytest.fixture
def committed():
    """Conexión en autocommit para leer lo que escribió la API."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, autocommit=True) as conn:
        yield conn
