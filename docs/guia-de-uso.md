# Guía de uso, paso a paso

> **Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos**

Desde una máquina limpia hasta mostrar la demo, cargar datos por API, configurar n8n y correr los tests. Los comandos están probados tal como figuran acá.

## 1. Requisitos

- Docker con Compose v2 (Docker Desktop en Windows o Docker Engine en Linux).
- Git Bash, PowerShell o cualquier terminal. No hace falta Python local: todo corre en contenedores.
- En la máquina de laboratorio de GEPI, todo lo instalado va en `F:\` (ver `AGENTS.md`). Si Docker no está en el `PATH`, en Git Bash:
  `export PATH="/f/dev/docker/app/resources/bin:$PATH"`.

## 2. Configurar `.env`

```sh
cp .env.example .env
```

Reemplazá cada `cambiar` por un secreto propio. Para generar uno:

```sh
openssl rand -hex 32
```

| Variable | Para qué |
|---|---|
| `POSTGRES_PASSWORD`, `APP_DB_*`, `N8N_DB_*` | Usuarios y claves de las dos bases. |
| `N8N_ENCRYPTION_KEY`, `N8N_RUNNERS_AUTH_TOKEN` | Cifrado de credenciales de n8n y token entre n8n y sus runners. |
| `WEBHOOK_HMAC_SECRET` | Firma de los webhooks. |
| `INTERNAL_API_TOKEN` | Token Bearer para todo lo que no es el webhook (n8n, pantalla de demo, curl). |
| `TOLERANCE_ARS`, `TOLERANCE_USD`, `MAX_OPEN_INVOICES`, `AUTO_MATCH_MIN_SCORE`, `OCR_MIN_CONFIDENCE` | Parámetros del motor (opcionales). |
| `DEMO_MODE` | `true` habilita el botón «Generar escenario» y `POST /simulator/scenario`. Solo en el laboratorio. |

`.env` no se versiona. Nunca lo pegues en un ticket ni en un chat.

## 3. Levantar y apagar

```sh
docker compose up -d --build
docker compose ps                    # todos "healthy"
curl http://127.0.0.1:8000/health
```

Las migraciones se aplican solas al arrancar la API.

```sh
docker compose stop                  # apaga y conserva los datos
docker compose up -d                 # vuelve a levantar
docker compose logs -f reconciliador-api
```

> **Cuidado:** `docker compose down -v` borra los volúmenes, o sea **toda la base** (pagos, facturas, auditoría y workflows de n8n). Usalo solo para empezar de cero a propósito.

Después de cambiar código de la API o de la pantalla de demo: `docker compose up -d --build reconciliador-api`.

## 4. Mostrar la demo

1. En `.env`, `DEMO_MODE=true`, y `docker compose up -d reconciliador-api`.
2. Abrí `http://127.0.0.1:8000/demo/` y pegá el `INTERNAL_API_TOKEN`. Se guarda solo en esa pestaña.
   Para entrar sin tipear (por ejemplo, desde un acceso directo del presentador): `http://127.0.0.1:8000/demo/#token=<INTERNAL_API_TOKEN>`. El fragmento `#…` no viaja al servidor y la pantalla lo borra de la barra apenas lo lee.
3. **Paso 1, Generar escenario.** Carga 3 clientes sintéticos con 10 facturas, un certificado de retención y un pagador autorizado; manda 8 webhooks firmados (uno es un reenvío) y 4 comprobantes (uno alterado); concilia y manda dos acreditaciones.
4. **Paso 2, Conciliar ahora.** Corre el motor sobre lo que esté en cola. Después del escenario no queda nada; sirve si entraron pagos por otra vía.
5. **Paso 3, Revisar.** Elegí un pago: el expediente de la derecha muestra
   - en qué regla de la cascada cortó y por qué, en palabras del cliente;
   - el score desglosado (monto, identificador, CUIT pagador, fecha) contra el umbral de 70;
   - la imputación o la propuesta del motor;
   - los datos usados y el rastro de auditoría completo.
6. Recorrido sugerido para un prospecto:
   - **Retención** (`withholding_or_fee`): cobró $ 9.700 por una factura de $ 10.000 y la diferencia la explica el certificado.
   - **Pagador autorizado**: pagó un tercero; el motor identificó al cliente en la regla 7 y el monto cerró en la 6.
   - **Comprobante pendiente**: «Este pago todavía no se acreditó». No mueve saldos.
   - **Monto distinto**: el comprobante dice $ 1.500, se acreditaron $ 1.450; se imputa lo acreditado y queda una excepción `receipt_amount_mismatch`.
   - **Sin cliente**: cae en la cola manual.
