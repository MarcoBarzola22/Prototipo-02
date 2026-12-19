# Marca: logo, colores y tipografía

Leelo antes de tocar cualquier pantalla o salida visible. Las reglas globales están en `AGENTS.md`.

**Archivos (usalos, no los redibujes ni los recrees):**
- `GEPI/brand/kit-gepi6/svg/`: maestros (`gepi-horizontal*.svg`, `gepi-horizontal-reforzado*.svg`, `gepi-simbolo*.svg`).
- `GEPI/brand/kit-gepi6/png/`: rasters. Ojo: `08-marca-y-logo.md` cita una carpeta `logo/` que no existe; los PNG están acá.
- `GEPI/brand/kit-gepi6/web/`: favicon, íconos PWA, `site.webmanifest`, `head-snippet.html`.
- `GEPI/brand/componente-logo-gepi/gepi-logo.js`: logo animado `<gepi-logo>`, con `motion="auto"` para respetar `prefers-reduced-motion`.

**Logo de una sola tinta:** #141413 sobre fondo claro, o blanco sobre #141413 / #161615. El ámbar **nunca** va dentro del logo. Las paletas de color de `gepi-paletas.css` **no se usan** en este prototipo salvo que el equipo lo decida de forma explícita.

**Reglas de uso:**
- Zona de protección: al menos ≈ 1/8 de la altura del isotipo (el ancho de la barra de la E).
- Mínimos: isotipo 16 px (6 mm impreso); horizontal 96 px de ancho (25 mm). Por debajo de eso, solo el isotipo.
- Variante reforzada entre ~56 y ~110 px de alto (headers y pies). Por encima, el maestro.
- **Prohibido:** deformar, rotar, agregar sombras o degradados, cambiar el color, mover el isotipo respecto de EPI, o usarlo sobre fondos con poco contraste.

**Paleta de interfaz:**

| Token | Hex | Uso |
|---|---|---|
| Tinta | `#141413` | Logo y texto principal |
| Papel | `#F4F4F1` | Fondo claro |
| Blanco | `#FFFFFF` | Fondo del logo, superficies |
| Tinta suave | `#55554F` | Texto secundario |
| Tablero | `#161615` | Secciones oscuras |
| Señal | `#F5C84B` | Acento único: estado activo, etiquetas, CTA **sobre oscuro** |
| Señal oscura | `#87640E` | Ámbar legible **sobre claro** |

**Tipografía:** Schibsted Grotesk (títulos y texto) + Martian Mono (etiquetas técnicas, montos, IDs, estados).
**Estética:** plano técnico de ingeniería, sobria, con buen contraste, navegación por teclado y versión mobile cuidada.
