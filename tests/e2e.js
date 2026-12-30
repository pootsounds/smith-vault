// Real-browser test against a real server. Run:  node tests/e2e.js
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path');

const port = 20000 + Math.floor(Math.random() * 9000), PW = 'test pass';
const data = fs.mkdtempSync(path.join(os.tmpdir(), 'sv-'));
const root = path.dirname(__dirname);
let fails = 0, curPw = PW;
const ok = (name, cond, extra) => { if (!cond) fails++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : '  ' + (extra || ''))); };

(async () => {
  const srv = spawn('python3', ['-m', 'smith_vault'], { cwd: root, env: { ...process.env, DATA_DIR: data, VAULT_PORT: String(port), VAULT_HOST: '127.0.0.1'}, stdio: ['ignore', 'inherit', 'inherit'] });
  for (let i = 0; i < 50; i++) { try { if ((await fetch(`http://127.0.0.1:${port}/healthz`)).ok) break; } catch (e) {} await new Promise(r => setTimeout(r, 100)); }
  const base = `http://127.0.0.1:${port}`;
  const browser = await chromium.launch();
  const errors = [];
  const open = async (ctx, how = 'login') => {
    const page = await ctx.newPage();
    // crypto markets: answered here from the saved choices so the test needs no internet
    await page.route('**/api/crypto/market', async r => {
      const st = await (await ctx.request.get(base + '/api/state')).json(), s = st.settings, now = Math.floor(Date.now() / 1000);
      const base0 = { btc: 40000, eth: 1500, ltc: 30, sol: 60, xrp: 0.7, doge: 0.05 };
      const coins = s.crypto_watch.map((c, k) => ({ coin: c, name: s.market_coins.find(x => x[0] === c)[1], sym: c.toUpperCase(), ts: now, msg: '',
        pts: Array.from({ length: 60 }, (_, i) => [now - (59 - i) * 3600, +((base0[c] || 10) * (1 + 0.1 * Math.sin(i / 8 + k) + i / 600)).toFixed(6)]) }));
      r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ src: s.crypto_src, src_name: s.crypto_src, range: s.crypto_range, coins }) });
    });
    page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
    // metal charts: answered here too (Yahoo is never reached from a test); Day and Week say "vault", longer "yahoo"
    await page.route('**/api/metals/market', async r => {
      const st = await (await ctx.request.get(base + '/api/state')).json(), rg = st.settings.metal_range, now = Math.floor(Date.now() / 1000);
      const src = rg === '1d' || rg === '7d' ? 'vault' : 'yahoo', b0 = { gold: 3700, silver: 44, platinum: 1290, palladium: 910 };
      const metals = Object.keys(b0).map((m, k) => ({ metal: m, name: m[0].toUpperCase() + m.slice(1), src, ts: now, msg: '',
        pts: Array.from({ length: 60 }, (_, i) => [now - (59 - i) * 3600, +(b0[m] * (1 + 0.03 * Math.sin(i / 7 + k) + i / 3000)).toFixed(4)]) }));
      r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ range: rg, metals, note: src === 'yahoo' ? 'Month and longer are COMEX futures prices from Yahoo Finance.' : 'From the spot prices this vault saved.' }) });
    });
    page.on('pageerror', e => errors.push('pageerror ' + e.message));
    page.on('dialog', d => d.accept());
    await page.goto(base + '/');
    if (/signin/.test(page.url())) {
      await page.waitForSelector('#fields:not([hidden])');
      await page.fill('#user', 'Brandon'); await page.fill('#pass', curPw);
      if (how === 'setup') await page.fill('#pass2', PW);
      await page.click('#go');
      await page.waitForURL(u => !/signin/.test(u.toString()));
    }
    await page.waitForSelector('#boot', { state: 'hidden' });
    return page;
  };
  try {
    // nothing opens without signing in, and the first visit offers setup
    const anon = await browser.newContext();
    const ap = await anon.newPage(); await ap.goto(base + '/');
    ok('first visit goes to the sign-in page', /signin/.test(ap.url()));
    await ap.waitForSelector('#fields:not([hidden])');
    ok('first run offers to skip the password', await ap.isVisible('#skip'));
    ok('first run asks the password twice', await ap.isVisible('#pass2'));
    await ap.fill('#user', 'Brandon'); await ap.fill('#pass', PW); await ap.fill('#pass2', 'different'); await ap.click('#go');
    ok('mismatched passwords are caught', /do not match/.test(await ap.textContent('#err')));
    ok('state is locked before setup', (await anon.request.get(base + '/api/state')).status() === 401);
    await anon.close();

    const ctx = await browser.newContext({ viewport: { width: 1100, height: 900 } });
    const p = await open(ctx, 'setup');
    ok('set up and signed in', true);
    ok('no password box sits in the page while nothing needs one', (await p.locator('input[type=password]').count()) === 0);
    ok('password managers are told to leave search alone', (await p.getAttribute('#q', 'data-bwignore')) === 'true' && (await p.getAttribute('#pin', 'data-1p-ignore')) === 'true');
    ok('empty vault still shows each section with its own add button', (await p.locator('#grid .sech [data-add]').count()) === 3 && /none yet/.test(await p.textContent('#grid')) && (await p.locator('.hold button').count()) === 0);
    ok('Grade prices sits in the Coins section only', (await p.locator('#gpBtn').count()) === 1 && /^Coins/.test(await p.$eval('#gpBtn', b => b.closest('.sech').textContent)));
    for (const k of ['bullion', 'coin', 'note']) { await p.click(`[data-add="${k}"]`); ok('add button opens the form on ' + k, (await p.inputValue('#kind')) === k); await p.keyboard.press('Escape'); }
    await p.click('[data-t="gold"]'); await p.click('[data-add="bullion"]');
    ok('Gold tab shows only Bullion and starts the form on gold', (await p.locator('#grid section').count()) === 1 && (await p.inputValue('#metal')) === 'gold');
    await p.keyboard.press('Escape'); await p.click('[data-t="paper"]');
    ok('Numismatic tab shows Coins and Paper currency', (await p.locator('#grid section').count()) === 2);
    await p.click('[data-t="all"]');
    ok('total is zero', /\$0/.test(await p.textContent('#total')));
    ok('spot status shown', /Starting prices|Add your MetalCharts/.test(await p.textContent('#spstat')), await p.textContent('#spstat'));

    // add a bullion item
    await p.click('[data-add="bullion"]');
    await p.fill('#name', '1 oz Silver Eagle'); await p.selectOption('#metal', 'silver'); await p.fill('#purity', '0.999'); await p.fill('#oz', '1'); await p.fill('#qty', '10'); await p.fill('#cost', '400');
    await p.click('#save');
    // a coin
    await p.click('[data-add="coin"]'); await p.fill('#name', 'Peace'); await p.selectOption('#ctype', { label: 'Peace dollar' });
    await p.fill('#year', '1923'); await p.fill('#mint', 'S'); await p.fill('#grade', 'MS63'); await p.fill('#value', '85'); await p.fill('#cqty', '2'); await p.fill('#cost', '150');
    await p.click('#save');
    const nv = await p.evaluate(() => [val({kind:'bullion',metal:'silver',oz:1,purity:1,qty:2}), val({kind:'bullion',metal:'silver',oz:1,purity:1,qty:2,nid:5,nprice:{unc:70}}), val({kind:'coin',ctype:'x',asw:.77,value:1,qty:3,nid:5,nprice:{unc:null}})]);
    ok('Numista uncirculated price replaces spot value only when it exists', nv[1] === 140 && nv[0] !== 140 && nv[2] === 3 * .77 * (await p.evaluate(() => spot.silver)), JSON.stringify(nv));
    const nv2 = await p.evaluate(() => [val({kind:'coin',ctype:'x',nid:5,ngrade:'f',nprice:{prices:{f:30,unc:90}},qty:2}), val({kind:'coin',ctype:'x',nid:5,ngrade:'f',nman:12,nprice:{prices:{f:30}},qty:2}), val({kind:'coin',ctype:'x',asw:0,value:4,nid:5,ngrade:'vg',nprice:{prices:{f:30}},qty:1})]);
    ok('Numista condition price, own price first, missing condition falls back', nv2[0] === 60 && nv2[1] === 24 && nv2[2] === 4, JSON.stringify(nv2));
    // a note
    await p.click('[data-add="note"]'); await p.fill('#name', '$5 Silver Certificate'); await p.fill('#series', 'Series 1899'); await p.fill('#grade', 'PMG 30'); await p.fill('#value', '140'); await p.fill('#cost', '95');
    await p.click('#save');
    await p.waitForTimeout(600);
    ok('three sections rendered', (await p.locator('#grid section').count()) === 3);
    // silver spot starts at 48: 10 oz x .999 x 48 = 479.52 ; coin max(85*? , melt) ; note 140
    const total1 = await p.textContent('#total');
    ok('total includes all three kinds', /\$\d/.test(total1) && !/\$0\b/.test(total1), total1);

    // persisted on the server, not in the browser
    const st = await (await ctx.request.get(base + '/api/state')).json();
    ok('server holds 3 items', st.items.length === 3, JSON.stringify(st.items.length));
    ok('browser storage holds no vault data', await p.evaluate(() => localStorage.getItem('vault') === null));
    await p.reload(); await p.waitForSelector('#boot', { state: 'hidden' });
    ok('items survive a reload', (await p.locator('.card').count()) === 3);
    ok('total survives a reload', (await p.textContent('#total')) === total1);

    ok('spot prices show as currency', (await p.inputValue('input[data-m="gold"]')) === '$4,000.00', await p.inputValue('input[data-m="gold"]'));
    // manual spot edit persists
    await p.fill('input[data-m="silver"]', '60'); await p.keyboard.press('Tab'); await p.waitForTimeout(500);
    const totalAfterSpot = await p.textContent('#total');
    ok('total follows spot', totalAfterSpot !== total1, totalAfterSpot);
    await p.reload(); await p.waitForSelector('#boot', { state: 'hidden' });
    ok('typed spot persists', (await p.inputValue('input[data-m="silver"]')) === '$60.00');

    await p.fill('input[data-m="gold"]', '$4,150.5'); await p.keyboard.press('Tab'); await p.waitForTimeout(400);
    ok('typing with dollar sign and commas works', (await p.inputValue('input[data-m="gold"]')) === '$4,150.50');

    // second device sees changes
    const ctx2 = await browser.newContext();
    const p2 = await open(ctx2);
    ok('second device shows same items', (await p2.locator('.card').count()) === 3);
    await p.click('[data-add="note"]'); await p.fill('#name', '$1 Silver Certificate'); await p.fill('#series', 'Series 1935'); await p.fill('#value', '12'); await p.fill('#cost', '8'); await p.click('#save');
    await p.waitForTimeout(500);
    await p2.evaluate(() => poll()); await p2.waitForTimeout(500);
    ok('second device picks up the new item', (await p2.locator('.card').count()) === 4);

    // edit entry and sell it
    await p.locator('.card', { hasText: 'Peace dollar' }).locator('.open').click();
    await p.click('[data-entry]'); await p.click('[data-edit]');
    await p.fill('#cqty', '3'); await p.fill('#cost', '225'); await p.click('#save'); await p.waitForTimeout(400);
    await p.click('[data-sell]'); await p.fill('#sqty', '1'); await p.fill('#sprice', '90'); await p.click('#sgo'); await p.waitForTimeout(400);
    await p.click('#iclose');
    // change the type of an item after it was added: the paper note becomes a silver bullion piece
    await p.locator('.card', { hasText: '$1 Silver Certificate' }).locator('.open').click();
    await p.click('[data-entry]'); await p.click('[data-edit]');
    ok('type can be changed while editing', await p.$eval('#kind', e => !e.disabled));
    await p.selectOption('#kind', 'bullion'); await p.selectOption('#metal', 'silver'); await p.fill('#oz', '1'); await p.click('#save'); await p.waitForTimeout(700);
    await p.click('#iclose').catch(() => {});
    const stT = await (await ctx.request.get(base + '/api/state')).json();
    const sc = stT.items.find(i => /\$1 Silver Certificate/.test(i.name));
    ok('item switched type and dropped the old type fields', !!sc && sc.kind === 'bullion' && sc.metal === 'silver' && !('series' in sc) && !('value' in sc), JSON.stringify(sc));
    // private stock: part of the vault total, with Metals / Numismatic / Private stock subtotals
    const num = t => +String(t).replace(/[^0-9.]/g, '');
    const vaultBefore = num(await p.textContent('#total'));
    await p.click('#kadd'); await p.fill('#kname', 'First Community Bank'); await p.fill('#kshares', '100'); await p.fill('#kprice', '40');
    await p.fill('#kcost', '3000'); await p.click('#kgo'); await p.waitForTimeout(500);
    ok('private stock subtotal', num(await p.textContent('#pstk')) === 4000);
    const vaultAfter = num(await p.textContent('#total'));
    ok('vault total includes private stock', Math.abs(vaultAfter - vaultBefore - 4000) <= 1, vaultBefore + ' ' + vaultAfter);
    const parts = num(await p.textContent('#pmet')) + num(await p.textContent('#pnum')) + num(await p.textContent('#pstk'));
    ok('the three subtotals add up to the vault total', Math.abs(parts - vaultAfter) <= 2, parts + ' ' + vaultAfter);
    await p.click('[data-k]'); await p.fill('#kprice', '45'); await p.click('#kgo'); await p.waitForTimeout(500);
    const stK = await (await ctx.request.get(base + '/api/state')).json();
    const bank = stK.items.find(i => i.kind === 'stock');
    ok('changing the price keeps the old one in history', bank && bank.value === 45 && bank.vhist.length === 1 && bank.vhist[0].p === 40, JSON.stringify(bank));
    await p.click('[data-ku]'); await p.fill('#uprice', '47.25'); await p.selectOption('#usrc', 'dividend'); await p.fill('#udiv', '0.5'); await p.click('#ugo'); await p.waitForTimeout(500);
    const stU = await (await ctx.request.get(base + '/api/state')).json();
    const bk = stU.items.find(i => i.kind === 'stock');
    ok('update price keeps the old price and records the dividend', bk.value === 47.25 && bk.vsrc === 'dividend' && bk.vhist.length === 2 && bk.vhist[1].p === 45 && bk.divs.length === 1 && bk.divs[0].ps === 0.5 && bk.divs[0].sh === 100, JSON.stringify(bk));
    ok('dividends received are shown', /Dividends received \$50\.00/.test(await p.textContent('#stk')));
    await p.click('[data-k]'); await p.waitForTimeout(150); await p.mouse.click(3, 3); await p.waitForTimeout(200);
    ok('stock card closes when clicking outside it', !(await p.$eval('#kdlg', d => d.open)));
    await p.click('[data-ku]'); await p.waitForTimeout(150); await p.mouse.click(3, 3); await p.waitForTimeout(200);
    ok('update price card closes when clicking outside it', !(await p.$eval('#udlg', d => d.open)));
    await p.click('[data-k]'); await p.click('#kdel'); await p.fill('#rtype', 'remove'); await p.click('#rgo'); await p.waitForTimeout(400);
    ok('private stock can be removed', !(await p.$('[data-k]')));
    // crypto: public addresses or the xpub only; the balance lookup is answered here so the test needs no internet
    await p.route('**/api/crypto/refresh', r => r.fulfill({ status: 200, contentType: 'application/json', body: '{"updated":0,"failed":0,"msg":""}' }));
    const ZP = 'zpub6rFR7y4Q2AijBEqTUquhVz398htDFrtymD9xYYfG1m4wAcvPhXNfE3EfH1r1ADqtfSdVCToUG868RvUUkgDKf31mGDtKsAYz2oz2AGutZYs';
    await p.click('#cadd'); await p.fill('#cname', 'Ledger Bitcoin'); await p.fill('#caddrs', 'xprv' + ZP.slice(4)); await p.click('#cgo');
    ok('a private key is refused', /private key/.test(await p.textContent('#cmsg')) && await p.$eval('#cdlg', d => d.open));
    await p.fill('#caddrs', 'ltc1q8xfwxnp8a8yx8ahtlqw7ctajllvac0artfu7vw'); await p.click('#cgo');
    ok('an address for the wrong coin is refused', /Bitcoin address/.test(await p.textContent('#cmsg')));
    // every coin on the market chart can be added too, each with its own hint and address check
    ok('crypto form offers all the coins', (await p.locator('#ccoin option').count()) === 14 && /Ethereum/.test(await p.textContent('#ccoin')) && /Solana/.test(await p.textContent('#ccoin')));
    await p.selectOption('#ccoin', 'eth');
    ok('crypto form hint follows the coin', /0x/.test(await p.getAttribute('#caddrs', 'placeholder')) && /Receive/.test(await p.textContent('#caddrsN')) && !/xpub/.test(await p.textContent('#caddrsT')));
    await p.fill('#caddrs', ZP); await p.click('#cgo');
    ok('an account key is refused for Ethereum', /Ethereum address/.test(await p.textContent('#cmsg')));
    await p.fill('#caddrs', '0x' + 'ab'.repeat(32)); await p.click('#cgo');
    ok('a raw private key is refused', /private key/.test(await p.textContent('#cmsg')));
    await p.fill('#cname', 'Ledger Ether'); await p.fill('#caddrs', '0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045'); await p.click('#cgo'); await p.waitForTimeout(600);
    const eW = (await (await ctx.request.get(base + '/api/state')).json()).items.find(i => i.coin === 'eth');
    ok('an Ethereum wallet is saved', eW && eW.addrs[0] === '0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045', JSON.stringify(eW));
    await p.click('button.open[data-cy]'); ok('edit form keeps the coin', await p.$eval('#ccoin', s => s.value) === 'eth');
    await p.click('#cdel'); await p.fill('#rtype', 'remove'); await p.click('#rgo'); await p.waitForTimeout(400);
    await p.click('#cadd'); await p.fill('#cname', 'Ledger Bitcoin');
    ok('crypto form shows the 30 minute pace by default', await p.$eval('#cevery', s => s.value) === '1800');
    await p.selectOption('#cevery', '30');
    await p.fill('#caddrs', ZP + '\n'); await p.fill('#ccost', '15000'); await p.click('#cgo'); await p.waitForTimeout(600);
    const stC = await (await ctx.request.get(base + '/api/state')).json();
    ok('crypto check pace is saved on the server', stC.settings.crypto_sec === 30, JSON.stringify(stC.settings.crypto_sec));
    await p.click('button.open[data-cy]'); ok('crypto edit form leaves the pace to the menu', !(await p.isVisible('#cevery')) && !(await p.isVisible('#ceveryNote'))); await p.click('#ccancel');
    await p.click('#cadd'); ok('add crypto form still offers the pace', await p.isVisible('#cevery') && await p.$eval('#cevery', s => s.value) === '30'); await p.click('#ccancel');
    await p.click('#menuBtn'); await p.click('#dataBtn'); await p.waitForSelector('#cryui .chips');
    ok('menu crypto section remembers the pace', await p.$eval('#cryEvery', s => s.value) === '30');
    ok('menu crypto section shows Kraken by default', await p.getAttribute('[data-csrc="kraken"]', 'aria-pressed') === 'true');
    await p.click('[data-csrc="coinbase"]'); await p.waitForTimeout(400);
    ok('menu shows the picked source', await p.getAttribute('[data-csrc="coinbase"]', 'aria-pressed') === 'true' && /Coinbase/.test(await p.textContent('#crymsg')));
    await p.selectOption('#cryEvery', '120'); await p.waitForTimeout(400);
    const stS = await (await ctx.request.get(base + '/api/state')).json();
    ok('menu saves the price source and pace on the server', stS.settings.crypto_src === 'coinbase' && stS.settings.crypto_sec === 120, JSON.stringify([stS.settings.crypto_src, stS.settings.crypto_sec]));
    await p.click('[data-crynow]'); await p.waitForTimeout(500);
    ok('check all wallets now runs from the menu', /Checked 0 wallets/.test(await p.textContent('#crymsg')), await p.textContent('#crymsg'));
    // market watch: up to three coins picked in the menu, shown as price lines under the spot prices
    ok('market watch offers coins with three picked by default', (await p.locator('[data-mkc]').count()) >= 10 && (await p.locator('[data-mkc][aria-pressed="true"]').count()) === 3);
    await p.click('[data-mkc="sol"]'); await p.waitForTimeout(200);
    ok('market watch refuses a fourth coin', /Three coins/.test(await p.textContent('#crymsg')) && await p.getAttribute('[data-mkc="sol"]', 'aria-pressed') === 'false');
    await p.click('[data-mkc="eth"]'); await p.waitForTimeout(400); await p.click('[data-mkc="sol"]'); await p.waitForTimeout(400);
    const stW = await (await ctx.request.get(base + '/api/state')).json();
    ok('market watch picks are saved on the server', JSON.stringify(stW.settings.crypto_watch) === '["btc","ltc","sol"]', JSON.stringify(stW.settings.crypto_watch));
    await p.click('#dclose'); await p.waitForTimeout(500);
    ok('market section shows the picked coins', (await p.locator('#cmk .mt').count()) === 3 && /Solana/.test(await p.textContent('#cmk')) && !/Ethereum/.test(await p.textContent('#cmk')), await p.textContent('#cmk'));
    ok('market tiles draw a price line', (await p.locator('#cmk .mtl').count()) === 3);
    const mkBoxes = await p.$$eval('#cmk .mt', a => a.map(e => { const b = e.getBoundingClientRect(); return [b.left, b.top, b.width]; }));
    ok('market tiles are stacked as full-width rows on a wide screen', mkBoxes.every(b => b[0] === mkBoxes[0][0] && b[2] > 600) && mkBoxes[1][1] > mkBoxes[0][1] && mkBoxes[2][1] > mkBoxes[1][1], JSON.stringify(mkBoxes));
    await p.click('[data-mkr="5y"]'); await p.waitForFunction(() => document.querySelector('[data-mkr="5y"]').getAttribute('aria-pressed') === 'true' && !document.querySelector('.mts.busy'));
    ok('a five-year span can be picked', /past five years/.test(await p.textContent('#cmk')) && (await p.locator('#cmk .mtl').count()) === 3);
    await p.click('[data-mkr="30d"]'); await p.waitForFunction(() => document.querySelector('[data-mkr="30d"]').getAttribute('aria-pressed') === 'true' && !document.querySelector('.mts.busy'));
    const stR = await (await ctx.request.get(base + '/api/state')).json();
    ok('market time span is saved on the server', stR.settings.crypto_range === '30d', stR.settings.crypto_range);
    await p.$eval('#cmk', e => e.scrollIntoView({ block: 'center' })); await p.waitForTimeout(100);
    const pNow = await p.textContent('#cmk .mt [data-p]'), wb = await (await p.$('#cmk .mtw')).boundingBox();
    await p.mouse.move(wb.x + wb.width * 0.2, wb.y + wb.height / 2); await p.waitForTimeout(150);
    ok('touching a line reads an earlier price', (await p.textContent('#cmk .mt [data-p]')) !== pNow && !!(await p.$('#cmk .mt.scrub')) && !/Now/.test(await p.textContent('#cmk .mt [data-d]')));
    await p.mouse.move(3, 3); await p.waitForTimeout(150);
    ok('leaving the line shows the latest price again', (await p.textContent('#cmk .mt [data-p]')) === pNow);
    // metal charts inside Spot prices: four lines, own time span, futures label on Month and longer
    await p.waitForSelector('#mmk .mt[data-mm]');
    ok('spot prices show a chart for each metal', (await p.locator('#mmk .mt[data-mm]').count()) === 4 && (await p.locator('#mmk .mtl').count()) === 4 && /Palladium/.test(await p.textContent('#mmk')));
    ok('metal week chart is labelled spot', /past week/.test(await p.textContent('#mmk .mmh')) && /Spot/.test(await p.textContent('#mmk .mt .mtn')) && !/futures/i.test(await p.textContent('#mmk .mts')));
    await p.click('[data-mmr="1y"]'); await p.waitForFunction(() => document.querySelector('[data-mmr="1y"]').getAttribute('aria-pressed') === 'true' && !document.querySelector('#mmk .mts.busy'));
    ok('metal year chart says it is futures', /past year/.test(await p.textContent('#mmk .mmh')) && /Futures/.test(await p.textContent('#mmk .mt .mtn')) && /Latest futures price/.test(await p.textContent('#mmk .mt [data-d]')) && /COMEX/.test(await p.textContent('#mmk')));
    const stM = await (await ctx.request.get(base + '/api/state')).json();
    ok('metal time span is saved on its own', stM.settings.metal_range === '1y' && stM.settings.crypto_range === '30d', stM.settings.metal_range + ' ' + stM.settings.crypto_range);
    await p.$eval('#mmk', e => e.scrollIntoView({ block: 'center' })); await p.waitForTimeout(100);
    const mNow = await p.textContent('#mmk .mt [data-p]'), mb = await (await p.$('#mmk .mtw')).boundingBox();
    await p.mouse.move(mb.x + mb.width * 0.3, mb.y + mb.height / 2); await p.waitForTimeout(150);
    ok('touching a metal line reads an earlier price', (await p.textContent('#mmk .mt [data-p]')) !== mNow && !!(await p.$('#mmk .mt.scrub')) && /%/.test(await p.textContent('#mmk .mt [data-d]')));
    await p.mouse.move(3, 3); await p.waitForTimeout(150);
    ok('leaving the metal line shows the latest price again', (await p.textContent('#mmk .mt [data-p]')) === mNow && /Latest futures price/.test(await p.textContent('#mmk .mt [data-d]')));
    await p.click('[data-mmr="7d"]'); await p.waitForFunction(() => document.querySelector('[data-mmr="7d"]').getAttribute('aria-pressed') === 'true' && !document.querySelector('#mmk .mts.busy'));
    await p.click('#mkPick'); await p.waitForSelector('#cryui [data-mkc]');
    ok('Choose coins opens the menu crypto section', await p.$eval('#ddlg', d => d.open));
    for (const c of ['btc', 'ltc', 'sol']) { await p.click(`[data-mkc="${c}"]`); await p.waitForTimeout(300); }
    await p.click('#dclose'); await p.waitForTimeout(300);
    ok('market section hides when no coin is picked', await p.$eval('#cmk', e => e.hidden));
    await p.evaluate(async () => { settings = await api('PUT', '/api/settings', { crypto_watch: ['btc', 'eth', 'ltc'] }); mkSync(); });
    const bad = await p.evaluate(async () => { const out = []; for (const b of [{ crypto_watch: ['btc', 'eth', 'ltc', 'sol'] }, { crypto_watch: ['nope'] }, { crypto_range: '2y' }]) { try { await api('PUT', '/api/settings', b); out.push('taken') } catch (e) { out.push('refused') } } return out.join(','); });
    ok('server refuses bad market choices', bad === 'refused,refused,refused', bad);
    await p.click('#menuBtn'); await p.click('#dataBtn'); await p.waitForSelector('#cryui .chips');
    await p.click('#dclose');
    // folding: each section above the holdings folds to a condensed line of its main numbers
    await p.waitForSelector('#cmk .mt[data-mk]');
    for (const k of ['spot', 'cmk', 'gch']) await p.click(`[data-fold="${k}"]`);
    await p.waitForTimeout(600);
    ok('folded sections hide their full view', !(await p.isVisible('#spot')) && !(await p.isVisible('#mmk .mts')) && !(await p.isVisible('#cmk .mts')) && !(await p.isVisible('#gch .glr')));
    ok('folded spot shows every metal price', (await p.locator('#mkt .fsum .fi').count()) >= 4 && /Gold/.test(await p.textContent('#mkt .fsum')) && await p.isVisible('#mkt .fsum'));
    ok('folded spot shows a tiny line for each metal', (await p.locator('#mkt .fsum .spi .mksp path').count()) === 4 && await p.isVisible('#mkt .fsum .spi .mksp'));
    ok('folded crypto shows each coin with price and change', (await p.locator('#cmk .fsum .mki').count()) === 3 && /%/.test(await p.textContent('#cmk .fsum')) && (await p.locator('#cmk .fsum .mksp').count()) === 3);
    ok('folded gain or loss shows the total', /Total vault/.test(await p.textContent('#gch .fsum')) && await p.isVisible('#gch .fsum'));
    ok('fold buttons say they are folded', (await p.getAttribute('[data-fold="spot"]', 'aria-expanded')) === 'false');
    const stF = await (await ctx.request.get(base + '/api/state')).json();
    ok('folded sections are saved on the server', JSON.stringify(stF.settings.fold) === '["spot","cmk","gch"]', JSON.stringify(stF.settings.fold));
    const pf = await open(ctx);
    ok('another page opens with the same sections folded', await pf.$eval('#mkt', e => e.classList.contains('folded')) && !(await pf.isVisible('#spot')));
    await pf.close();
    for (const k of ['spot', 'cmk', 'gch']) await p.click(`[data-fold="${k}"]`);
    await p.waitForTimeout(600);
    ok('unfolding brings the full sections back', await p.isVisible('#spot') && await p.isVisible('#cmk .mts') && !(await p.isVisible('#mkt .fsum')));
    ok('unfolding is saved too', JSON.stringify((await (await ctx.request.get(base + '/api/state')).json()).settings.fold) === '[]');
    const cw = stC.items.find(i => i.kind === 'crypto');
    ok('crypto wallet saved with its account key', cw && cw.coin === 'btc' && cw.addrs.length === 1 && cw.addrs[0] === ZP && cw.cost === 15000, JSON.stringify(cw));
    ok('crypto card is listed', /Ledger Bitcoin/.test(await p.textContent('#cry')) && /whole account/.test(await p.textContent('#cry')));
    const vb = num(await p.textContent('#total'));
    await p.evaluate(() => { const i = items.find(x => x.kind === 'crypto'); i.cbal = { amt: 0.5, usd: 40000, ts: Date.now() / 1000, per: [] }; snap = snapOf(); render(); });
    ok('crypto subtotal is balance times price', num(await p.textContent('#pcry')) === 20000, await p.textContent('#pcry'));
    ok('vault total includes crypto', Math.abs(num(await p.textContent('#total')) - vb - 20000) <= 1);
    const parts4 = ['#pmet', '#pnum', '#pstk', '#pcry'];
    let sum4 = 0; for (const s4 of parts4) sum4 += num(await p.textContent(s4));
    ok('the four subtotals add up to the vault total', Math.abs(sum4 - num(await p.textContent('#total'))) <= 3);
    await p.click('[data-t="crypto"]');
    ok('Crypto tab shows only crypto', !!(await p.$('[data-cy]')) && !(await p.$('#grid .card')));
    await p.click('[data-t="all"]');
    // clicking the body of a crypto card opens only its own form; Cancel must leave no empty item dialog behind
    await p.click('article.crycard .row'); await p.waitForTimeout(150);
    ok('crypto card body opens the crypto form only', !(await p.$eval('#idlg', d => d.open)) && await p.isVisible('#ccancel'));
    await p.click('#ccancel'); await p.waitForTimeout(150);
    ok('cancelling the crypto form leaves no dialog open', await p.evaluate(() => !document.querySelector('dialog[open]')));
    await p.click('button.open[data-cy]'); await p.click('#cdel'); await p.fill('#rtype', 'remove'); await p.click('#rgo'); await p.waitForTimeout(400);
    ok('crypto wallet can be removed', !(await p.$('[data-cy]')));
    await p.unroute('**/api/crypto/refresh');
    ok('no update notice when nothing is waiting', await p.$eval('#updbar', e => e.hidden));
    await p.evaluate(() => drawUpdBar({ behind: 1, changes: ['New stock cards'], can: true }));
    ok('update notice with a button when something is waiting', !(await p.$eval('#updbar', e => e.hidden)) && !!(await p.$('#updgo')) && /New stock cards/.test(await p.textContent('#updbar')));
    await p.evaluate(() => drawUpdBar({ behind: 0 }));
    ok('update notice goes away again', await p.$eval('#updbar', e => e.hidden));
    ok('partial sale lands in Sold', /Sold/.test(await p.textContent('#sold')) && /1 sale/.test(await p.textContent('#sold')));
    const st2 = await (await ctx.request.get(base + '/api/state')).json();
    ok('server records the sale and the remainder', st2.items.filter(i => i.sold).length === 1 && st2.items.find(i => i.ctype === 'Peace dollar' && !i.sold).qty === 2);

    // search and sort
    await p.fill('#q', 'silver cert'); await p.waitForTimeout(200);
    ok('search narrows the list', (await p.locator('.card').count()) === 2);
    await p.fill('#q', '');

    // picture upload from the pop-up
    await p.locator('.card', { hasText: 'Peace dollar' }).locator('.open').click();
    const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');
    fs.writeFileSync(path.join(data, 'pic.png'), png);
    await p.setInputFiles('#picType', path.join(data, 'pic.png'));
    let st3 = {};
    for (let n = 0; n < 50; n++) { st3 = await (await ctx.request.get(base + '/api/state')).json(); if (Object.keys(st3.typeImg).length) break; await p.waitForTimeout(100); }
    const tiUrl = Object.values(st3.typeImg)[0];
    ok('picture stored on the server as a file', /^\/media\/[0-9a-f]{32}\.jpg$/.test(tiUrl || ''), JSON.stringify(st3.typeImg));
    ok('picture file is served', tiUrl && (await ctx.request.get(base + tiUrl)).ok());
    await p.click('#iclose');

    // data dialog: spot provider with the sandbox having no network
    await p.click('#menuBtn'); await p.click('#dataBtn'); await p.waitForSelector('#spui .chips');
    ok('provider choices listed', (await p.locator('#spui [data-spsel]').count()) === 6);
    await p.click('[data-spsel="metalcharts"]'); await p.fill('#spKey', 'TESTKEY-ABC'); await p.fill('#spCap', '50'); await p.click('[data-spsave]');
    await p.waitForFunction(() => /Saved/.test(document.getElementById('spmsg').textContent), null, { timeout: 15000 });
    ok('saved key is never shown again', !(await p.content()).includes('TESTKEY-ABC'));
    ok('key field says a key is saved', /Saved\. Paste a new key/.test(await p.getAttribute('#spKey', 'placeholder')));
    ok('first fetch failure is reported in plain words', /failed|Could not reach/.test(await p.textContent('#spmsg')), await p.textContent('#spmsg'));
    await p.click('[data-spsel="custom"]'); ok('custom feed form appears', (await p.locator('#cuUrl').count()) === 1);
    await p.click('[data-spsel="manual"]'); await p.click('[data-spsave]'); await p.waitForTimeout(500);
    // numista panel
    ok('numista panel present', (await p.locator('[data-pol]').count()) >= 3);
    await p.click('#numui [data-pol="licensed_only"]'); await p.waitForTimeout(300);
    ok('images policy saved on server', (await (await ctx.request.get(base + '/api/state')).json()).settings.images_policy === 'licensed_only');
    ok('updates panel offers a check', (await p.locator('[data-updcheck]').count()) === 1);
    await p.click('#numui [data-pol="all"]');
    await p.click('#dclose');

    // sign-in section in Data and security
    await p.click('#menuBtn'); await p.click('#dataBtn');
    ok('sign-in section shows the user name', /Brandon/.test(await p.textContent('#authui')));
    await p.fill('#auCur', 'wrong wrong'); await p.fill('#auPw', 'a brand new password'); await p.fill('#auPw2', 'a brand new password'); await p.click('[data-auset]'); await p.waitForTimeout(1800);
    ok('wrong current password is refused', /current password is not right/.test(await p.textContent('#aumsg')));
    await p.fill('#auCur', PW); await p.fill('#auPw', 'a brand new password'); await p.fill('#auPw2', 'a brand new password'); await p.click('[data-auset]'); await p.waitForTimeout(900);
    ok('password changed', /Saved/.test(await p.textContent('#aumsg'))); curPw = 'a brand new password';
    await p.click('#dclose');

    // app lock opens by itself on the last digit
    await p.click('#menuBtn'); await p.click('#dataBtn');
    await p.fill('#pinNew', '2468'); await p.click('[data-pin="set"]'); await p.waitForSelector('[data-pin="now"]');
    await p.click('[data-pin="now"]'); await p.waitForSelector('#lock:not([hidden])');
    ok('no password box while the lock shows', (await p.locator('input[type=password]').count()) === 0);
    await p.type('#pin', '1111', { delay: 40 }); await p.waitForTimeout(300);
    ok('wrong PIN is refused without pressing anything', /does not match/.test(await p.textContent('#pinerr')) && await p.isVisible('#lock'));
    await p.type('#pin', '2468', { delay: 40 }); await p.waitForSelector('#lock', { state: 'hidden', timeout: 5000 });
    ok('right PIN opens on the last digit', true);
    ok('no password box is left in the page after unlocking', (await p.locator('input[type=password]').count()) === 0);
    ok('the PIN box lets go of focus after unlocking', await p.evaluate(() => document.activeElement.id !== 'pin'));
    await p.click('#menuBtn'); await p.click('#dataBtn'); await p.click('[data-pin="off"]'); await p.click('#dclose');
    await p.waitForTimeout(200);
    ok('closing Data and security removes its password boxes', (await p.locator('input[type=password]').count()) === 0);

    // the logo takes the owner's last name
    ok('logo starts as Smith', (await p.textContent('.bar .bn')) === 'Smith Vault');
    await p.click('#menuBtn'); await p.click('#dataBtn');
    await p.fill('#ownName', 'Vanderbilt-Smythe'); await p.click('[data-ownsave]'); await p.waitForFunction(() => /Saved/.test(document.getElementById('ownmsg').textContent));
    await p.click('#dclose');
    ok('logo shows the new name', (await p.textContent('.bar .bn')) === 'Vanderbilt-Smythe Vault' && /Vanderbilt-Smythe Vault & Co\. Ledger/.test(await p.title()));
    await p.reload(); await p.waitForSelector('#boot', { state: 'hidden' });
    ok('new name survives a reload', (await p.textContent('.bar .bn')) === 'Vanderbilt-Smythe Vault');
    await p.click('#menuBtn'); await p.click('#dataBtn'); await p.fill('#ownName', '<b>'); await p.click('[data-ownsave]');
    await p.waitForFunction(() => /Use letters/.test(document.getElementById('ownmsg').textContent));
    ok('a bad name is refused and the logo is unchanged', (await p.textContent('.bar .bn')) === 'Vanderbilt-Smythe Vault');
    await p.click('#dclose');

    // the menu holds Appearance, Data and Sign out
    await p.click('#menuBtn');
    ok('menu lists appearance, data and sign out', (await p.locator('#menu button:visible').allTextContents()).join('|') === 'Appearance|Data and security|Sign out');
    await p.keyboard.press('Escape'); ok('Escape closes the menu', await p.isHidden('#menu'));
    await p.click('#menuBtn'); await p.click('#lookBtn'); ok('appearance opens from the menu', await p.isVisible('#ldlg'));

    // appearance choices: Side watermark is first and the default; choices are saved on the server and outlive cleared storage
    ok('side watermark is the first card style', /^Side watermark/.test(await p.textContent('#arts button:first-child')));
    ok('side watermark is the default', (await p.evaluate(() => document.documentElement.dataset.art)) === 'side');
    ok('coin pictures are whole and round on the cards (watermark and fade)', await p.evaluate(() => { const was = document.documentElement.dataset.art;
      const good = ['mark', 'fade'].every(s => { document.documentElement.dataset.art = s; const a = [...document.querySelectorAll('.card .art:not(.bar):not(.tall)')].filter(x => x.offsetHeight);
        return a.length && a.every(x => Math.abs(x.offsetWidth - x.offsetHeight) <= 1 && x.offsetTop >= 0 && x.offsetTop + x.offsetHeight <= x.parentNode.clientHeight + 1) });
      document.documentElement.dataset.art = was; return good }));
    ok('side watermark shows about 80 percent of a round coin, cut only by the right edge', await p.evaluate(() => { const was = document.documentElement.dataset.art; document.documentElement.dataset.art = 'side';
      const a = [...document.querySelectorAll('.card .art:not(.bill)')].filter(x => x.offsetHeight), good = a.length && a.every(x => { const r = x.getBoundingClientRect(), c = x.parentNode.getBoundingClientRect(), seen = (c.right - r.left) / r.width;
        return seen > .77 && seen < .83 && r.top >= c.top && r.bottom <= c.bottom + 1 && (x.matches('.bar,.tall') || Math.abs(r.width - r.height) <= 1) });
      document.documentElement.dataset.art = was; return good }));
    ok('side watermark: paper money is as tall as the coins and shows about 20 percent', await p.evaluate(() => { const was = document.documentElement.dataset.art; document.documentElement.dataset.art = 'side';
      const box = document.createElement('div'); box.className = 'grid'; document.querySelector('.hold, main, body').append(box);
      const good = [['bill draw', ''], ['bar bill', '--ar:2.35'], ['bar bill', '--ar:1.5']].every(([c, s]) => { box.innerHTML = `<article class="card"><div class="art ${c}" style="${s}"></div></article><article class="card"><div class="art"></div></article>`;
        const [n, k] = [...box.querySelectorAll('.art')].map(x => x.getBoundingClientRect()), e = box.firstChild.getBoundingClientRect(), seen = (e.right - n.left) / n.width;
        return n.height > 100 && Math.abs(n.height - k.height) <= 1 && seen > .17 && seen < .23 });
      const cls = noteCls([{ kind: 'note' }], 'data:x') === ' bill draw' && noteCls([{ kind: 'coin' }], 'data:x') === '';
      box.remove(); document.documentElement.dataset.art = was; return good && cls }));
    await p.click('#arts [data-a="0"]'); await p.waitForFunction(() => settings.look && settings.look.art === 'side');
    ok('side watermark is saved on the server', (await (await ctx.request.get(base + '/api/state')).json()).settings.look.art === 'side');
    ok('older saved positions keep their style', await p.evaluate(() => { setLook({ p: 0, s: 0, n: 0, a: 0, l: 'tone' }); const r = ART[ai][1] === 'corner'; setLook({ p: 0, s: 0, n: 0, a: 1, l: 'tone' }); return r && ART[ai][1] === 'mark' }));
    await p.click('#arts [data-a="4"]'); await p.click('#pals [data-p="2"]');
    await p.waitForFunction(() => settings.look && settings.look.art === 'fade' && settings.look.p === 2);
    ok('appearance is saved on the server', (await (await ctx.request.get(base + '/api/state')).json()).settings.look.art === 'fade');
    ok('a bad appearance choice is refused', (await ctx.request.put(base + '/api/settings', { headers: { 'X-SV': '1', Origin: base }, data: { look: { p: 0, s: 0, n: 0, art: 'nope', l: 'tone' } } })).status() === 400);
    await p.click('#lclose');
    await p.evaluate(() => localStorage.removeItem('vault-look')); await p.reload(); await p.waitForSelector('#boot', { state: 'hidden' });
    ok('appearance comes back from the server after storage is cleared', (await p.evaluate(() => [document.documentElement.dataset.art, pi].join())) === 'fade,2');
    await p.click('#menuBtn'); await p.click('#lookBtn'); await p.click('#arts [data-a="1"]'); await p.click('#pals [data-p="0"]');
    await p.waitForFunction(() => settings.look && settings.look.art === 'mark' && settings.look.p === 0);

    // automatic light and dark: sunrise/sunset worked out in the browser, the device's position stays on the device
    ok('sunrise and sunset match NOAA for New York (Dec 9 2026: 7:07 AM, 4:28 PM, within 3 minutes)', await p.evaluate(() => {
      const r = nextFlip(Date.parse('2026-12-09T05:00:00Z'), 40.71, -74.01), s = nextFlip(r + 6e4, 40.71, -74.01);
      return Math.abs(r - Date.parse('2026-12-09T12:07:00Z')) < 18e4 && Math.abs(s - Date.parse('2026-12-09T21:28:00Z')) < 18e4 }));
    ok('polar night has no sunrise to wait for', await p.evaluate(() => nextFlip(Date.parse('2026-12-20T00:00:00Z'), 78.2, 15.6) === null));
    ok('automatic is off by default', await p.evaluate(() => !auto.on) && await p.isVisible('#profsec'));
    await ctx.setGeolocation({ latitude: 40.71283, longitude: -74.00601 }); await ctx.grantPermissions(['geolocation'], { origin: base });
    await p.click('#automode [data-auto="1"]');
    await p.waitForFunction(() => settings.look && settings.look.auto && settings.look.auto.on);
    ok('automatic hides the manual profiles and colors and shows daytime and night picks', await p.isHidden('#profsec') && await p.isHidden('#palsec') && await p.isVisible('#autoday') && await p.isVisible('#autonight'));
    ok('daytime picks are all light and night picks all dark', await p.evaluate(() => [...document.querySelectorAll('#autoday [data-autop]')].every(b => profTone(+b.dataset.autop.split(':')[1]) === 'light') && [...document.querySelectorAll('#autonight [data-autop]')].every(b => profTone(+b.dataset.autop.split(':')[1]) === 'dark') && document.querySelectorAll('#autoday [data-autop]').length === 6));
    await p.waitForFunction(() => geo && geo.how === 'gps');
    ok('the device position is rounded and kept on the device only', await p.evaluate(() => JSON.parse(localStorage.getItem('vault-geo')).lat === 40.71 && geo.lon === -74.01) && !JSON.stringify((await (await ctx.request.get(base + '/api/state')).json()).settings.look).includes('40.71'));
    await p.click('#autonight [data-autop="night:1"]');
    await p.waitForFunction(() => settings.look.auto.night === 'Midnight banker');
    const where = await p.evaluate(() => { let d = null, n = null; for (let lon = -180; lon < 180; lon += 15) { if (isDay(Date.now(), 0, lon)) d = d ?? lon; else n = n ?? lon } return [d, n] });
    const at = lon => p.evaluate(l => { geo = { lat: 0, lon: l, how: 'gps' }; applyFont(); return [document.documentElement.dataset.theme, getComputedStyle(document.documentElement).getPropertyValue('--bg').trim(), pi] }, lon);
    const dayLook = await at(where[0]), nightLook = await at(where[1]);
    ok('where the sun is up the daytime profile shows', dayLook[0] === 'light' && dayLook[1] === '#f4f0e6', dayLook.join());
    ok('where it is night the chosen night profile shows', nightLook[0] === 'dark' && nightLook[1] === '#0d1422', nightLook.join());
    ok('automatic does not change the saved manual colors', nightLook[2] === 0 && dayLook[2] === 0);
    ok('a bad automatic choice is refused', (await ctx.request.put(base + '/api/settings', { headers: { 'X-SV': '1', Origin: base }, data: { look: { p: 0, s: 0, n: 0, art: 'mark', l: 'tone', auto: { on: 'yes', day: 'x', night: 'y' } } } })).status() === 400);
    ok('an unknown profile name falls back to the default', await p.evaluate(() => { const was = lookOf(); setLook({ ...was, auto: { on: true, day: 'Heritage vault', night: 'Nope' } }); const r = auto.day === 'Daylight ledger' && auto.night === 'Heritage vault'; setLook(was); return r }));
    await p.click('#automode [data-auto="0"]');
    await p.waitForFunction(() => settings.look.auto && !settings.look.auto.on);
    ok('turning automatic off brings back the manual look', await p.isVisible('#profsec') && (await p.evaluate(() => document.documentElement.dataset.theme)) === 'dark');
    await p.evaluate(() => { localStorage.removeItem('vault-geo'); geo = null }); await ctx.clearPermissions();
    await p.click('#lclose');
    await p.click('#menuBtn'); await p.click('#outBtn'); await p.waitForURL(/signin/);
    await p.fill('#user', 'brandon'); await p.fill('#pass', 'a brand new password'); await p.click('#go'); await p.waitForURL(u => !/signin/.test(u.toString())); await p.waitForSelector('#boot', { state: 'hidden' });
    ok('signing back in with the new password works', (await p.locator('.card').count()) === 4);

    // the top-bar refresh button reloads the page (Home Screen apps on iPhone have no pull-to-refresh)
    await p.evaluate(() => { window.__beforeRefresh = 1 });
    await Promise.all([p.waitForEvent('load'), p.click('#refreshBtn')]);
    await p.waitForSelector('#boot', { state: 'hidden' });
    ok('refresh button reloads the app with the data intact', (await p.evaluate(() => window.__beforeRefresh)) === undefined && (await p.locator('.card').count()) === 4);

    // numista link in the add form
    await p.click('[data-add="bullion"]'); await p.click('#nlook summary');
    ok('numista search is disabled without a key', await p.isDisabled('#nsearch'));
    await p.click('button[value="cancel"]');

    // Numista refused the server: the browser loads the picture itself, and falls back cleanly (answered here, no internet)
    const PIC = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');
    const errs0 = errors.length;
    await p.route('https://en.numista.com/**', r => /good/.test(r.request().url()) ? r.fulfill({ status: 200, contentType: 'image/png', body: PIC }) : r.fulfill({ status: 403, contentType: 'text/html', body: 'checking' }));
    const far = await p.evaluate(async () => {
      const N = 'https://en.numista.com/', mk = (id, url, thumb) => ({ id, kind: 'coin', name: 'Far ' + id, ctype: 'Far ' + id, asw: 0, qty: 1, cost: 1, value: 1, nid: id, nimg: { url, thumb, credit: 'Someone', lic_name: 'CC' } });
      const a = mk(901, N + 'good.jpg'), b = mk(902, N + 'no.jpg', N + 'good-small.jpg'), c = mk(903, N + 'no2.jpg', N + 'no3.jpg');
      items.push(a, b, c); render(); const first = ph(a).slice(0, 5);
      for (let k = 0; k < 40 && !(nimgUrl(a) && nimgUrl(b) && farBad(c)); k++) await new Promise(r => setTimeout(r, 100));
      const card = document.querySelector('.card[data-id="901"] .art'), out = { first, a: nimgUrl(a), b: nimgUrl(b), c: ph(c).slice(0, 5), bad: farBad(c), card: card && card.getAttribute('style') };
      detail(903, 'entry'); out.msg = /would not hand over/.test($('idlg').textContent);
      detail(901, 'entry'); out.credit = /Someone/.test($('idlg').textContent);
      if ($('idlg').open) $('idlg').close(); items = items.filter(x => x.id < 901 || x.id > 903); render(); return out });
    ok('refused Numista picture: this device loads it, card shows it with credit', far.first === 'data:' && /good\.jpg/.test(far.a) && /good\.jpg/.test(far.card || '') && far.credit, JSON.stringify(far));
    ok('small Numista version is the second try, then the drawn coin and a plain message', /good-small/.test(far.b || '') && far.c === 'data:' && far.bad && far.msg, JSON.stringify(far));
    await p.unroute('https://en.numista.com/**');
    // a copy is kept in the vault: by itself when Numista allows it, otherwise through the item view
    const keepRun = async (id, cors) => {
      await p.route('https://en.numista.com/**', r => r.fulfill({ status: 200, contentType: 'image/png', headers: { 'access-control-allow-origin': cors ? '*' : 'https://en.numista.com' }, body: PIC }));
      await p.evaluate(async id => { keepNo = false; items.push({ id, kind: 'coin', name: 'Keep ' + id, ctype: 'Keep ' + id, asw: 0, qty: 1, cost: 1, value: 1, nid: id, nimg: { url: 'https://en.numista.com/k' + id + '.png', credit: 'Someone', lic_name: 'CC' } }); save(); await pending; render() }, id);
    };
    const kept = id => p.waitForFunction(id => { const i = items.find(x => x.id === id); return i && i.nimg && i.nimg.file }, id, { timeout: 8000 }).then(() => true, () => false);
    await keepRun(911, true);
    ok('Numista picture is copied into the vault by itself when allowed', await kept(911) && await p.evaluate(() => /^\/media\/numista-911-obv/.test(nimgUrl(items.find(x => x.id === 911)))));
    await p.unroute('https://en.numista.com/**');
    await keepRun(912, false); await p.waitForFunction(() => keepNo);
    await p.evaluate(() => { detail(912, 'entry'); if (!$('idlg').open) $('idlg').showModal() });
    ok('when copying is not allowed the item view offers to keep it', await p.locator('#idlg .keep img').count() === 1);
    if (process.env.KEEP_SHOT) for (const w of [390, 1200]) { const v = p.viewportSize(); await p.setViewportSize({ width: w, height: 844 }); await p.locator('#idlg .keep').scrollIntoViewIfNeeded(); await p.screenshot({ path: process.env.KEEP_SHOT + w + '.png' }); await p.setViewportSize(v); }
    await p.setInputFiles('#idlg [data-keepfile]', { name: 'k.png', mimeType: 'image/png', buffer: PIC });
    ok('chosen picture is kept with its credit and the offer goes away', await kept(912) && await p.locator('#idlg .keep').count() === 0 && /Someone/.test(await p.textContent('#idlg')));
    await p.evaluate(async () => { $('idlg').close(); items = items.filter(x => x.id !== 911 && x.id !== 912); save(); await pending; render() });
    await p.unroute('https://en.numista.com/**'); errors.splice(errs0);

    // export and restore
    const exp = await (await ctx.request.get(base + '/api/export')).json();
    ok('export embeds pictures', JSON.stringify(exp).includes('data:image/'));
    fs.writeFileSync(path.join(data, 'backup.json'), JSON.stringify(exp));
    await p.click('[data-pin]', { timeout: 500 }).catch(() => {});
    await p.click('#menuBtn'); await p.click('#dataBtn');
    await p.setInputFiles('#rfile', path.join(data, 'backup.json')); await p.waitForSelector('#rbtns:not([hidden])');
    await p.click('#rsgo'); await p.waitForFunction(() => /Restored/.test(document.getElementById('rmsg').textContent));
    ok('restore keeps the entries', (await p.locator('.card').count()) === 4);
    await p.click('#dclose');

    // service worker, manifest, icons
    await p.waitForTimeout(500);
    ok('service worker registered', await p.evaluate(async () => !!(await navigator.serviceWorker.getRegistration())));
    const mf = await (await ctx.request.get(base + '/manifest.webmanifest')).json();
    ok('manifest has name and icons', mf.short_name === 'Vanderbilt-Smythe Vault' && mf.icons.length === 3);
    for (const f of ['icon-192.png', 'icon-512.png', 'apple-touch-icon.png']) ok('icon ' + f, (await ctx.request.get(base + '/' + f)).ok());
    const sw = await (await ctx.request.get(base + '/sw.js')).text();
    ok('service worker carries the version', sw.startsWith('const VERSION = "' + fs.readFileSync(path.join(root, 'VERSION'), 'utf8').trim()), sw.slice(0, 60));

    // the version banner appears if the server reports a different version
    await p.evaluate(() => { ver = 'old'; }); await p.evaluate(() => poll()); await p.waitForTimeout(300);
    ok('new-version banner shows', await p.isVisible('#newver'));

    // phone layout screenshot
    const m = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
    const mp = await open(m); ok('phone sign-in page and app both use the new name', (await mp.textContent('.bar .bn')) === 'Vanderbilt-Smythe Vault'); await mp.waitForTimeout(400);
    await mp.click('#menuBtn'); await mp.screenshot({ path: path.join(os.tmpdir(), 'sv-mobile.png'), fullPage: false });
    ok('no horizontal scroll on a phone', await mp.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    // zoom is off only when opened from the iPhone Home Screen
    const zoom = pg => pg.evaluate(() => { const e = new Event('gesturestart', { bubbles: true, cancelable: true }); document.body.dispatchEvent(e);
      return { vp: document.querySelector('meta[name="viewport"]').content, ta: getComputedStyle(document.documentElement).touchAction, stopped: e.defaultPrevented }; });
    const z0 = await zoom(mp); ok('zoom still works in a browser tab', !/user-scalable/.test(z0.vp) && z0.ta === 'auto' && !z0.stopped, JSON.stringify(z0));
    await m.addInitScript(() => Object.defineProperty(navigator, 'standalone', { value: true }));
    const so = await browser.newContext({ viewport: { width: 390, height: 844 } }); // signed out, so it stays on the sign-in page
    await so.addInitScript(() => Object.defineProperty(navigator, 'standalone', { value: true }));
    const sp = await so.newPage(); await sp.goto(base + '/signin'); await sp.waitForSelector('#go:visible'); await mp.goto(base + '/');
    for (const [u, pg] of [['app', mp], ['sign-in page', sp]]) {
      const z = await zoom(pg); ok('zoom is off in the Home Screen ' + u, /maximum-scale=1, user-scalable=no/.test(z.vp) && z.ta === 'pan-x pan-y' && z.stopped, JSON.stringify(z)); }
    const csp = errors.filter(e => /Content Security Policy|Refused to/.test(e));
    ok('no CSP violations', csp.length === 0, csp.join(' | '));
    const other = errors.filter(e => !/Content Security Policy|Refused to|fonts\.g|net::ERR|Failed to load resource/.test(e));
    ok('no script errors', other.length === 0, other.join(' | '));
  } catch (e) { fails++; console.log('FAIL crashed: ' + e.stack); }
  await browser.close(); srv.kill('SIGTERM'); fs.rmSync(data, { recursive: true, force: true });
  console.log(fails ? `\n${fails} FAILED` : '\nALL PASSED'); process.exit(fails ? 1 : 0);
})();