7. **Decisión humana.** En un pago imputado, «Revertir imputación» pide un motivo y agrega un asiento compensatorio: nada se borra. En un pago `MANUAL_REVIEW` con propuesta, «Aprobar propuesta» lo cierra como `MANUAL_MATCHED`. Firma con el nombre del campo «Operador» del riel.

La pantalla también tiene **Resumen** (pagos por resultado y montos) y **Facturas abiertas**. Las listas muestran los 50 más nuevos; los filtros acotan.

### Simulador por terminal

El mismo escenario sin abrir la pantalla (no necesita `DEMO_MODE`):

```sh
docker compose exec reconciliador-api python -m app.simulator
```

Imprime el estado final de cada caso.

## 5. Cargar datos por API

Todas las llamadas, salvo el webhook y `/health`, llevan `Authorization: Bearer <INTERNAL_API_TOKEN>`. Los montos van como texto.
En Git Bash sobre Windows, curl puede mandar mal los acentos escritos en `-d`: usá un archivo UTF-8 con `--data-binary @archivo.json` o PowerShell. Las cargas son **todo o nada**: si una fila falla, no entra ninguna y la respuesta 422 dice cuál.

En Git Bash:

```sh
TOKEN=$(grep ^INTERNAL_API_TOKEN .env | cut -d= -f2)
API=http://127.0.0.1:8000
```

En PowerShell:

```powershell
$TOKEN = (Select-String -Path .env -Pattern '^INTERNAL_API_TOKEN=(.*)').Matches[0].Groups[1].Value
$API = "http://127.0.0.1:8000"
$H = @{ Authorization = "Bearer $TOKEN" }
```

### Facturas

```sh
# CSV (el del golden set sirve de ejemplo)
curl -X POST "$API/invoices/import" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: text/csv" --data-binary @api/tests/golden/invoices.csv

# JSON
curl -X POST "$API/invoices/import" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '[{"customer_cuit":"30-11111111-8","customer_name":"Cliente Demo SA","invoice_number":"A-0001-00000001",
        "reference":"FAC-0001","issue_date":"2026-12-01","amount":"1000.00","currency":"ARS"}]'
```

```powershell
Invoke-RestMethod -Method Post "$API/invoices/import" -Headers $H -ContentType "text/csv" -InFile api/tests/golden/invoices.csv
```

### Pagadores autorizados y certificados de retención

```sh
curl -X POST "$API/customer-payers" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '[{"customer_cuit":"30-11111111-8","payer_cuit":"20-12345678-6","payer_name":"Tercero Demo"}]'

curl -X POST "$API/withholding-certificates" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '[{"customer_cuit":"30-11111111-8","certificate_number":"RET-1","tax_type":"IIBB","amount":"300.00",
        "currency":"ARS","issue_date":"2026-12-01","invoice_number":"A-0001-00000001"}]'
```

`tax_type` es texto libre: el criterio fiscal lo define el estudio contable del cliente.

### Webhook firmado

`X-Signature: ts=<unix>,v1=<hex>`, con `v1 = HMAC_SHA256(WEBHOOK_HMAC_SECRET, "<ts>." + cuerpo_crudo)`. La firma tiene que hacerse sobre **los mismos bytes** que se mandan. Ejemplo en Python, dentro del contenedor:

```sh
docker compose exec -T reconciliador-api python - <<'EOF'
import json, os, time, urllib.request
from app.security import sign
body = json.dumps({
    "event_id": "evt-manual-1", "payment_id": "pay-manual-1", "status": "approved",
    "reference": "FAC-0001", "amount": "1000.00", "currency": "ARS",
    "operation_at": "2026-12-10T10:00:00-03:00",
    "payer": {"cuit": "30111111118"},
}).encode()
ts = int(time.time())
req = urllib.request.Request("http://127.0.0.1:8000/webhooks/payments", data=body, method="POST", headers={
    "Content-Type": "application/json",
    "X-Signature": f"ts={ts},v1={sign(os.environ['WEBHOOK_HMAC_SECRET'].encode(), ts, body)}"})
print(urllib.request.urlopen(req).read().decode())
EOF
```

Solo `status: "approved"` genera un pago. Mandar dos veces el mismo `event_id` no duplica nada.

### Comprobante

```sh
curl -X POST "$API/receipts/ingest?filename=comprobante.pdf" -H "Authorization: Bearer $TOKEN" \
  --data-binary @comprobante.pdf
```

