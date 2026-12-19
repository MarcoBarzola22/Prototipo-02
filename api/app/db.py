"""Conexión a PostgreSQL, runner de migraciones, advisory locks y helpers de auditoría."""

import hashlib
import json
import os
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

DATABASE_URL = os.environ["DATABASE_URL"]
MIGRATIONS_DIR = Path(os.environ.get("MIGRATIONS_DIR", "/app/migrations"))
_STATUS_TABLES = {"payment": "payments", "receipt": "receipts"}


def connect() -> psycopg.Connection:
    # shortcut: una conexión por request; con carga real, pasar a psycopg_pool.
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def jsonb(obj: object) -> Jsonb:
    """Decimal y fechas se guardan como texto: nunca pasan por float."""
    return Jsonb(obj, dumps=lambda o: json.dumps(o, default=str, ensure_ascii=False))


def lock_key(text: str) -> int:
    """Clave de 64 bits con signo, derivada de SHA-256, para pg_advisory_xact_lock (hashtext es de 32 bits)."""
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big", signed=True)


def audit(conn: psycopg.Connection, entity_type: str, entity_id: int, action: str, actor: str,
          from_status: str | None = None, to_status: str | None = None, data: dict | None = None) -> None:
    conn.execute(
        "INSERT INTO audit_log (entity_type, entity_id, action, from_status, to_status, actor, data)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (entity_type, entity_id, action, from_status, to_status, actor, jsonb(data or {})),
    )


def set_status(conn: psycopg.Connection, entity: str, entity_id: int, new_status: str, actor: str,
               data: dict | None = None) -> None:
    """Cambia el estado y deja la transición en audit_log, en la misma transacción."""
    table = sql.Identifier(_STATUS_TABLES[entity])
    row = conn.execute(sql.SQL("SELECT status FROM {} WHERE id = %s FOR UPDATE").format(table), (entity_id,)).fetchone()
    if row["status"] == new_status:
        return
    conn.execute(sql.SQL("UPDATE {} SET status = %s WHERE id = %s").format(table), (new_status, entity_id))
    audit(conn, entity, entity_id, "status_change", actor, row["status"], new_status, data)


def add_exception(conn: psycopg.Connection, status: str, reason: str, detail: dict | None = None, *,
                  payment_id: int | None = None, receipt_id: int | None = None,
                  webhook_event_id: int | None = None) -> None:
    conn.execute(
        "INSERT INTO exceptions (payment_id, receipt_id, webhook_event_id, status, reason_code, detail)"
        " VALUES (%s, %s, %s, %s, %s, %s)",
        (payment_id, receipt_id, webhook_event_id, status, reason, jsonb(detail or {})),
    )


def enqueue_reconcile(conn: psycopg.Connection, payment_id: int) -> None:
    conn.execute(
        "INSERT INTO job_queue (kind, dedupe_key, payload) VALUES ('reconcile_payment', %s, %s)"
        " ON CONFLICT (kind, dedupe_key) DO NOTHING",
        (str(payment_id), jsonb({"payment_id": payment_id})),
    )


def migrate(dsn: str = DATABASE_URL, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Aplica en orden los .sql que faltan, todo en una transacción. Devuelve los aplicados."""
    applied: list[str] = []
    with psycopg.connect(dsn) as conn, conn.transaction():
        # Serializa arranques concurrentes de varias réplicas de la API.
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (lock_key("schema_migrations"),))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
        for path in sorted(directory.glob("*.sql")):
            if path.name in done:
                continue
            conn.execute(path.read_text(encoding="utf-8"))  # sin parámetros: psycopg no interpreta los %
            conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.name,))
            applied.append(path.name)
    return applied
