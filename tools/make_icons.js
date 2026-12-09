// Draws the app icons: a polished gold bank-vault door (lit bevel rim, 16 domed bolts, recessed machined face,
// three-spoke handle around a combination dial, two hinges) on a deep charcoal tile, in the style of an iOS app icon.
// The drawing is one SVG; Chromium (the Playwright already used by the tests) turns it into every PNG, and the
// ICO is packed here from PNGs. No letters. Full-bleed square, no transparency: iOS and Android round the corners.
// Run:  node tools/make_icons.js   (writes smith_vault/static/* and a copy of every format plus 1024 px into branding/)
const fs = require('fs'), path = require('path');
const { chromium } = require('playwright');

const ROOT = path.dirname(__dirname), OUT = path.join(ROOT, 'smith_vault', 'static'), BRAND = path.join(ROOT, 'branding');
const f = v => (+v.toFixed(2)).toString();
const at = (r, deg) => [512 + r * Math.cos(deg * Math.PI / 180), 512 + r * Math.sin(deg * Math.PI / 180)];

// scale < 1 shrinks the door inside the tile (maskable icons need a wider safe area).
// rounded = true clips the tile to an iOS-style squircle with see-through corners (for dashboards and docs,
// which show the image as-is; the installable app icons stay full-bleed).
function squircle() {                                           // superellipse n=5, close to Apple's continuous corners
  const pts = [];
  for (let i = 0; i < 256; i++) {
    const t = i / 256 * 2 * Math.PI, c = Math.cos(t), s = Math.sin(t);
    pts.push(`${f(512 + 512 * Math.sign(c) * Math.abs(c) ** 0.4)} ${f(512 + 512 * Math.sign(s) * Math.abs(s) ** 0.4)}`);
  }
  return `M${pts.join('L')}Z`;
}

