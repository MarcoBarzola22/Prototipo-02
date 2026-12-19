-- Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos
-- audit_log es append-only. reconciliations y reconciliation_items no se borran:
-- se revierten con un asiento compensatorio REVERSED.

CREATE FUNCTION forbid_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% no admite %: usá un asiento compensatorio', TG_TABLE_NAME, TG_OP
    USING ERRCODE = 'insufficient_privilege';
END
$$;

CREATE TRIGGER audit_log_append_only
  BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER audit_log_no_truncate
  BEFORE TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();

CREATE TRIGGER reconciliations_no_delete
  BEFORE DELETE ON reconciliations
  FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER reconciliations_no_truncate
  BEFORE TRUNCATE ON reconciliations
  FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();

CREATE TRIGGER reconciliation_items_no_delete
  BEFORE DELETE ON reconciliation_items
  FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER reconciliation_items_no_truncate
  BEFORE TRUNCATE ON reconciliation_items
  FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();
