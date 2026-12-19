-- Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos
-- Comisión descontada en la liquidación neta (paso 5 del motor: retenciones / comisiones).
ALTER TABLE payments
  ADD COLUMN fee_amount money_amount NOT NULL DEFAULT 0 CHECK (fee_amount >= 0);
