# QA: definición de terminado

Leelo antes de escribir tests o dar algo por terminado. Las reglas globales están en `AGENTS.md`.

- pytest pasa, con **100 % de cobertura en los validadores** CUIT/CUIL y CBU/CVU.
- Golden set sintético cubierto: match exacto, parcial/redondeo, sin referencia/ambiguo, duplicados/HMAC inválido, PDF/imagen alterado, OCR degradado.
- Migraciones versionadas; cada transición de estado queda en `audit_log`.
- Montos en Decimal/NUMERIC de punta a punta; la idempotencia probada con reenvíos concurrentes.
- La etiqueta de Laboratorio GEPI está presente.
