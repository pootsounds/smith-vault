/* The mascot: a small helper who wanders the page, hops from one thing to the next and reacts to it.
   Part 1 is the drawings (four characters, four moods each). Part 2 is the walking.
   What the mascot says about an object comes from app.js (Mascot.init), so this file knows nothing about money. */
(function () {
  'use strict';
  const W = 52, H = 62;                         // size of the little figure on the page
  const MOODS = ['big', 'happy', 'neutral', 'worried'];

  /* ---------- drawings ---------- */
  const SP = (x, y, r) => `<path d="M${x} ${y - r}L${x + r * .3} ${y - r * .3}L${x + r} ${y}L${x + r * .3} ${y + r * .3}L${x} ${y + r}L${x - r * .3} ${y + r * .3}L${x - r} ${y}L${x - r * .3} ${y - r * .3}Z" fill="#f6dc86"/>`;
  const extra = m => m === 'big' ? SP(22, 62, 10) + SP(180, 50, 12) + SP(178, 158, 8)
    : m === 'worried' ? '<path d="M172 70Q182 88 172 96Q162 88 172 70Z" fill="#8fc4e8" stroke="#5b94bd" stroke-width="1.5"/>' : '';
  const feet = (c, y, dx) => `<g class="ft l"><ellipse cx="${100 - dx}" cy="${y}" rx="15" ry="8" fill="${c}"/></g><g class="ft r"><ellipse cx="${100 + dx}" cy="${y}" rx="15" ry="8" fill="${c}"/></g>`;
  const eye = (x, y, r, m, ink) => {
    const px = x + (m === 'worried' ? 0 : 1), py = y + (m === 'neutral' || m === 'worried' ? 1 : -1);
    return `<circle cx="${x}" cy="${y}" r="${r}" fill="#fff"/><circle cx="${px}" cy="${py}" r="${r * .5}" fill="${ink}"/><circle cx="${px + r * .25}" cy="${py - r * .3}" r="${r * .17}" fill="#fff"/>`;
  };
  const brows = (x1, x2, y, len, m, col, sw) => {
    const p = (x, s) => {
      const b = y - 16;
      if (m === 'big' || m === 'happy') return `M${x - len} ${b + 2}Q${x} ${b - 6} ${x + len} ${b + 2}`;
      if (m === 'neutral') return `M${x - len} ${b}L${x + len} ${b}`;
      return s < 0 ? `M${x - len} ${b + 6}L${x + len} ${b - 4}` : `M${x - len} ${b - 4}L${x + len} ${b + 6}`;
    };
    return `<path d="${p(x1, -1)}" stroke="${col}" stroke-width="${sw}" fill="none" stroke-linecap="round"/><path d="${p(x2, 1)}" stroke="${col}" stroke-width="${sw}" fill="none" stroke-linecap="round"/>`;
  };
  const mouth = (cx, cy, w, m, col) =>
    m === 'big' ? `<path d="M${cx - w} ${cy}Q${cx} ${cy + w * 1.2} ${cx + w} ${cy}Z" fill="#7a2a22" stroke="${col}" stroke-width="3" stroke-linejoin="round"/>`
      : m === 'happy' ? `<path d="M${cx - w} ${cy}Q${cx} ${cy + w * .8} ${cx + w} ${cy}" stroke="${col}" stroke-width="3.5" fill="none" stroke-linecap="round"/>`
        : m === 'neutral' ? `<path d="M${cx - w * .6} ${cy + 2}L${cx + w * .6} ${cy + 2}" stroke="${col}" stroke-width="3.5" stroke-linecap="round"/>`
          : `<path d="M${cx - w * .7} ${cy + 7}Q${cx} ${cy - 4} ${cx + w * .7} ${cy + 7}" stroke="${col}" stroke-width="3.5" fill="none" stroke-linecap="round"/>`;

  const ART = {
    teller: m => `
<ellipse cx="30" cy="206" rx="12" ry="22" fill="#f1e9d6" transform="rotate(10 30 206)"/><rect x="18" y="200" width="24" height="7" rx="3" fill="#c9a24a" transform="rotate(10 30 206)"/>
<ellipse cx="170" cy="206" rx="12" ry="22" fill="#f1e9d6" transform="rotate(-10 170 206)"/><rect x="158" y="200" width="24" height="7" rx="3" fill="#c9a24a" transform="rotate(-10 170 206)"/>
${feet('#4a4540', 234, 30)}
<path d="M34 226Q36 176 100 172Q164 176 166 226Z" fill="#2f4a3c"/>
<path d="M78 176L100 216L122 176Z" fill="#f1e9d6"/><path d="M100 176L100 226" stroke="#233a2e" stroke-width="2"/>
<path d="M84 184L100 190L84 198Z M116 184L100 190L116 198Z" fill="#a8382c"/><circle cx="100" cy="190" r="4" fill="#8a2c22"/>
<circle cx="52" cy="72" r="23" fill="#8d8a85"/><circle cx="52" cy="74" r="12" fill="#3b3835"/>
<circle cx="148" cy="72" r="23" fill="#8d8a85"/><circle cx="148" cy="74" r="12" fill="#3b3835"/>
<ellipse cx="100" cy="112" rx="63" ry="56" fill="#9a9792"/>
<path d="M40 106Q70 86 100 100Q130 86 160 106Q150 134 126 126Q108 120 100 124Q92 120 74 126Q50 134 40 106Z" fill="#3b3835"/>
<ellipse cx="100" cy="138" rx="30" ry="22" fill="#efe9dd"/><ellipse cx="100" cy="125" rx="9" ry="6" fill="#2a2724"/>
${eye(74, 108, 8, m, '#1d1b19')}${eye(126, 108, 8, m, '#1d1b19')}
${brows(74, 126, 108, 12, m, '#efe9dd', 3.5)}
${mouth(100, 143, 13, m, '#3b2a22')}
<path d="M36 94Q100 22 164 94Q100 70 36 94Z" fill="#3f7a55"/><path d="M36 94Q100 70 164 94" stroke="#2a5239" stroke-width="3" fill="none"/>
<path d="M60 70Q100 42 140 70" stroke="#5aa073" stroke-width="3" fill="none" opacity=".6"/>${extra(m)}`,

    nugget: m => `
${feet('#3a2a14', 224, 30)}
<path d="M100 52Q138 40 162 72Q188 102 172 146Q178 186 138 208Q100 222 64 206Q24 186 30 146Q14 102 40 72Q64 42 100 52Z" fill="#d8ab3a" stroke="#8a6a1c" stroke-width="3"/>
<path d="M58 82L100 60L124 90L84 106Z" fill="#f2d273" opacity=".85"/><path d="M122 160L168 138L154 190L112 202Z" fill="#b5871f" opacity=".85"/>
<path d="M36 150L60 130L74 176L52 190Z" fill="#c4961f" opacity=".7"/>
<ellipse cx="62" cy="76" rx="9" ry="5" fill="#fff" opacity=".55" transform="rotate(-30 62 76)"/>
<ellipse cx="100" cy="46" rx="42" ry="9" fill="#2b2724"/><path d="M68 44Q70 10 100 10Q130 10 132 44Z" fill="#2b2724"/><path d="M68 40Q100 46 132 40" stroke="#c9a24a" stroke-width="5" fill="none"/>
${eye(78, 118, 9, m, '#1d1b19')}${eye(124, 118, 9, m, '#1d1b19')}
<circle cx="124" cy="118" r="16" fill="#fff" fill-opacity=".18" stroke="#5a4210" stroke-width="3"/><path d="M139 128Q152 160 144 188" stroke="#5a4210" stroke-width="2" fill="none"/>
${brows(78, 124, 118, 11, m, '#4a2f12', 4)}
<path d="M62 152Q60 140 70 144Q86 138 100 150Q114 138 130 144Q140 140 138 152Q134 158 128 154Q114 162 100 156Q86 162 72 154Q66 158 62 152Z" fill="#4a2f12"/>
${mouth(100, 170, 11, m, '#4a2f12')}${extra(m)}`,

    owl: m => `
${feet('#e0a030', 230, 26)}
<ellipse cx="46" cy="170" rx="15" ry="38" fill="#74563a" transform="rotate(10 46 170)"/><ellipse cx="154" cy="170" rx="15" ry="38" fill="#74563a" transform="rotate(-10 154 170)"/>
<ellipse cx="100" cy="166" rx="58" ry="60" fill="#8a6a4a"/>
<ellipse cx="100" cy="176" rx="38" ry="44" fill="#e9d9b8"/>
<path d="M80 160Q90 170 100 160Q110 170 120 160 M76 182Q88 192 100 182Q112 192 124 182 M84 204Q92 212 100 204Q108 212 116 204" stroke="#cdb98f" stroke-width="3" fill="none" stroke-linecap="round"/>
<path d="M88 134L100 142L88 150Z M112 134L100 142L112 150Z" fill="#a8382c"/><circle cx="100" cy="142" r="3.5" fill="#8a2c22"/>
<path d="M84 168Q100 188 116 168" stroke="#c9a24a" stroke-width="2.5" fill="none"/><circle cx="116" cy="170" r="6" fill="#c9a24a"/><circle cx="116" cy="170" r="3.5" fill="#f1e6cc"/>
<path d="M50 70L56 34L82 54Z M150 70L144 34L118 54Z" fill="#74563a"/>
<ellipse cx="100" cy="92" rx="58" ry="50" fill="#8a6a4a"/>
<ellipse cx="76" cy="94" rx="27" ry="26" fill="#f1e6cc"/><ellipse cx="124" cy="94" rx="27" ry="26" fill="#f1e6cc"/>
${eye(76, 94, 15, m, '#2a2018')}${eye(124, 94, 15, m, '#2a2018')}
${m === 'neutral' ? '<path d="M58 94Q76 62 94 94Z" fill="#f1e6cc" stroke="#cdb98f" stroke-width="1.5"/><path d="M106 94Q124 62 142 94Z" fill="#f1e6cc" stroke="#cdb98f" stroke-width="1.5"/>' : ''}
<circle cx="76" cy="94" r="21" fill="none" stroke="#c9a24a" stroke-width="3"/><circle cx="124" cy="94" r="21" fill="none" stroke="#c9a24a" stroke-width="3"/><path d="M97 92Q100 88 103 92" stroke="#c9a24a" stroke-width="3" fill="none"/>
${brows(76, 124, 96, 14, m, '#5a4129', 6)}
<path d="M92 104L108 104L100 124Z" fill="#e0a030" stroke="#b97a18" stroke-width="2" stroke-linejoin="round"/>
${m === 'big' || m === 'happy' ? '<ellipse cx="54" cy="116" rx="9" ry="5" fill="#e58c7a" opacity=".6"/><ellipse cx="146" cy="116" rx="9" ry="5" fill="#e58c7a" opacity=".6"/>' : ''}${extra(m)}`,

    burro: m => `
${feet('#5a4636', 232, 28)}
<ellipse cx="100" cy="194" rx="48" ry="34" fill="#8f7a66"/><ellipse cx="100" cy="204" rx="30" ry="24" fill="#b8a48c"/>
<path d="M66 150L134 150L100 192Z" fill="#b23a2c"/><circle cx="90" cy="160" r="2.5" fill="#fff"/><circle cx="108" cy="162" r="2.5" fill="#fff"/><circle cx="99" cy="174" r="2.5" fill="#fff"/>
<ellipse cx="44" cy="48" rx="13" ry="34" fill="#8f7a66" transform="rotate(-26 44 48)"/><ellipse cx="44" cy="48" rx="6" ry="24" fill="#e8b4a8" transform="rotate(-26 44 48)"/>
<ellipse cx="156" cy="48" rx="13" ry="34" fill="#8f7a66" transform="rotate(26 156 48)"/><ellipse cx="156" cy="48" rx="6" ry="24" fill="#e8b4a8" transform="rotate(26 156 48)"/>
<ellipse cx="100" cy="100" rx="52" ry="50" fill="#8f7a66"/>
<ellipse cx="100" cy="126" rx="34" ry="26" fill="#e6d6bb"/><ellipse cx="90" cy="122" rx="3.5" ry="4.5" fill="#5a4636"/><ellipse cx="110" cy="122" rx="3.5" ry="4.5" fill="#5a4636"/>
${eye(76, 98, 8, m, '#1d1b19')}${eye(124, 98, 8, m, '#1d1b19')}
${brows(76, 124, 98, 11, m, '#5a4636', 4)}
${m === 'big' ? '<path d="M82 136Q100 158 118 136Z" fill="#7a2a22" stroke="#5a4636" stroke-width="3" stroke-linejoin="round"/><rect x="94" y="136" width="12" height="8" rx="2" fill="#fff"/>' : mouth(100, 138, 12, m, '#5a4636')}
<ellipse cx="100" cy="66" rx="68" ry="12" fill="#6b4a2b"/><path d="M62 66Q64 28 100 26Q136 28 138 66Z" fill="#7d5a36"/><path d="M62 62Q100 72 138 62" stroke="#c9a24a" stroke-width="5" fill="none"/>${extra(m)}`
  };
  const LIST = [
    ['teller', 'The Bank Teller', 'Eyeshade, bow tie and a quick mind for sums'],
    ['nugget', 'Nugget, Esq.', 'Bowler hat, monocle and a fine mustache'],
    ['owl', 'The Banker Owl', 'Spectacles and a pocket watch'],
    ['burro', 'Prospector Burro', 'Hat, bandana and a nose for gold']
  ];
  /* Little extra words in each one\'s own voice, put in front of what they have to say now and then. */
  const VOICE = {
    teller: { big: ['Well, I\'ll be!', 'Stamp that one!'], happy: ['Nicely done.', 'Looking good.'], neutral: ['Steady as she goes.', 'Counting...'], worried: ['Hmm, let\'s keep calm.', 'Oh dear.'] },
    nugget: { big: ['I say!', 'Splendid!'], happy: ['Quite good.', 'Capital.'], neutral: ['Hm, quite so.', 'Adjusting my monocle.'], worried: ['Oh my.', 'Pip pip, chin up.'] },
    owl: { big: ['Hoo-ray!', 'Wise choice!'], happy: ['Hoo, nice.', 'Well observed.'], neutral: ['Hmm, hoo knows.', 'Checking the watch.'], worried: ['Hoo boy.', 'It happens.'] },
    burro: { big: ['Hee-haw! Strike gold!', 'Yee-haw!'], happy: ['Hee-haw, nice.', 'Good dirt here.'], neutral: ['Hmm, plodding on.', 'Sniff sniff.'], worried: ['Hee... haw.', 'Rough trail.'] }
  };

  function art(id, mood) {
    const f = ART[id] || ART.nugget;
    return `<svg viewBox="0 0 200 240" xmlns="http://www.w3.org/2000/svg" focusable="false">${f(MOODS.includes(mood) ? mood : 'neutral')}</svg>`;
  }

  /* ---------- walking ---------- */
  const S = { id: 'off', mode: 'visit', token: 0, cur: null, pos: null, shown: false, stops: 0, tour: 5, ctx: null, host: null, say: null, flip: null, sprite: null, actor: null, sayT: 0, mood: 'neutral' };
  const rnd = (a, b) => a + Math.random() * (b - a);
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const reduced = () => { try { return matchMedia('(prefers-reduced-motion: reduce)').matches } catch (e) { return false } };

  function build() {
    if (S.host) return;
    const h = document.createElement('div');
    h.id = 'mascot'; h.hidden = true; h.setAttribute('aria-hidden', 'true');
    h.innerHTML = '<div class="mc-actor"><div class="mc-say"></div><div class="mc-flip"><div class="mc-sprite"></div></div></div>';
    document.body.appendChild(h);
    S.host = h; S.actor = h.firstChild; S.say = h.querySelector('.mc-say'); S.flip = h.querySelector('.mc-flip'); S.sprite = h.querySelector('.mc-sprite');
  }
  function setMood(m) { S.mood = m; S.sprite.innerHTML = art(S.id, m); S.actor.dataset.mood = m }
  function place(x, y) { S.actor.style.transform = `translate(${Math.round(x - W / 2)}px,${Math.round(y - H)}px)`; S.pos = { x, y } }

  /* Where the feet go for an object: on its top edge, toward the right half so text on the left stays clear. */
  function perch(el, fx) {
    const r = el.getBoundingClientRect(), sx = window.scrollX, sy = window.scrollY, vw = document.documentElement.clientWidth;
    const f = fx == null ? 0.45 + Math.random() * 0.5 : fx;
    let x = r.left + sx + r.width * f;
    x = Math.max(r.left + sx + W / 2, Math.min(r.right + sx - W / 2, x));
    x = Math.max(W / 2 + 4, Math.min(vw - W / 2 - 4, x));
    const y = el.classList.contains('hero') ? r.top + sy + 40 : r.top + sy;
    return { x, y, f };
  }
  function visible(el) {
    if (!el || !el.isConnected) return false;
    const r = el.getBoundingClientRect();
    return r.width > 40 && r.height > 20 && r.top >= H + 8 && r.top <= window.innerHeight - 30;
  }
  function pickTarget() {
    let list = [];
    try { list = S.ctx.targets().filter(visible) } catch (e) { }
    if (S.cur && list.length > 1) list = list.filter(e => e !== S.cur.el);
    return list.length ? list[Math.floor(Math.random() * list.length)] : null;
  }

  async function travel(x, y) {
    const a = S.pos;
    if (!a || reduced() || !S.shown) { place(x, y); return }
    const dx = x - a.x, dy = y - a.y, dist = Math.hypot(dx, dy);
    S.flip.style.setProperty('--dir', dx < 0 ? -1 : 1);
    const hop = dist > 340 || Math.abs(dy) > 40 || Math.random() < 0.5;
    const f = (p, l) => `translate(${Math.round(p.x - W / 2)}px,${Math.round(p.y - H - l)}px)`;
    const lift = hop ? Math.min(150, 46 + dist * 0.2) : 0;
    const keys = hop
      ? [{ transform: f(a, 0), easing: 'ease-out' }, { transform: f({ x: (a.x + x) / 2, y: (a.y + y) / 2 }, lift), offset: 0.5, easing: 'ease-in' }, { transform: f({ x, y }, 0) }]
      : [{ transform: f(a, 0) }, { transform: f({ x, y }, 0) }];
    const dur = Math.min(2200, Math.max(550, dist * (hop ? 2.6 : 6)));
    S.actor.classList.add(hop ? 'hopping' : 'walking');
    try {
      const an = S.actor.animate(keys, { duration: dur, easing: hop ? 'linear' : 'linear', fill: 'forwards' });
      await an.finished; place(x, y); an.cancel();
    } catch (e) { place(x, y) }
    S.actor.classList.remove('hopping', 'walking');
  }

  function speak(text, ms) {
    clearTimeout(S.sayT);
    if (!text) { S.say.classList.remove('on'); return }
    S.say.textContent = text; S.say.style.setProperty('--sx', '0px'); S.say.classList.add('on');
    const r = S.say.getBoundingClientRect(), vw = document.documentElement.clientWidth;
    const shift = r.left < 6 ? 6 - r.left : r.right > vw - 6 ? (vw - 6) - r.right : 0;
    S.say.style.setProperty('--sx', Math.round(shift) + 'px');
    S.sayT = setTimeout(() => S.say.classList.remove('on'), ms || 4200);
  }
  function react(mood) {
    const c = 'r-' + mood;
    S.actor.classList.remove('r-big', 'r-happy', 'r-neutral', 'r-worried'); void S.actor.offsetWidth;
    S.actor.classList.add(c); setTimeout(() => S.actor.classList.remove(c), 1700);
  }

  function canRun() {
    if (S.id === 'off' || document.hidden) return false;
    if (document.querySelector('dialog[open]')) return false;
    try { return !!S.ctx.ready() } catch (e) { return false }
  }
  function line(look) {
    if (!look || !look.core) return '';
    const v = (VOICE[S.id] || {})[look.mood] || [];
    return (v.length && Math.random() < 0.5 ? v[Math.floor(Math.random() * v.length)] + ' ' : '') + look.core;
  }
  async function visit(el) {
    const p = perch(el);
    await travel(p.x, p.y);
    S.cur = { el, f: p.f };
    let look = { mood: 'neutral', core: '' };
    try { look = S.ctx.look(el) || look } catch (e) { }
    setMood(look.mood); react(look.mood);
    if (look.core && Math.random() < 0.75) speak(line(look), 4300);
  }
  async function appear(el) {
    const p = perch(el); S.shown = false; place(p.x, p.y - 0); S.host.hidden = false; S.shown = true;
    S.cur = { el, f: p.f }; setMood('neutral');
    S.sprite.classList.remove('pop'); void S.sprite.offsetWidth; S.sprite.classList.add('pop');
    await sleep(900);
  }
  async function leave() {
    speak('');
    if (S.pos && !reduced()) { const vw = document.documentElement.clientWidth; await travel(vw - W / 2 - 4, S.pos.y) }
    S.host.hidden = true; S.shown = false; S.cur = null;
  }

  async function loop(token) {
    while (token === S.token) {
      if (!canRun()) { await sleep(1500); continue }
      const el = pickTarget();
      if (!el) { await sleep(2500); continue }
      if (!S.shown) { await appear(el); S.stops = 0; S.tour = 4 + Math.floor(Math.random() * 3) }
      else await visit(el);
      if (token !== S.token) return;
      await sleep(rnd(3800, 6500));
      S.stops++;
      if (S.mode === 'visit' && S.stops >= S.tour && token === S.token) {
        await leave();
        const until = Date.now() + rnd(6, 12) * 60000;
        while (token === S.token && Date.now() < until) await sleep(2000);
      }
    }
  }

  /* While it stands somewhere, keep its feet on the object if the page moves around under it. */
  setInterval(() => {
    if (!S.shown || !S.cur || S.actor.classList.contains('hopping') || S.actor.classList.contains('walking')) return;
    if (!S.cur.el.isConnected) { S.cur = null; return }
    const p = perch(S.cur.el, S.cur.f);
    if (!S.pos || Math.abs(p.x - S.pos.x) > 2 || Math.abs(p.y - S.pos.y) > 2) place(p.x, p.y);
  }, 600);

  const Mascot = {
    list: LIST, moods: MOODS, art,
    init(ctx) { S.ctx = ctx },
    configure(o) {
      const id = ART[o.id] ? o.id : 'off', mode = o.mode === 'always' ? 'always' : 'visit';
      if (id === S.id && mode === S.mode) return;
      S.id = id; S.mode = mode; S.token++; clearTimeout(S.sayT);
      if (S.host) { S.host.hidden = true; S.shown = false; S.cur = null; S.say.classList.remove('on') }
      if (id === 'off') return;
      build();
      loop(S.token);
    },
    /* for the tests: do the next move right now */
    async step() {
      if (S.id === 'off') return null;
      build();
      const el = pickTarget(); if (!el) return null;
      if (!S.shown) await appear(el); else await visit(el);
      return { x: S.pos.x, y: S.pos.y, mood: S.mood };
    },
    state() { return { id: S.id, mode: S.mode, shown: S.shown, mood: S.mood, pos: S.pos } }
  };
  window.Mascot = Mascot;
})();
