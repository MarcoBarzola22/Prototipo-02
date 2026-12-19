# GEPI · Guía de uso rápida — Completa (isotipo + EPI + SOFTWARE)

## Concepto
La G de GEPI es el isotipo: un polígono irregular con la G tallada en espacio negativo y un remate diagonal en la esquina inferior derecha. EPI sigue en el mismo lenguaje cuadrado.

## Color
- Tinta: **#141413** (RGB 20, 20, 19). Fondo: blanco **#FFFFFF**.
- Reverso: blanco sobre #141413 (`svg/*-white.svg`).
- Una sola tinta: `svg/*-black.svg` o `svg/*-mono-141413.svg`.

## Archivos
- `svg/` maestros y variantes (símbolo, horizontal, negro, blanco, mono, cuadrado, favicon, app-icon).
- `png/` exportaciones raster transparentes.
- `web/` favicon.ico, iconos PWA, webmanifest y snippet para el `<head>`.
- `presentacion/` presentación en HTML y diapositivas PNG.

## Zona de protección
Alrededor del logo, al menos el ancho de la barra de la E (≈ 1/8 de la altura del isotipo).

## Tamaños mínimos
- Isotipo solo: 16 px en pantalla (probar el favicon antes de publicar), 6 mm en impreso.
- Logo horizontal: 96 px de ancho en pantalla, 25 mm en impreso. Por debajo de eso, usar solo el isotipo.

## Usos incorrectos
No deformar, no rotar, no añadir sombras ni degradados, no cambiar el color, no recolocar el isotipo respecto a EPI, no usarlo sobre fondos con poco contraste.

## Pendientes
Búsqueda de marca registrada profesional; los textos son contornos construidos a mano (no es una fuente).

## Variante reforzada (tamaños de navbar)
- `svg/gepi-horizontal-reforzado*.svg` (color, `-black`, `-white`, `-mono-141413`): el logo horizontal completo con +0.5u de trazo en SOFTWARE. Geometría idéntica al maestro.
- Usar entre ~56 y ~110 px de alto (headers, pies). Por debajo, SOFTWARE no se lee: usar solo el isotipo. Por encima (portadas, impresos), usar el maestro sin reforzar.
- Sin PNG todavía; exportar desde el SVG si hace falta.

## Favicon
`web/favicon.svg` es el isotipo original en #141413 con la G en espacio negativo (igual a `svg/gepi-simbolo-favicon.svg`). Sobre pestañas oscuras el fondo se ve a través de la G; si hace falta, usar `svg/gepi-simbolo-white.svg`.