El tipo (PDF, PNG o JPEG) se detecta por el contenido. El mismo archivo dos veces queda `DUPLICATE`.

### Conciliar, consultar y decidir

```sh
curl -X POST "$API/reconcile/run?limit=50" -H "Authorization: Bearer $TOKEN"
curl "$API/summary" -H "Authorization: Bearer $TOKEN"
curl "$API/payments?status=MANUAL_REVIEW&limit=20" -H "Authorization: Bearer $TOKEN"
curl "$API/payments/123" -H "Authorization: Bearer $TOKEN"          # decisiones + auditoría
curl "$API/exceptions?limit=200" -H "Authorization: Bearer $TOKEN"  # las más nuevas primero
curl "$API/invoices?open=true&limit=50" -H "Authorization: Bearer $TOKEN"

curl -X POST "$API/reconciliations/456/approve" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"actor":"Nombre del operador"}'
curl -X POST "$API/reconciliations/456/reverse" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"actor":"Nombre del operador","reason":"Se imputó a la factura equivocada"}'
```

`approve` acepta además `"allocations": [{"invoice_id": 1, "applied": "100.00"}]` para imputar distinto de lo que propuso el motor.

## 6. Configurar n8n

1. Importá los workflows (el error handler primero, para que exista su ID):

   ```sh
   docker compose cp n8n/workflows/. n8n:/tmp/workflows/
   docker compose exec n8n n8n import:workflow --separate --input=/tmp/workflows/
   ```

2. Abrí `http://127.0.0.1:5678` y creá la cuenta de dueño la primera vez.
3. En **Conciliador**: cargá una credencial SMTP en el nodo de mail y una credencial Basic Auth en el formulario «Aprobar conciliación». Cambiá `operaciones@example.com` por la casilla del equipo.
4. En **Error handler**: la misma credencial SMTP y la misma casilla.
5. Activá los dos workflows. El conciliador corre cada 5 minutos; «Ejecutar ahora» lo dispara a mano.

La URL y el token de la API llegan por `RECONCILIADOR_API_URL` y `RECONCILIADOR_API_TOKEN` (definidas en `docker-compose.yml`). n8n no toca la base del conciliador.

## 7. Tests

```sh
docker compose --profile test run --rm --build tests
```

Corre pytest en un contenedor aparte, contra la base y la API levantadas, y exige 100 % de cobertura en los validadores. Los tests HTTP dejan datos sintéticos en la base local, con un sufijo por corrida.

| Archivo | Qué prueba |
|---|---|
| `test_validators.py` | CUIT/CUIL, CBU/CVU y HMAC (100 % de cobertura). |
| `test_engine.py` | Golden set de 23 casos (`golden/engine_cases.json`), aprobación, reversión, monto distinto. |
| `test_webhooks.py` | HMAC inválido, replay, reenvío, ráfaga de 20, workers concurrentes, latencia < 2 s, cargas todo-o-nada. |
| `test_receipts.py` | PDF nativo, OCR, archivos alterados, OCR degradado, gate de acreditación. |
| `test_extraction.py` | Parser de montos y campos, detección de tipo de archivo. |
| `test_db.py` | Migraciones, guardas append-only, restricciones, advisory lock. |
| `test_demo.py` | Pantalla de demo, endpoints de lectura, simulador y `DEMO_MODE`. |

Para sumar un caso al motor: agregalo a `golden/engine_cases.json` con su `expect` (estado, regla, saldos) y volvé a correr la suite.

## 8. Problemas frecuentes

| Síntoma | Causa y arreglo |
|---|---|
| `definilo en .env` al levantar | Falta una variable obligatoria en `.env`. |
| La API no queda `healthy` | `docker compose logs reconciliador-api`: suele ser la clave de la base o una migración. |
| 401 en la pantalla de demo | El token no coincide con `INTERNAL_API_TOKEN`. «Cambiar token» en el riel. |
| «Generar escenario» deshabilitado | `DEMO_MODE` no está en `true`; reiniciá la API después de cambiarlo. |
| 401 en el webhook: firma o ventana | El reloj de quien firma está a más de 300 s, o se firmó otro cuerpo (espacios, orden de claves). Firmá los bytes exactos que mandás. |
| 422 al importar | La respuesta indica la fila y el campo. Ninguna fila entró. |
| En Git Bash, rutas de contenedor raras (`C:/Program Files/...`) | `export MSYS_NO_PATHCONV=1`. |
| n8n no manda mails | Falta la credencial SMTP o el workflow no está activo. El fallo aparece en *Executions*. |

---

Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos
