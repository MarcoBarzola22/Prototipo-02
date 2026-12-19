// Regenera los PNG de redes desde los SVG del kit:  node generar.mjs
import { readFileSync, writeFileSync, mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join, resolve, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import assert from 'node:assert';

const CHROME = process.env.CHROME ?? 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const TINTA = '#141413', BLANCO = '#FFFFFF';
const dir = dirname(fileURLToPath(import.meta.url));
const paths = (f) => readFileSync(resolve(dir, '../kit-gepi6/svg', f), 'utf8').match(/<path[^>]*\/>/g).join('');

const full = paths('gepi-horizontal.svg');
const nombre = full.match(/<path[^>]*\/>/g).slice(0, 4).join(''); // isotipo + E, P, I (sin SOFTWARE)
// box = contorno real del dibujo: [x, y, ancho, alto]
const V = {
  isotipo:  { d: paths('gepi-simbolo.svg').replace(/ fill="[^"]*"/g, ''), box: [6, 6, 244, 243.63] },
  nombre:   { d: nombre, box: [22, 6, 554, 243.63] },
  software: { d: full, box: [22, 6, 554, 243.63] },
};
// SOFTWARE engrosado para avatar, donde se ve chico
const reforzado = readFileSync(resolve(dir, '../kit-gepi6/svg/gepi-horizontal-reforzado.svg'), 'utf8')
  .replace(/^[\s\S]*?<\/title>|<\/svg>\s*$/g, '').replaceAll(TINTA, 'currentColor');

// logoW = ancho del logo en px, centrado en el lienzo
function svg(v, W, H, logoW, ink, bg, d = V[v].d) {
  const [x, y, w, h] = V[v].box, s = logoW / w;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">` +
    (bg ? `<rect width="${W}" height="${H}" fill="${bg}"/>` : '') +
    `<g transform="translate(${(W - logoW) / 2} ${(H - h * s) / 2}) scale(${s}) translate(${-x} ${-y})" fill="${ink}" color="${ink}">${d}</g></svg>`;
}

const tmp = mkdtempSync(join(tmpdir(), 'gepi-'));
function png(out, W, H, markup) {
  const html = join(tmp, 'p.html'), file = resolve(dir, out);
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(html, `<style>html,body{margin:0;overflow:hidden}svg{display:block}</style>${markup}`);
  execFileSync(CHROME, ['--headless', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1',
    '--default-background-color=00000000', `--user-data-dir=${join(tmp, 'u')}`,
    `--window-size=${W},${H}`, `--screenshot=${file}`, pathToFileURL(html).href], { stdio: 'ignore' });
  const b = readFileSync(file);
  assert.deepStrictEqual([b.readUInt32BE(16), b.readUInt32BE(20)], [W, H], out);
}

const TEMAS = { claro: [TINTA, BLANCO], oscuro: [BLANCO, TINTA] };
for (const [tema, [ink, bg]] of Object.entries(TEMAS)) {
  // Perfil: el logo queda dentro del recorte circular
  png(`perfil/perfil-isotipo-${tema}.png`, 1080, 1080, svg('isotipo', 1080, 1080, 640, ink, bg));
  png(`perfil/perfil-gepi-${tema}.png`, 1080, 1080, svg('nombre', 1080, 1080, 820, ink, bg));
  png(`perfil/perfil-gepi-software-${tema}.png`, 1080, 1080, svg('software', 1080, 1080, 820, ink, bg, reforzado));
  // Portadas: [ancho, alto, ancho del logo]
  for (const [red, [W, H, lw]] of Object.entries({
    'linkedin-empresa': [2256, 382, 600],
    'linkedin-personal': [1584, 396, 500],
    'x-twitter': [1500, 500, 560],
    'facebook': [1640, 624, 680],
    'youtube': [2560, 1440, 1000], // zona segura central: 1546x423
  })) png(`portadas/${red}-${tema}.png`, W, H, svg('software', W, H, lw, ink, bg));
}
// Logos sueltos, fondo transparente, para posteos / historias / marca de agua
for (const [color, ink] of [['negro', TINTA], ['blanco', BLANCO]])
  for (const [v, n, W, H, lw] of [['isotipo', 'isotipo', 1080, 1080, 1000], ['nombre', 'gepi', 2000, 920, 1920], ['software', 'gepi-software', 2000, 920, 1920]])
    png(`logos-transparentes/${n}-${color}.png`, W, H, svg(v, W, H, lw, ink));

// Vista previa: los avatares recortados en círculo, a tamaño real de red
const fila = (t) => ['isotipo', 'gepi', 'gepi-software'].map((n) => `<figure><div>` +
  [160, 64, 40].map((s) => `<img src="perfil/perfil-${n}-${t}.png" width="${s}" height="${s}" alt="${n} ${t} ${s}px">`).join('') +
  `</div><figcaption>${n} · ${t}</figcaption></figure>`).join('');
writeFileSync(resolve(dir, 'vista-previa.html'), `<!doctype html><html lang="es"><meta charset="utf-8"><title>GEPI · redes</title>
<style>body{font:14px system-ui;background:#e8e8e8;color:#141413;margin:24px}figure{margin:0 0 24px}div{display:flex;gap:24px;align-items:center}
div img{border-radius:50%}section img{display:block;max-width:100%;height:auto;margin:0 0 16px;border:1px solid #bbb}</style>
<h1>Perfil (recorte circular)</h1>${fila('claro')}${fila('oscuro')}<h1>Portadas</h1><section>` +
  ['linkedin-empresa', 'linkedin-personal', 'x-twitter', 'facebook', 'youtube'].map((r) => `<p>${r}</p><img src="portadas/${r}-claro.png" width="700" alt="${r}">`).join('') + `</section></html>`);
rmSync(tmp, { recursive: true, force: true });
console.log('OK');