function svg(scale = 1, rounded = false) {
  const o = [];
  o.push(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">`);
  o.push(`<defs>
<radialGradient id="bg" cx="50%" cy="26%" r="82%"><stop offset="0" stop-color="#36313d"/><stop offset=".5" stop-color="#1a181f"/><stop offset="1" stop-color="#09080b"/></radialGradient>
<radialGradient id="glow" cx="50%" cy="52%" r="48%"><stop offset="0" stop-color="#e0b04a" stop-opacity=".30"/><stop offset=".6" stop-color="#e0b04a" stop-opacity=".07"/><stop offset="1" stop-color="#e0b04a" stop-opacity="0"/></radialGradient>
<linearGradient id="rim" x1=".12" y1=".04" x2=".88" y2=".96"><stop offset="0" stop-color="#fff3c4"/><stop offset=".2" stop-color="#f2d077"/><stop offset=".5" stop-color="#c9952e"/><stop offset=".8" stop-color="#8a5e16"/><stop offset="1" stop-color="#5a3b0a"/></linearGradient>
<linearGradient id="edge" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff8dc"/><stop offset=".45" stop-color="#d7a945" stop-opacity=".6"/><stop offset="1" stop-color="#3a2604"/></linearGradient>
<linearGradient id="groove" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#170f04"/><stop offset=".6" stop-color="#2e2009"/><stop offset="1" stop-color="#5e4414"/></linearGradient>
<linearGradient id="face" x1=".18" y1="0" x2=".82" y2="1"><stop offset="0" stop-color="#583909"/><stop offset=".5" stop-color="#946a22"/><stop offset="1" stop-color="#c99f4c"/></linearGradient>
<linearGradient id="inset" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2a1b04" stop-opacity=".85"/><stop offset=".5" stop-color="#2a1b04" stop-opacity="0"/><stop offset="1" stop-color="#fff2c0" stop-opacity=".55"/></linearGradient>
<radialGradient id="ball" cx="36%" cy="30%" r="70%"><stop offset="0" stop-color="#fffcec"/><stop offset=".3" stop-color="#f3d47c"/><stop offset=".75" stop-color="#a5761f"/><stop offset="1" stop-color="#583a09"/></radialGradient>
<linearGradient id="bar" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#7a5212"/><stop offset=".38" stop-color="#f9e29a"/><stop offset=".55" stop-color="#e2b955"/><stop offset="1" stop-color="#6a460c"/></linearGradient>
<radialGradient id="dome" cx="40%" cy="32%" r="75%"><stop offset="0" stop-color="#fdf0c4"/><stop offset=".45" stop-color="#deb456"/><stop offset="1" stop-color="#8f6416"/></radialGradient>
<linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".30"/><stop offset=".55" stop-color="#fff" stop-opacity="0"/></linearGradient>
<filter id="drop" x="-30%" y="-30%" width="160%" height="170%"><feGaussianBlur in="SourceAlpha" stdDeviation="24"/><feOffset dy="30"/><feComponentTransfer><feFuncA type="linear" slope=".7"/></feComponentTransfer><feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<filter id="soft" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="9"/></filter>
<clipPath id="door"><circle cx="512" cy="512" r="360"/></clipPath>
<clipPath id="tile"><path d="${squircle()}"/></clipPath>
</defs>`);
  o.push(rounded ? `<g clip-path="url(#tile)">` : `<g>`);
  o.push(`<rect width="1024" height="1024" fill="url(#bg)"/><rect width="1024" height="1024" fill="url(#glow)"/>`);
  o.push(`<g transform="translate(${512 + 18 * scale} 512) scale(${scale}) translate(-512 -512)">`);
  o.push(`<g filter="url(#drop)">`);
  for (const y of [380, 644])                                   // barrel hinges, behind the door on the left
    o.push(`<rect x="150" y="${y - 30}" width="80" height="60" rx="10" fill="url(#rim)"/><rect x="122" y="${y - 62}" width="58" height="124" rx="29" fill="url(#bar)"/><rect x="122" y="${y - 3}" width="58" height="6" fill="#4a3009" opacity=".5"/>`);
  o.push(`<circle cx="512" cy="512" r="360" fill="url(#rim)"/></g>`);
  o.push(`<circle cx="512" cy="512" r="356" fill="none" stroke="url(#edge)" stroke-width="8"/>`);
  for (let k = 0; k < 16; k++) {                                // bolts around the rim
    const [x, y] = at(331, k * 22.5 + 11.25);
    o.push(`<circle cx="${f(x)}" cy="${f(y + 3)}" r="12" fill="#3d2806" opacity=".55"/><circle cx="${f(x)}" cy="${f(y)}" r="11.5" fill="url(#ball)"/>`);
  }
  o.push(`<circle cx="512" cy="512" r="304" fill="url(#groove)"/><circle cx="512" cy="512" r="287" fill="url(#face)"/>`);
  for (let r = 132; r <= 276; r += 9)                           // machined rings on the face
    o.push(`<circle cx="512" cy="512" r="${r}" fill="none" stroke="${(r / 9) % 2 ? '#fff6d2' : '#5a3c0b'}" stroke-opacity=".13" stroke-width="2.4"/>`);
  o.push(`<circle cx="512" cy="512" r="284" fill="none" stroke="url(#inset)" stroke-width="7"/>`);
  // handle: shadow first, then three spokes, knobs, hub
  const spokes = [-90, 30, 150], hand = [];
  for (const a of spokes) hand.push(`<rect x="-25" y="0" width="50" height="222" rx="25" transform="translate(512 512) rotate(${a - 90})" FILL/>`);
  for (const a of spokes) { const [x, y] = at(228, a); hand.push(`<circle cx="${f(x)}" cy="${f(y)}" r="40" FILL/>`); }
  o.push(`<g filter="url(#soft)" opacity=".5" transform="translate(0 16)">${hand.join('').replace(/FILL/g, 'fill="#1e1303"')}<circle cx="512" cy="512" r="112" fill="#1e1303"/></g>`);
  for (const a of spokes) o.push(`<rect x="-25" y="0" width="50" height="222" rx="25" transform="translate(512 512) rotate(${a - 90})" fill="url(#bar)"/>`);
  for (const a of spokes) { const [x, y] = at(228, a); o.push(`<circle cx="${f(x)}" cy="${f(y)}" r="40" fill="url(#ball)"/>`); }
  o.push(`<circle cx="512" cy="512" r="112" fill="url(#rim)"/><circle cx="512" cy="512" r="109" fill="none" stroke="url(#edge)" stroke-width="6"/>`);
  o.push(`<circle cx="512" cy="512" r="92" fill="url(#dome)"/>`);
  for (let k = 0; k < 40; k++) {                                // dial ticks
    const big = k % 5 === 0, [x1, y1] = at(big ? 66 : 74, k * 9 - 90), [x2, y2] = at(86, k * 9 - 90);
    o.push(`<line x1="${f(x1)}" y1="${f(y1)}" x2="${f(x2)}" y2="${f(y2)}" stroke="#5a3b0a" stroke-opacity=".8" stroke-width="${big ? 4.5 : 2.6}" stroke-linecap="round"/>`);
  }
  o.push(`<circle cx="512" cy="515" r="32" fill="#4a3009" opacity=".45"/><circle cx="512" cy="512" r="30" fill="url(#ball)"/>`);
  o.push(`<g clip-path="url(#door)"><ellipse cx="512" cy="330" rx="330" ry="210" fill="url(#gloss)"/></g>`);
  o.push(`</g></g></svg>`);
  return o.join('\n') + '\n';
}

function ico(pngs) {                                            // PNG-in-ICO (Windows Vista and later, all browsers)
  const head = Buffer.alloc(6 + 16 * pngs.length);
  head.writeUInt16LE(0, 0); head.writeUInt16LE(1, 2); head.writeUInt16LE(pngs.length, 4);
  let off = head.length;
  pngs.forEach(([size, buf], i) => {
    const e = 6 + 16 * i;
    head[e] = size >= 256 ? 0 : size; head[e + 1] = size >= 256 ? 0 : size;
    head.writeUInt16LE(1, e + 4); head.writeUInt16LE(32, e + 6);
    head.writeUInt32LE(buf.length, e + 8); head.writeUInt32LE(off, e + 12); off += buf.length;
  });
  return Buffer.concat([head, ...pngs.map(p => p[1])]);
}

(async () => {
  const browser = await chromium.launch(), page = await browser.newPage();
  const shot = async (size, scale = 1, rounded = false) => {
    await page.setViewportSize({ width: size, height: size });
    await page.setContent(`<style>html,body{margin:0;background:${rounded ? 'transparent' : '#000'}}svg{display:block;width:${size}px;height:${size}px}</style>${svg(scale, rounded)}`);
    return page.screenshot({ clip: { x: 0, y: 0, width: size, height: size }, omitBackground: rounded });
  };
  const write = (dir, name, data) => { fs.mkdirSync(dir, { recursive: true }); fs.writeFileSync(path.join(dir, name), data); console.log('wrote', path.relative(ROOT, path.join(dir, name))); };
  write(OUT, 'icon-192.png', await shot(192));
  write(OUT, 'icon-512.png', await shot(512));
  write(OUT, 'icon-maskable-512.png', await shot(512, .8));    // door inside the 80% safe circle
  write(OUT, 'apple-touch-icon.png', await shot(180));
  const small = [];                                            // one page, so one size at a time
  for (const s of [16, 32, 48, 64, 128, 256]) small.push([s, await shot(s)]);
  const icoBuf = ico(small);
  for (const dir of [OUT, BRAND]) { write(dir, 'icon.svg', svg()); write(dir, 'favicon.ico', icoBuf); }
  write(BRAND, 'icon-1024.png', await shot(1024));
  write(BRAND, 'icon-512.png', await shot(512));
  write(BRAND, 'icon-rounded.svg', svg(1, true));
  write(BRAND, 'icon-rounded-512.png', await shot(512, 1, true));
  await browser.close();
})();
