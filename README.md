<p>
  <img src="GEPI/brand/kit-gepi6/svg/gepi-horizontal.svg" alt="GEPI" width="200">
</p>

> **Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos**
>
> No es un producto en producción ni usa datos de clientes reales. Todos los CUIT, CBU, nombres y montos del repo son sintéticos.

# Prototipo #02 · Conciliador Automático de Transferencias

Recibe pagos (webhooks con estructura tipo Mercado Pago y comprobantes PDF o imagen), los cruza con facturas abiertas y decide con reglas fijas y explicables: qué se imputa solo, qué queda parcial y qué va a revisión humana. Cada decisión guarda la regla aplicada, el score y los datos usados. No hay IA en la decisión.

**Un comprobante es un aviso, nunca una prueba de cobro.** Un pago que solo tiene comprobante queda en `PENDING_ACCREDITATION` hasta que entra la acreditación verificada; recién ahí se imputa.

## En cinco minutos

```sh
cp .env.example .env        # reemplazá cada "cambiar"; para la demo, DEMO_MODE=true
docker compose up -d --build
```

Abrí `http://127.0.0.1:8000/demo/`, pegá el `INTERNAL_API_TOKEN` y tocá **Generar escenario**. Elegí un pago para ver en qué regla cortó el motor, el score y la auditoría.

```sh
docker compose --profile test run --rm --build tests    # 114 tests, 100 % en validadores
```

## Documentación

| Documento | Para qué |
|---|---|
| [Guía de uso](docs/guia-de-uso.md) | Paso a paso: `.env`, levantar, la demo, cargar datos por API, firmar webhooks, n8n, tests y problemas frecuentes. |
| [Arquitectura](docs/arquitectura.md) | Componentes, frontera n8n/FastAPI, flujos, motor y scoring, estados, modelo de datos, garantías y seguridad. |
| [Módulos](docs/modulos.md) | Qué mejorar (con la medición del OCR) y qué módulos suman para ampliar el prototipo. |
| [Qué falta para un cliente](docs/entrega-cliente.md) | Lo técnico y lo contractual que hace falta antes de operar con datos reales. |
| [Context pack](docs/prototipo-02-conciliador-context.md) | Contrato de dominio: alcance, reglas, estados, exclusiones. Es la fuente de verdad. |
| [QA](docs/qa.md) · [VPS](docs/vps.md) · [Marca](docs/marca.md) | Definición de terminado, despliegue y uso de la marca. |
| [AGENTS.md](AGENTS.md) | Reglas para cualquier persona o agente que trabaje en el repo. |

## Cómo está armado

| Servicio | Qué hace |
|---|---|
| `reconciliador-api` (FastAPI) | Decide. HMAC y anti-replay, deduplicación, validadores CUIT/CBU/CVU, OCR local, motor rules-first y toda escritura contable. Sirve la pantalla de demo en `/demo/`. |
| `postgres` | Fuente de verdad: idempotencia, concurrencia y auditoría append-only. |
| `n8n` + `n8n-runners` | Orquesta: cron, avisos, aprobación humana y Error Workflow. Nunca decide un match ni calcula montos. |

Puertos publicados solo en `127.0.0.1`: API en `8000` y n8n en `5678`. PostgreSQL no se publica.

## Exclusiones contractuales

1. GEPI no garantiza acreditación ni responde por mercadería o crédito liberados solo con un comprobante sin confirmación bancaria o de API.
2. Altas de Interbanking, firmas bancarias o cambios de terceros no son imputables a GEPI y se cotizan aparte.
3. Los criterios fiscales (retenciones y percepciones de ARCA o rentas) y el encuadre legal de los datos corresponden al estudio contable y legal del cliente.
4. El solver exacto 1:N se acota por parámetro (hasta 15 facturas abiertas); carteras mayores pasan a heurística asistida.

Este prototipo no integra bancos de forma directa ni usa APIs bancarias abiertas. El Sistema de Finanzas Abiertas (SFA) no tiene todavía una reglamentación técnica operativa.

## Contacto

[PENDIENTE: canal de contacto de GEPI]

---

Las fuentes Schibsted Grotesk y Martian Mono de la pantalla de demo se distribuyen bajo la SIL Open Font License (`api/app/static/demo/fonts/`).

Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos
