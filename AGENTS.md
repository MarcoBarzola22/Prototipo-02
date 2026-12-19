# AGENTS.md — Prototipo #02 · Conciliador Automático de Transferencias

> **Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos**

Reglas obligatorias para cualquier agente o persona que trabaje en este repo. **Si algo de acá choca con lo que te piden, frená y preguntá antes de seguir.** No escribas código, archivos ni servicios que nadie pidió.

## Fuentes de verdad (en este orden)

1. `docs/prototipo-02-conciliador-context.md`: contrato, arquitectura, modelo de datos, scoring y exclusiones contractuales. Leelo antes de diseñar o cambiar cualquier cosa del dominio.
2. `GEPI/brand/` y `docs/marca.md`: solo cuando toques UI, README o logo.
3. `GEPI/contexto/`: quién es GEPI. Solo referencia.
4. `docs/research/`: solo referencia. Si contradice al context pack, gana el context pack (sus estados en español, como `conciliado_auto`, **no se usan**).

Otros documentos que se leen cuando hacen falta:
- `docs/qa.md`: cuando toques tests o el golden set, o vayas a cerrar una tarea.
- `docs/vps.md`: cuando toques el deploy o el proxy.
- `docs/arquitectura.md`: componentes, flujos, estados y modelo de datos. Actualizalo si cambiás alguno.
- `docs/guia-de-uso.md`: cómo levantar, usar y probar todo. Si cambiás un comando o un endpoint, corregilo acá.
- `docs/modulos.md` y `docs/entrega-cliente.md`: límites, módulos a sumar y lo que falta para un cliente. Si agregás un `shortcut:`, sumalo a `modulos.md`.

## Laboratorio GEPI y datos

- Toda pantalla de demo, el README, los reportes exportados y cualquier salida visible llevan, a la vista, la etiqueta de arriba. Nunca lo presentes como un producto en producción ni con datos de clientes reales.
- Datos **100 % sintéticos o anonimizados**: nada de CUIT, CBU ni nombres reales en el repo, los fixtures o los logs.
- Los secretos van en `.env`, que queda fuera de git; en el repo solo va `.env.example`.
- No prometas integración bancaria directa, APIs bancarias abiertas ni el SFA como algo operativo. Las exclusiones contractuales están en el context pack, §1.

## Stack

- Docker Compose con versiones fijadas (nunca `latest`): `postgres`, `reconciliador-api`, `n8n`, `n8nio/runners` (modo externo).
- Python 3.12+, FastAPI, Pydantic v2, pytest. PostgreSQL con migraciones versionadas. n8n self-hosted 2.x, con los workflows exportados como JSON.
- **No exponer puertos internos ni `/metrics`.** Redis solo si los números lo justifican.
- La extracción es local primero. Un VLM o una API externa solo con baja confianza persistente, cobertura contractual y PII anonimizada.
- Sin dependencias nuevas para lo que se resuelve con pocas líneas.

## Entorno local: todo en F:

Cualquier herramienta, runtime, caché, instalador o dato que haga falta instalar va en `F:\` (disco "datos"), **nunca en `C:`**. Si un instalador no deja elegir la carpeta, frená y preguntá.

- Herramientas en `F:\dev\`: `uv` en `F:\dev\uv\bin`, Python en `F:\dev\uv\python` (3.12 instalado con `uv python install`), cachés en `F:\dev\uv\cache` y `F:\dev\uv\pip-cache`, instaladores en `F:\dev\installers`.
- Docker Desktop: aplicación en `F:\dev\docker\app` y datos de WSL en `F:\dev\docker\data`.
- Las variables de usuario `UV_PYTHON_INSTALL_DIR`, `UV_CACHE_DIR`, `UV_TOOL_DIR`, `UV_TOOL_BIN_DIR`, `UV_PYTHON_BIN_DIR` y `PIP_CACHE_DIR` apuntan a `F:\dev\...`. No las cambies.
- El entorno virtual del proyecto va dentro del repo (`.venv`, creado con `uv`). Nada de `pip install --user` ni de instalaciones globales.

## Frontera n8n vs FastAPI

- **FastAPI decide:** HMAC sobre el raw body + anti-replay, deduplicación, validadores CUIT/CBU/CVU, extracción/OCR, motor de reglas y **toda** escritura contable en PostgreSQL.
- **n8n orquesta:** cron, ingesta secundaria, notificaciones, aprobación humana, Error Workflows. Siempre llama a endpoints de FastAPI.
- **n8n NUNCA** decide un match, calcula montos ni escribe en tablas contables.

## Motor rules-first

Orden fijo; cada paso puede cortar la cascada:

1. **Idempotencia / duplicados:** corte inmediato si ya existe el evento, el hash o la clave de operación.
2. **Integridad:** moneda `ARS`/`USD`, monto `> 0`, fechas plausibles, checksums.
3. **Match exacto 1:1:** identificador fuerte (COELSA ID / `payment_id` / referencia) + monto exacto.
4. **Tolerancia menor:** redondeo acotado (referencia: $0,99 ARS, configurable).
5. **Retenciones / comisiones:** diferencia explicada por un certificado o una liquidación neta.
6. **Match 1:N / N:1:** acotado por cliente y por un límite de facturas abiertas (referencia: 15, configurable). Si se pasa del límite, va a heurística asistida; el excedente queda como saldo a favor.
7. **Fallback:** pagadores autorizados (`customer_payers`) o cola manual.

- Determinista y explicable: cada decisión guarda la regla aplicada, el score y los datos usados. **Sin IA/LLM en la decisión de match.**
- **Un comprobante es un aviso, nunca una prueba de cobro.** `payments.origin_type` distingue `api_verified` de `receipt_only`. Sin acreditación verificada, el pago no se cierra como `AUTO_MATCHED` definitivo: queda en `PENDING_ACCREDITATION`.
- Los validadores verifican formato y dígito verificador, no titularidad.

## Estados canónicos (lista cerrada)

`RECEIVED`, `EXTRACTED`, `VALIDATED`, `PENDING_ACCREDITATION`, `AUTO_MATCHED`, `MANUAL_MATCHED`, `PARTIAL_MATCH`, `OBSERVED`, `MANUAL_REVIEW`, `FLAGGED_SUSPICIOUS`, `DUPLICATE`, `REVERSED`.

No inventes, traduzcas ni renombres estados; para agregar uno, primero se actualiza el context pack. Toda transición queda en `audit_log`.

## Dinero

- `NUMERIC(18,2)` en PostgreSQL y `decimal.Decimal` en Python/Pydantic. **Nunca `float`**, ni en la entrada: los montos JSON se parsean como string o Decimal.
- Moneda siempre explícita. Redondeo explícito con `ROUND_HALF_EVEN`, nunca implícito.

## Idempotencia y concurrencia: las garantiza PostgreSQL

- `UNIQUE (source, external_event_id)` en `webhook_events` y `UNIQUE (sha256_hash)` en `receipts`; `INSERT … ON CONFLICT DO NOTHING` y se devuelve el resultado existente.
- `pg_advisory_xact_lock` con una clave de **64 bits derivada de SHA-256** (no `hashtext`).
- Colas con `FOR UPDATE SKIP LOCKED` + backoff + DLQ.
- `reconciliations` **sin `DELETE`**: se revierte con un asiento compensatorio (`REVERSED`). `audit_log` es append-only.
- Criterio: reenvíos y ráfagas concurrentes = **0 duplicados contables**.

## Datos de GEPI pendientes: no inventar

Importes de los servicios, el rol de Benja Manonni y el de Juan Manuel Torres, el canal de contacto, el registro de marca (no uses ® ni ™) y el portafolio. Si hace falta alguno, poné `[PENDIENTE: <qué falta>]` y avisá.

## Tono

Español rioplatense con voseo, concreto y sin superlativos. En la UI, palabras del cliente ("Este pago todavía no se acreditó").
