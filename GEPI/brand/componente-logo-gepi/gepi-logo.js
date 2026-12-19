/*!
 * <gepi-logo> · Logo animado GEPI Software (isotipo + EPI + SOFTWARE)
 * Web Component sin dependencias. Script clásico (funciona también desde file://).
 *
 * Atributos
 *   variant  = "encastre" (por defecto) | "trazado" | "atornillando" | "inglesa" | "trinquete" | "none"
 *   trigger  = "load" (por defecto) | "visible" | "manual"     → cuándo se ejecuta
 *   motion   = "auto" (por defecto, respeta prefers-reduced-motion) | "always"
 *   speed    = 1 (por defecto). 0.5 = mitad de velocidad, 2 = doble
 *   delay    = ms de espera antes de empezar (por defecto 0)
 *   label    = texto accesible (por defecto "GEPI Software")
 *   debug    = (booleano) colorea las piezas y dibuja el contorno original encima
 *
 * Métodos:  el.play() → Promise (resuelve al terminar) · el.reset()
 * Evento:   "gepi-logo-finish" al terminar cada ejecución
 * Color:    hereda `color`, o usa variables CSS:
 *             --gepi-ink       → polígono, G y EPI
 *             --gepi-software  → SOFTWARE (por defecto, el mismo que --gepi-ink)
 *           Paletas aprobadas listas en gepi-paletas.css (clases .gepi-pal-8 … .gepi-pal-16).
 * Tamaño:   dale `width` o `height` al elemento.
 *
 * Geometría: kit-gepi6/svg/gepi-horizontal.svg (coordenadas originales, sin redibujar).
 * El isotipo se divide en y=84 en MARCO (C exterior abierta a la derecha) y LLAVE
 * (G + lomo derecho + remate). El marco lleva una pestaña de 2u oculta bajo la llave
 * para que no aparezca línea de costura.
 */
