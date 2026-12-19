# Product

<!-- impeccable:product-schema 1 -->

> Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos

## Platform

web

## Stack

Static HTML/CSS/JS sin build, servido por FastAPI en `/demo/` (`api/app/static/demo/`). Sin dependencias nuevas ni CDN: tipografías y logo locales para que la demo funcione sin internet.

## Users

- **Primario (confirmado):** alguien de GEPI que proyecta o comparte la pantalla en una reunión con un posible cliente (dueño de pyme, responsable de administración o cobranzas). Tiene que poder contar qué pasó con cada pago en pocos segundos, sin terminal.
- El prospecto mira, no opera. La herramienta real que usaría su operador de cobranzas es el horizonte, no el usuario de hoy.

## Product Purpose

Conciliador automático de transferencias: recibe pagos (webhooks tipo Mercado Pago y comprobantes PDF/imagen), los cruza con facturas abiertas y decide con reglas fijas qué se imputa solo, qué queda parcial y qué va a revisión humana. Éxito de la demo: el prospecto entiende que cada decisión es explicable y que un comprobante no es un cobro.

## Positioning

Rules-first y explicable: cada decisión guarda la regla aplicada, el score (monto 45, identificador 25, pagador 20, ventana 10) y los datos usados. Sin IA en la decisión. Gate de acreditación: un comprobante es un aviso; sin acreditación verificada el pago queda en `PENDING_ACCREDITATION`.

## Operating Context

- Demo en reunión, en pantalla compartida o proyector, con datos sintéticos generados por el simulador (`POST /simulator/scenario`, solo con `DEMO_MODE`).
- Acciones en vivo: generar escenario, conciliar, aprobar una propuesta, revertir una imputación.
- La orquestación diaria (cron, avisos, formulario de aprobación) vive en n8n; la pantalla habla solo con la API.

## Capabilities and Constraints

- Estados canónicos (lista cerrada, no se traducen ni renombran): `RECEIVED`, `EXTRACTED`, `VALIDATED`, `PENDING_ACCREDITATION`, `AUTO_MATCHED`, `MANUAL_MATCHED`, `PARTIAL_MATCH`, `OBSERVED`, `MANUAL_REVIEW`, `FLAGGED_SUSPICIOUS`, `DUPLICATE`, `REVERSED`. La UI los acompaña con las palabras del cliente que da la API (`messages`).
- Montos llegan como texto (`"1234.50"`) y se muestran en formato argentino sin pasar por float.
- Acceso con el token interno (sin usuarios ni roles en el laboratorio).
- No prometer integración bancaria directa ni el SFA como operativo.

## Brand Commitments

- Etiqueta visible siempre: «Prototipo Funcional / Benchmark Interno — Laboratorio GEPI · Datos sintéticos».
- Marca GEPI según `docs/marca.md`: logo de una tinta (`GEPI/brand/kit-gepi6/svg/`, sin redibujar), ámbar nunca dentro del logo, Schibsted Grotesk + Martian Mono, paleta Tinta/Papel/Señal.
- Español rioplatense con voseo, concreto, sin superlativos. Sin ® ni ™.

## Evidence on Hand

- Escenario sintético del simulador (`api/app/simulator.py`) y golden set (`api/tests/golden/`).
- No hay clientes, testimonios, métricas de negocio ni precios: no inventarlos. Datos de GEPI pendientes van como `[PENDIENTE: …]`.

## Product Principles

1. Explicar antes que impresionar: el porqué de cada decisión a la vista.
2. Un comprobante es un aviso, nunca un cobro; la UI no lo disfraza.
3. Que parezca la herramienta real, no un juguete de demo.
4. Laboratorio honesto: datos sintéticos rotulados, sin promesas fuera del contrato.

## Accessibility & Inclusion

Navegación por teclado, contraste suficiente para proyector y versión mobile cuidada (pedido explícito del usuario y de `docs/marca.md`).
