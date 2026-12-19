---
version: 1
slug: "api-app-static-demo-index-html"
primary_target: "api/app/static/demo/index.html"
related_targets: []
---

# Superficie: pantalla de demo del conciliador (/demo/)

Modo: Operate. Público: alguien de GEPI mostrando a un prospecto en reunión (pantalla compartida o proyector). Tarea: contar en pocos segundos qué decidió el motor con cada pago y por qué; operar en vivo (generar escenario, conciliar, aprobar, revertir). Restricciones: estados canónicos sin traducir, montos desde texto, etiqueta de laboratorio siempre visible, marca según docs/marca.md, sin CDN.

## Direction contract

THESIS: La decisión es el producto: cada pago abre un expediente que muestra en qué paso de la cascada cortó el motor, el desglose del score y el rastro de auditoría. Rechaza el tablero de KPIs con gráficos de torta que no explica nada.

OWN-WORLD: Plano técnico de ingeniería. Riel de navegación en Tinta #141413 con selección en Señal #F5C84B; área de trabajo en Papel #F4F4F1; expediente en Blanco con regla de 1px Tinta. Bordes rectos de 1–1,5px, sin radios ni sombras blandas. Schibsted Grotesk para texto y títulos, Martian Mono para estados, montos, IDs y rótulos en versalitas. Colores de estado solo donde significan (verde imputado, ámbar oscuro #87640E parcial/revisión, rojo sospechoso, azul pizarra esperando acreditación).

STORY: El presentador genera el escenario, concilia, y abre pagos: el prospecto ve que cada imputación tiene una regla, un score y datos, que un comprobante no imputa hasta acreditarse y que lo dudoso llega a una persona, que aprueba o revierte sin borrar nada.

FIRST VIEWPORT: Franja superior de laboratorio. Riel izquierdo 220px: logo GEPI, vistas Resumen/Pagos/Excepciones/Facturas con contadores. Arriba del área de trabajo, barra de tres pasos (1 Generar escenario, 2 Conciliar, 3 Revisar excepciones) con la acción primaria en el paso activo. Centro: tabla de pagos con filtros por estado. Derecha 480px: expediente fijo del pago seleccionado.

FORM: Lista + expediente de la decisión, posición 1 de mi lista, con la barra de actos de la posición 6 incorporada. seed:dfc64d89dfc6f4fa. Movimiento firma: la cascada de 7 reglas como fila de detentes donde el que cortó se llena en Señal.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
