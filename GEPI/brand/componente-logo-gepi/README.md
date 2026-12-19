# `<gepi-logo>` — logo animado de GEPI Software

Web Component sin dependencias con las animaciones de entrada aprobadas:

| `variant`  | Animación | Duración |
|---|---|---|
| `encastre` *(por defecto)* | La G-llave entra 40u desde la derecha y calza en el marco; el marco cede 2.5u; EPI se revela con un barrido y SOFTWARE entra letra a letra. | ≈ 0.95 s |
| `trazado` | Guías de construcción → contorno tipo plotter → relleno diagonal a 45° → EPI sube → SOFTWARE se barre. | ≈ 0.98 s |
| `atornillando` | La G gira −120° → 0° sobre su centro y asienta con un ajuste mínimo de escala; luego entran EPI y SOFTWARE. | ≈ 1.1 s |
| `inglesa` | Llave inglesa: el marco (mandíbula) cierra 36u sobre la G (tuerca) y el isotipo aprieta girando 18° → 0°. | ≈ 1.1 s |
| `trinquete` | Llave de carraca: el isotipo completo aprieta en 3 clics de 15° con paradas secas. | ≈ 1.05 s |
| `none` | Logo estático. | — |

En `atornillando`, `inglesa` y `trinquete`, EPI entra deslizando suave desde la izquierda y SOFTWARE sube letra a letra, en cuanto la G queda fija.

Solo anima `transform`, `opacity` y `clip-path` (Web Animations API). Marco y llave van dentro de un grupo `.iso`, que permite girar el isotipo completo (`inglesa`, `trinquete`).

## Archivos

- `gepi-logo.js`: el componente. Es lo único que hay que copiar al sitio.
- `gepi-paletas.css`: las paletas de color aprobadas, como clases (opcional).
- `demo.html`: demo con Replay, velocidad, modo debug y contexto de navbar.
- `gepi-logo-piezas.svg`: SVG fuente agrupado por piezas (`#marco`, `#llave`, `#E`, `#P`, `#I`, `#sw-S`…), útil para After Effects, Figma, Lottie o Rive.

## Uso en HTML

```html
<script src="/ruta/gepi-logo.js"></script>

<gepi-logo variant="encastre" style="width:420px; color:#141413"></gepi-logo>
```

- **Tamaño:** se fija con `width` o con `height` (mantiene la proporción 570:256).
- **Color:** hereda `color`. Sobre fondo oscuro usa `color:#fff`.

## Colores y paletas aprobadas

El componente acepta dos variables CSS:

| Variable | Pinta | Por defecto |
|---|---|---|
| `--gepi-ink` | polígono, G y EPI | el `color` heredado |
| `--gepi-software` | SOFTWARE | el mismo que `--gepi-ink` |

```html
<gepi-logo style="--gepi-ink:#0F2537; --gepi-software:#4A6072"></gepi-logo>
```

`gepi-paletas.css` trae las paletas aprobadas como clases. Cada una define `--gepi-bg`, `--gepi-ink` y `--gepi-software`, y aplica fondo y color al contenedor:

```html
<link rel="stylesheet" href="gepi-paletas.css">
<header class="gepi-pal-16"><gepi-logo variant="trazado"></gepi-logo></header>
```

| Clase | Paleta | Fondo | GEPI | SOFTWARE |
|---|---|---|---|---|
| `gepi-pal-8`  | Marfil + Azul Marino Acero | `#F6F5F0` | `#0F2537` | `#4A6072` |
| `gepi-pal-9`  | Gris Perla + Verde Bosque | `#F2F4F3` | `#0E2A22` | `#46635A` |
| `gepi-pal-10` | Arena Cálida + Espresso | `#EFECE6` | `#241B15` | `#6E5D53` |
| `gepi-pal-11` | Papel + Bermellón Monocromo | `#F7F6F2` | `#C83E00` | `#7A2600` |
| `gepi-pal-12` | Azul Eléctrico Profundo + Cian | `#0A192F` | `#F8FAFC` | `#64B5F6` |
| `gepi-pal-13` | Gris Neutro + Índigo + Carbón | `#F3F4F6` | `#1E1B4B` | `#141413` |
| `gepi-pal-14` | Terracota + Crema + Carbón | `#F5EFEA` | `#9A3412` | `#141413` |
| `gepi-pal-16` | Cianotipo + Blanco técnico | `#123A63` | `#F4F7FA` | `#A9C1DA` |

## Atributos

| Atributo | Valores | Por defecto |
|---|---|---|
| `variant` | `encastre` · `trazado` · `atornillando` · `inglesa` · `trinquete` · `none` | `encastre` |
| `trigger` | `load` (al cargar) · `visible` (al entrar en pantalla) · `manual` (solo con `play()`) | `load` |
| `motion` | `auto` (respeta `prefers-reduced-motion`) · `always` | `auto` |
| `speed` | número; `0.5` = mitad de velocidad | `1` |
| `delay` | ms antes de empezar | `0` |
| `label` | texto accesible | `GEPI Software` |
| `debug` | booleano; colorea las piezas y dibuja el contorno original | — |

## API

```js
const logo = document.querySelector('gepi-logo');
logo.play().then(() => console.log('terminó'));   // reinicia siempre desde cero
logo.reset();                                      // cancela y deja el logo estático
logo.addEventListener('gepi-logo-finish', e => console.log(e.detail.variant));
```

## Accesibilidad

Con `motion="auto"`, si el sistema pide reducir movimiento (en Windows: *Efectos de animación* desactivados), la entrada se reemplaza por un fundido de 220 ms sin desplazamientos. Usa `motion="always"` solo para demos o pruebas.

## React / Next.js

```jsx
// cargar una vez en el cliente, p. ej. en el layout
useEffect(() => { import('/ruta/gepi-logo.js'); }, []);
// o:  <Script src="/gepi-logo.js" strategy="afterInteractive" />

<gepi-logo variant="encastre" style={{ width: 420 }} />
```

En TypeScript, declara el elemento en `JSX.IntrinsicElements` (`'gepi-logo': any`).

## Geometría

Viene de `kit-gepi6/svg/gepi-horizontal.svg` y no se redibujó. El isotipo original es un único contorno y se divide en y=84:

- **marco:** la "C" exterior, abierta a la derecha.
- **llave:** la G con el lomo derecho y el remate.

El marco lleva una pestaña de 2u oculta bajo la llave, para que al ensamblar no aparezca una línea fina en la unión.