(function () {
  "use strict";
  if (customElements.get("gepi-logo")) return;

  /* ---------------- Geometría ---------------- */
  const ISO   = "M112 6 L226 52 L250 150 L231.53 185.53 L214 168 L214 128 L128 128 L128 154 L188 154 L188 190 L98 190 L64 156 L64 102 L98 68 L168 68 L190 90 L214 84 L178 44 L84 44 L40 88 L40 170 L84 214 L160 214 L195.63 249.63 L58 228 L6 112 Z";
  const MARCO = "M6 112 L112 6 L226 52 L234.33 86 L214 86 L214 84 L178 44 L84 44 L40 88 L40 170 L84 214 L160 214 L195.63 249.63 L58 228 Z";
  const LLAVE = "M214 84 L233.84 84 L250 150 L231.53 185.53 L214 168 L214 128 L128 128 L128 154 L188 154 L188 190 L98 190 L64 156 L64 102 L98 68 L168 68 L190 90 Z";
  const EPI = [
    ["E", "translate(282 36) scale(1.5)", "M0 0 H70 V22 H22 V39 H60 V61 H22 V78 H70 V100 H0 Z"],
    ["P", "translate(411 36) scale(1.5)", "M0 0 H72 V62 H22 V100 H0 Z M22 22 H50 V40 H22 Z"],
    ["I", "translate(543 36) scale(1.5)", "M0 0 H22 V100 H0 Z"],
  ];
  const SW = [
    "M307.80 206.30 L282.30 206.30 L282.30 209.70 L307.80 209.70 Z M282.30 206.30 L282.30 218.20 L285.70 218.20 L285.70 206.30 Z M282.30 218.20 L307.80 218.20 L307.80 214.80 L282.30 214.80 Z M304.40 214.80 L304.40 226.70 L307.80 226.70 L307.80 214.80 Z M307.80 223.30 L282.30 223.30 L282.30 226.70 L307.80 226.70 Z",
    "M320.57 209.70 L346.07 209.70 L346.07 206.30 L320.57 206.30 Z M342.67 206.30 L342.67 226.70 L346.07 226.70 L346.07 206.30 Z M346.07 223.30 L320.57 223.30 L320.57 226.70 L346.07 226.70 Z M323.97 226.70 L323.97 206.30 L320.57 206.30 L320.57 226.70 Z",
    "M362.24 226.70 L362.24 206.30 L358.84 206.30 L358.84 226.70 Z M358.84 209.70 L384.34 209.70 L384.34 206.30 L358.84 206.30 Z M358.84 218.20 L379.24 218.20 L379.24 214.80 L358.84 214.80 Z",
    "M397.11 209.70 L422.61 209.70 L422.61 206.30 L397.11 206.30 Z M408.16 206.30 L408.16 226.70 L411.56 226.70 L411.56 206.30 Z",
    "M434.94 206.91 L441.52 227.14 L444.75 226.09 L438.18 205.86 Z M443.44 227.26 L450.39 212.27 L447.31 210.84 L440.35 225.83 Z M445.88 212.27 L452.83 227.26 L455.92 225.83 L448.96 210.84 Z M454.75 227.14 L461.33 206.91 L458.09 205.86 L451.52 226.09 Z",
    "M475.86 227.35 L488.76 207.50 L485.91 205.65 L473.01 225.50 Z M484.06 207.50 L496.96 227.35 L499.81 225.50 L486.91 205.65 Z M477.91 220.75 L494.91 220.75 L494.91 217.35 L477.91 217.35 Z",
    "M515.33 226.70 L515.33 206.30 L511.93 206.30 L511.93 226.70 Z M511.93 209.70 L537.43 209.70 L537.43 206.30 L511.93 206.30 Z M534.03 206.30 L534.03 218.20 L537.43 218.20 L537.43 206.30 Z M537.43 214.80 L511.93 214.80 L511.93 218.20 L537.43 218.20 Z M519.79 217.04 L536.27 227.34 L538.07 224.46 L521.59 214.16 Z",
    "M575.70 206.30 L550.20 206.30 L550.20 209.70 L575.70 209.70 Z M550.20 206.30 L550.20 226.70 L553.60 226.70 L553.60 206.30 Z M550.20 226.70 L575.70 226.70 L575.70 223.30 L550.20 223.30 Z M550.20 218.20 L570.60 218.20 L570.60 214.80 L550.20 214.80 Z",
  ];
  const GUIDES_H = [6, 36, 186, 249.6];   // bordes sup/inf del isotipo y de EPI
  const GUIDES_V = [22, 266, 282, 576];   // bordes izq/der del isotipo y de EPI

  const ST = 'fill="none" stroke="currentColor" stroke-width="1" vector-effect="non-scaling-stroke"';
  let gi = 0;
  const GUIDES =
    GUIDES_H.map(y => `<g class="guide h" data-i="${gi++}"><rect x="16" y="${y - 0.5}" width="570" height="1" fill="currentColor"/></g>`).join("") +
    GUIDES_V.map(x => `<g class="guide v" data-i="${gi++}"><rect x="${x - 0.5}" y="0" width="1" height="256" fill="currentColor"/></g>`).join("");

  const TEMPLATE = `
<style>
  :host{display:inline-block;width:240px;aspect-ratio:570/256;line-height:0;color:inherit;vertical-align:middle}
  :host([hidden]){display:none}
  svg{display:block;width:100%;height:100%;overflow:visible;color:var(--gepi-ink)}   /* sin variable → hereda color */
  .s path{fill:var(--gepi-software,currentColor)}
  g{transform-box:fill-box;transform-origin:50% 50%}
  .guide.h{transform-origin:0 50%}
  .guide.v{transform-origin:50% 0}
  .build,.iso-full{display:none}
  :host([variant="trazado"]) .build,:host([variant="trazado"]) .iso-full{display:inline}
  :host([variant="trazado"]) .split{display:none}
  .guide,.iso-outline,.Lo{opacity:0}
  .pending{visibility:hidden}
  .ghost{display:none}
  :host([debug]) .ghost{display:inline}
  :host([debug]) .piece path{fill-opacity:.55;stroke:currentColor;stroke-width:1.25;vector-effect:non-scaling-stroke}
  :host([debug]) .marco{color:#C8553D}
  :host([debug]) .llave{color:#2E6FBA}
  :host([debug]) .iso-full{color:#7A5BB5}
  :host([debug]) .L{color:#3A8F5C}
  :host([debug]) .s{color:#B08A2E}
  :host([debug]) .s path{fill:currentColor}
</style>
<svg viewBox="16 0 570 256" role="img" part="svg">
  <title></title>
  <g class="build guides">${GUIDES}</g>
  <g class="build iso-outline"><path transform="translate(16 0)" d="${ISO}" ${ST}/></g>
  ${EPI.map(([n, t, d], i) => `<g class="build Lo" data-i="${i}"><path transform="${t}" d="${d}" ${ST}/></g>`).join("")}
  <g class="piece iso-full"><path transform="translate(16 0)" d="${ISO}" fill="currentColor"/></g>
  <g class="split iso">
    <g class="piece marco"><path transform="translate(16 0)" d="${MARCO}" fill="currentColor"/></g>
    <g class="piece llave"><path transform="translate(16 0)" d="${LLAVE}" fill="currentColor"/></g>
  </g>
  ${EPI.map(([n, t, d], i) => `<g class="piece L ${n}" data-i="${i}"><path transform="${t}" d="${d}" fill="currentColor" fill-rule="evenodd"/></g>`).join("")}
  <g class="sw">${SW.map((d, i) => `<g class="piece s" data-i="${i}"><path d="${d}" fill="currentColor"/></g>`).join("")}</g>
  <g class="ghost"><path transform="translate(16 0)" d="${ISO}" fill="none" stroke="#E0245E" stroke-width="1.5" stroke-dasharray="5 4" vector-effect="non-scaling-stroke"/></g>
</svg>`;

  /* ---------------- Curvas ---------------- */
  const EASE = {
    out:  "cubic-bezier(.16,1,.3,1)",   // desaceleración limpia
    firm: "cubic-bezier(.55,0,.1,1)",   // empuje firme con frenado seco
    io:   "cubic-bezier(.65,0,.35,1)",
    ui:   "cubic-bezier(.2,0,0,1)",
    plot: "cubic-bezier(.45,0,.25,1)",
    snap: "cubic-bezier(.7,0,.25,1)",   // golpe corto (clic de trinquete)
  };

  /* Entrada común de EPI + SOFTWARE a partir del instante t (ms) — usada por las variantes mecánicas */
  const wordmark = t => [
    [".L", [{ opacity: 0, transform: "translateX(-12px)" }, { opacity: 1, transform: "translateX(0)" }], 320, i => t + i * 45, EASE.out],
    [".s", [{ opacity: 0, transform: "translateY(5px)" }, { opacity: 1, transform: "translateY(0)" }], 260, i => t + 80 + i * 16, EASE.out],
  ];

  /* ---------------- Coreografías (ms, unidades del viewBox) ----------------
     Cada paso: [selector, keyframes, duración, retardo(el, índice), easing, fill]          */
  const PLANS = {
    /* 01 · Encastre / Llave  —  ≈ 0.95 s
       la G entra 40u desde la derecha y calza a los 560ms; el marco cede 2.5u (golpe) */
    encastre: [
      [".marco", [{ opacity: 0, transform: "scale(.985)" }, { opacity: 1, transform: "scale(1)" }], 240, () => 0, EASE.out],
      [".marco", [{ transform: "translateX(0)" }, { transform: "translateX(-2.5px)", offset: .3 }, { transform: "translateX(0)" }], 170, () => 560, "ease-out", "none"],
      [".llave", [{ opacity: 0, transform: "translateX(40px)" }, { opacity: 1, offset: .3 }, { opacity: 1, transform: "translateX(0)" }], 480, () => 80, EASE.firm],
      [".L", [{ clipPath: "inset(0 100% 0 0)", transform: "translateX(-8px)" }, { clipPath: "inset(0 0 0 0)", transform: "translateX(0)" }], 280, i => 540 + i * 45, EASE.ui],
      [".s", [{ opacity: 0, transform: "translateY(5px)" }, { opacity: 1, transform: "translateY(0)" }], 200, i => 640 + i * 18, EASE.ui],
    ],

    /* 02 · Trazado arquitectónico  —  ≈ 0.98 s
       guías → contorno (plotter) → relleno diagonal 45° → EPI sube → SOFTWARE barrido */
    trazado: [
      [".guide.h", [
        { opacity: .3, transform: "scaleX(0)", easing: EASE.io },
        { opacity: .3, transform: "scaleX(1)", offset: .32 },
        { opacity: .3, transform: "scaleX(1)", offset: .68 },
        { opacity: 0,  transform: "scaleX(1)" }], 940, i => i * 30, "linear"],
      [".guide.v", [
        { opacity: .3, transform: "scaleY(0)", easing: EASE.io },
        { opacity: .3, transform: "scaleY(1)", offset: .32 },
        { opacity: .3, transform: "scaleY(1)", offset: .68 },
        { opacity: 0,  transform: "scaleY(1)" }], 940, i => i * 30, "linear"],   // data-i continúa 4…7
      [".iso-outline", [
        { opacity: 1, clipPath: "inset(0 0 100% 0)", easing: EASE.plot },
        { opacity: 1, clipPath: "inset(0 0 0 0)", offset: .45 },
        { opacity: 1, clipPath: "inset(0 0 0 0)", offset: .7 },
        { opacity: 0, clipPath: "inset(0 0 0 0)" }], 820, () => 80, "linear"],
      [".Lo", [
        { opacity: 1, clipPath: "inset(0 100% 0 0)", easing: EASE.plot },
        { opacity: 1, clipPath: "inset(0 0 0 0)", offset: .45 },
        { opacity: 1, clipPath: "inset(0 0 0 0)", offset: .7 },
        { opacity: 0, clipPath: "inset(0 0 0 0)" }], 720, i => 170 + i * 55, "linear"],
      [".iso-full", [
        { clipPath: "polygon(-100% 0,0% 0,-100% 100%,-200% 100%)" },
        { clipPath: "polygon(-100% 0,200% 0,100% 100%,-200% 100%)" }], 340, () => 420, EASE.io],
      [".L", [{ clipPath: "inset(100% 0 0 0)" }, { clipPath: "inset(0 0 0 0)" }], 260, i => 560 + i * 45, EASE.io],
      [".sw", [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }], 280, () => 700, EASE.io],
    ],

    /* 03 · Atornillando  —  ≈ 1.1 s
       la G gira −120° → 0° sobre su centro y asienta con un ajuste de escala mínimo */
    atornillando: [
      [".marco", [{ opacity: 0, transform: "scale(.985)" }, { opacity: 1, transform: "scale(1)" }], 240, () => 0, EASE.out],
      [".llave", [
        { opacity: 0, transform: "rotate(-120deg) scale(.92)", easing: "cubic-bezier(.25,.6,.3,1)" },
        { opacity: 1, offset: .18 },
        { transform: "rotate(-3deg) scale(1.01)", offset: .84, easing: "cubic-bezier(.4,0,.2,1)" },
        { opacity: 1, transform: "rotate(0deg) scale(1)" }], 680, () => 60, "linear"],
      ...wordmark(680),
    ],

    /* 04 · Llave inglesa · apriete  —  ≈ 1.1 s
       la G (tuerca) está girada 18°; el marco (mandíbula) cierra 36u y todo el isotipo aprieta a 0° */
    inglesa: [
      [".llave", [{ opacity: 0 }, { opacity: 1 }], 180, () => 0, "linear"],
      [".marco", [{ opacity: 0, transform: "translateX(-36px)" }, { opacity: 1, offset: .35 }, { opacity: 1, transform: "translateX(0)" }], 340, () => 60, EASE.firm],
      [".iso", [{ transform: "rotate(18deg)" }, { transform: "rotate(0deg)" }], 320, () => 400, "cubic-bezier(.6,0,.15,1)"],
      ...wordmark(680),
    ],

    /* 05 · Trinquete (llave de carraca)  —  ≈ 1.05 s
       el isotipo completo aprieta en 3 clics de 15° con paradas secas */
    trinquete: [
      [".iso", [{ opacity: 0 }, { opacity: 1 }], 160, () => 0, "linear"],
      [".iso", [
        { transform: "rotate(-45deg)", easing: EASE.snap },
        { transform: "rotate(-30deg)", offset: .185 },
        { transform: "rotate(-30deg)", offset: .333, easing: EASE.snap },
        { transform: "rotate(-15deg)", offset: .518 },
        { transform: "rotate(-15deg)", offset: .667, easing: EASE.snap },
        { transform: "rotate(0deg)",   offset: .852 },
        { transform: "rotate(0deg)" }], 510, () => 100, "linear"],
      ...wordmark(600),
    ],
  };
  /* prefers-reduced-motion: fundido único, sin desplazamientos */
  const REDUCED = [[".piece", [{ opacity: 0 }, { opacity: 1 }], 220, () => 0, "linear"]];

  const mqReduce = window.matchMedia ? matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };

  class GepiLogo extends HTMLElement {
    static get observedAttributes() { return ["variant", "label"]; }

    constructor() {
      super();
      this._root = this.attachShadow({ mode: "open" });
      this._root.innerHTML = TEMPLATE;
      this._svg = this._root.querySelector("svg");
      this._anims = [];
    }

    connectedCallback() {
      this._applyLabel();
      const trigger = this.getAttribute("trigger") || "load";
      if (trigger === "load") {
        this._svg.classList.add("pending");            // evita el parpadeo del logo completo antes de animar
        requestAnimationFrame(() => this.play());
      } else if (trigger === "visible" && "IntersectionObserver" in window) {
        this._svg.classList.add("pending");
        this._io = new IntersectionObserver(entries => {
          if (entries.some(e => e.isIntersecting)) { this._io.disconnect(); this._io = null; this.play(); }
        }, { threshold: 0.35 });
        this._io.observe(this);
      }
      // "manual": se muestra estático hasta que se llame a play()
    }

    disconnectedCallback() {
      if (this._io) { this._io.disconnect(); this._io = null; }
      this.reset();
    }

    attributeChangedCallback(name) {
      if (name === "label") this._applyLabel();
      if (name === "variant") this.reset();
    }

    /** true si hay que reducir el movimiento (respeta la preferencia salvo motion="always") */
    get reducedMotion() {
      return this.getAttribute("motion") !== "always" && mqReduce.matches;
    }

    /** Ejecuta (o reinicia) la animación. Devuelve una Promise que resuelve al terminar. */
    play() {
      this.reset();
      this._svg.classList.remove("pending");
      const variant = this.getAttribute("variant") || "encastre";
      const plan = this.reducedMotion ? REDUCED : PLANS[variant];
      if (!plan || typeof this._svg.animate !== "function") return Promise.resolve();

      const speed = parseFloat(this.getAttribute("speed")) || 1;
      const t = ms => ms / speed;
      const base = parseFloat(this.getAttribute("delay")) || 0;

      for (const [sel, kf, dur, delayFn, easing, fill] of plan) {
        this._root.querySelectorAll(sel).forEach((el, n) => {
          if (getComputedStyle(el).display === "none") return;
          const i = el.dataset.i != null ? +el.dataset.i : n;
          this._anims.push(el.animate(kf, {
            duration: t(dur),
            delay: base + t(delayFn(i)),
            easing,
            fill: fill || "backwards",
          }));
        });
      }
      const run = this._anims.slice();
      return Promise.all(run.map(a => a.finished)).then(() => {
        this.dispatchEvent(new CustomEvent("gepi-logo-finish", { bubbles: true, composed: true, detail: { variant } }));
      }, () => { /* cancelada por un replay: no se emite el evento */ });
    }

    /** Cancela cualquier animación en curso y deja el logo en su estado final estático. */
    reset() {
      this._anims.forEach(a => a.cancel());
      this._anims = [];
    }

    _applyLabel() {
      const label = this.getAttribute("label") || "GEPI Software";
      this._svg.setAttribute("aria-label", label);
      this._svg.querySelector("title").textContent = label;
    }
  }

  customElements.define("gepi-logo", GepiLogo);
})();
