"""Migraciones, guardas de auditoría y restricciones de la base (con ROLLBACK)."""

import psycopg
import pytest

from app.db import MIGRATIONS_DIR, lock_key, migrate


def test_migraciones_aplicadas_y_versionadas(db):
    files = sorted(p.name for p in MIGRATIONS_DIR.glob("*.sql"))
    applied = [r["version"] for r in db.execute("SELECT version FROM schema_migrations ORDER BY version")]
    assert files and applied == files
    assert migrate() == []  # idempotente: no reaplica nada


def test_lock_key_64_bits_determinista():
    a = lock_key("customer:30111111118")
    assert a == lock_key("customer:30111111118") != lock_key("customer:30111111119")
    assert -(2**63) <= a < 2**63
    assert any(abs(lock_key(f"k{i}")) >= 2**31 for i in range(10))  # usa más de 32 bits


@pytest.mark.parametrize("statement", [
    "UPDATE audit_log SET actor = 'x' WHERE id = (SELECT max(id) FROM audit_log)",
    "DELETE FROM audit_log WHERE id = (SELECT max(id) FROM audit_log)",
    "DELETE FROM reconciliations WHERE id = (SELECT max(id) FROM reconciliations)",
    "DELETE FROM reconciliation_items WHERE id = (SELECT max(id) FROM reconciliation_items)",
    "TRUNCATE audit_log",
    "TRUNCATE reconciliations CASCADE",
])
def test_guardas_append_only(db, run, statement):
    # Filas propias (se descartan con el ROLLBACK) para que cada DELETE tenga algo que tocar.
    db.execute("INSERT INTO audit_log (entity_type, entity_id, action, actor) VALUES ('test', 0, 'probe', 'pytest')")
    event = db.execute("INSERT INTO webhook_events (source, external_event_id, signature_ts, raw_body_sha256, payload)"
                       " VALUES ('pytest', %s, now(), repeat('b', 64), '{}') RETURNING id", (f"guard-{run}",)).fetchone()["id"]
    payment = db.execute("INSERT INTO payments (origin_type, webhook_event_id, amount, currency)"
                         " VALUES ('api_verified', %s, 10, 'ARS') RETURNING id", (event,)).fetchone()["id"]
    invoice = db.execute("INSERT INTO invoices (customer_cuit, customer_name, invoice_number, issue_date, amount, currency,"
                         " open_amount) VALUES ('30111111118', 'x', %s, now(), 10, 'ARS', 0) RETURNING id",
                         (f"guard-{run}",)).fetchone()["id"]
    rec = db.execute("INSERT INTO reconciliations (payment_id, status, rule, score, evidence, matched_amount, currency)"
                     " VALUES (%s, 'AUTO_MATCHED', 'test', 100, '{}', 10, 'ARS') RETURNING id", (payment,)).fetchone()["id"]
    db.execute("INSERT INTO reconciliation_items (reconciliation_id, invoice_id, applied_amount) VALUES (%s, %s, 10)",
               (rec, invoice))
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="asiento compensatorio"):
        db.execute(statement)


@pytest.mark.parametrize("statement", [
    "INSERT INTO receipts (sha256_hash, mime_type, size_bytes, status) VALUES (repeat('a', 64), 'x', 1, 'CONCILIADO_AUTO')",
    "INSERT INTO invoices (customer_cuit, customer_name, invoice_number, issue_date, amount, currency, open_amount)"
    " VALUES ('30111111118', 'x', 'x', now(), 10, 'EUR', 10)",
    "INSERT INTO invoices (customer_cuit, customer_name, invoice_number, issue_date, amount, currency, open_amount)"
    " VALUES ('30111111118', 'x', 'x', now(), 10, 'ARS', 11)",
])
def test_restricciones_de_dominio(db, statement):
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute(statement)
