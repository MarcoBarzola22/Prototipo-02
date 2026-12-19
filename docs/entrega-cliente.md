# Qué falta para entregarlo a un cliente

> **Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos**

Este repo es un prototipo de laboratorio: datos sintéticos, webhooks simulados y ningún banco conectado. Esta lista separa lo que ya está probado de lo que hace falta para operar con un cliente real (Hitos 2 y 3 del [context pack](prototipo-02-conciliador-context.md), §1). Los módulos opcionales están en [`modulos.md`](modulos.md).

## Ya está probado en el laboratorio

- Motor rules-first determinista y explicable, con golden set de 23 casos.
- Idempotencia: reenvíos y ráfagas concurrentes con 0 duplicados contables.
- Validadores CUIT/CUIL y CBU/CVU con 100 % de cobertura.
- Webhook con HMAC y anti-replay, respuesta < 2 s.
- Gate de acreditación: un comprobante no mueve saldos.
- Auditoría append-only y reversión por asiento compensatorio.
- Orquestación con n8n (cron, avisos, aprobación humana, Error Workflow).
- Pantalla de demo para mostrar cada decisión.

## Falta: técnico

| Tema | Qué hay que hacer |
|---|---|
| **Fuentes reales de cobro** | Webhook productivo con la firma real del proveedor y consulta del pago por API; extractos o CSV del banco del cliente; reportes de liquidación. Se define con el cliente qué fuente cuenta como acreditación verificada. |
| **Facturas del ERP** | Adaptador para traer las facturas abiertas del ERP del cliente y, si lo pide, devolver las imputaciones. |
| **Comprobantes reales** | Plantillas de extracción por banco o billetera, calibradas con comprobantes anonimizados del cliente; revisar el umbral de OCR con esos datos. |
| **Usuarios y roles** | Login real; reemplazar el token de servicio en la pantalla. Cada aprobación o reversión firmada por un usuario identificado. |
| **Deploy** | VPS con Caddy y HTTPS según [`vps.md`](vps.md), sin puertos internos expuestos ni `/metrics`. n8n con `N8N_SECURE_COOKIE` activo detrás de HTTPS. |
| **Secretos** | Secretos propios por instalación, fuera del repo, con rotación definida. El `.env` de laboratorio no se reutiliza. |
| **Backups** | Backup diario de PostgreSQL, cifrado y fuera del servidor, con prueba de restauración documentada. |
| **Monitoreo** | Alertas de servicio caído, cola trabada (DLQ con trabajos) y excepciones viejas; logs sin PII. |
| **Apagar el modo demo** | `DEMO_MODE=false`: el simulador no existe en una instalación de cliente. |
| **Carga** | Prueba con el volumen real del cliente; recién ahí decidir pool de conexiones o Redis. |

## Falta: proceso con el cliente

| Tema | Qué hay que acordar |
|---|---|
| **Política del gate** | Qué pasa con la mercadería o el crédito mientras un pago está `PENDING_ACCREDITATION`. El sistema no lo libera solo; el cliente define su política. |
| **Parámetros del motor** | Tolerancia de redondeo, límite de facturas para 1:N, umbral de score. Hoy son valores de referencia. |
| **Criterio fiscal** | Qué retenciones y percepciones se aceptan para explicar una diferencia. Lo define el estudio contable del cliente. |
| **Datos personales** | Encuadre según Ley 25.326 y la AAIP, incluidas transferencias internacionales si se usa algún servicio fuera del país. Lo define el estudio legal del cliente. |
| **Retención de datos** | Plazo de guarda de comprobantes y auditoría (por ejemplo, hasta 10 años según la Ley 11.683), con criterio del estudio contable. |
| **Prueba piloto** | Correr en paralelo con el proceso actual sobre datos anonimizados del cliente y comparar resultados antes de confiar en el auto-match. |
| **Capacitación** | Operadores: revisar excepciones, aprobar y revertir. Supervisores: leer el expediente y la auditoría. |
| **Propiedad** | Código, infraestructura, dominio y cuentas a nombre del cliente. |
| **Soporte** | Canal, horario y tiempos de respuesta: `[PENDIENTE: canal de contacto de GEPI]`. |
| **Importes** | `[PENDIENTE: importes de los servicios de GEPI]`. |

## Exclusiones contractuales

Van en toda propuesta (context pack, §1):

1. GEPI no garantiza acreditación ni responde por mercadería o crédito liberados solo con un comprobante sin confirmación bancaria o de API.
2. Altas de Interbanking, firmas bancarias o cambios de terceros no son imputables a GEPI y se cotizan aparte.
3. Los criterios fiscales (retenciones y percepciones de ARCA o rentas) y el encuadre legal de los datos corresponden al estudio contable y legal del cliente.
4. El solver exacto 1:N se acota por parámetro (hasta 15 facturas abiertas); carteras mayores pasan a heurística asistida.

No se ofrece integración bancaria directa ni APIs bancarias abiertas. El Sistema de Finanzas Abiertas (SFA) no tiene todavía una reglamentación técnica operativa.

---

Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos
