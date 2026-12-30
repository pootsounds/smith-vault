# Notes for Claude (read this first in any new session)

Smith Vault & Co. Ledger is a self-hosted tracker for coins, bullion and paper currency. The owner
(GitHub user `pootsounds`, repo `smith-vault`) is a collector, not a developer: explain in plain
words, keep answers short, and say plainly what was and was not verified. The owner asks for changes
in chat and expects them made here and pushed to `main`; they then press "Update now" in the app.
Do the change, run the tests, commit with a clear one-line message, push. Do not ask permission for
ordinary design changes. Ask only when a choice cannot be undone or could reasonably go either way.

## Rules that must not be broken

- **No third-party dependencies** on the server. Standard library only, Python 3.11 compatible (no 3.12-only syntax).
  App icons are drawn by `tools/make_icons.js` (one SVG master rendered by the Playwright the tests already use;
  run `node tools/make_icons.js`). It writes `smith_vault/static/*` icons and copies into `branding/`. No Pillow.
- **Secrets never leave the server.** API keys live in env or the `settings` table; no endpoint returns them;
  error text is redacted (`spot._redact`). Add a test when adding anything that touches a key.
- **Everything from outside is sanitized** in `sanitize.py` before storage. `static/app.js` `sanitizeBackup` mirrors it
  for the restore preview only; the server is the authority. Pictures must be files in `data/media` (`media.py`).
- **Network calls** go through `httpc.py` (https only, no redirects, size cap). Custom spot feeds are checked for private addresses.
  Numista pictures only from `*.numista.com`.
- **Sign-in** is in `auth.py`: own user name and password (PBKDF2 hash) or none, chosen on first run; `VAULT_PASSWORD` is only a fallback. Cookie sessions (hash stored), Basic accepted for scripts. The in-app updater is offered only when a password is required.
- **Writes require** the `X-SV: 1` header and a matching Origin (CSRF guard with Basic auth). The CSP forbids inline scripts: keep JS in `app.js`.
- **Money logic** lives in `val()` in `app.js`: bullion = oz x purity x qty x spot; coin = max(unit value, silver melt) x qty;
  note = manual value. Exception (owner's choice): any item with a Numista link is valued at its own price (`nman`) if set, else the stored Numista price for its condition (`ngrade`, default unc, from `nprice.prices`), x qty, instead. Numista prices refresh every 24 hours (setting `numista_prices_mode`, auto or manual) and on the "Update Numista prices now" button; items with `nman` are skipped. Private stock (`kind` "stock": `shares`, `value` = price per share the owner enters, `vdate`, `vsrc`, `vhist` of earlier prices with their source, `divs` of dividends paid per share; dividends are shown, not added to value) = shares x price; it is part of the vault total, which is split into Metals (bullion), Numismatic (coins and paper) and Private stock. Stock cards use the same card styles; the picture is `img` (evened out in the browser by `toneLogo` per the Appearance "Company logos" choice, `lo` in vault-look: one tone, grayscale or original), either the owner's own or a logo found on the company website (`site`) by `logo.py` (https only, public addresses checked on every redirect hop, JPEG/PNG/WebP only, PNG taken out of .ico, never SVG). Crypto (`kind` "crypto", owner's choice, added like private stock): `coin` (one of the 14 in `crypto.COINS`), `addrs` = public receive addresses or the account's extended public key (xpub/ypub/zpub/Ltub/Mtub, from Ledger Live > Edit account > Advanced); never private keys or recovery words (`crypto.clean_entry` refuses them, the form warns). The server owns `cbal` (`amt` coins, `usd` price per coin, `ts`, `pts`, `msg`, `per` per entry, `kinds` address type found per key); `/api/sync` never takes it from the browser and drops it when the coin or addresses change. `crypto.py` derives addresses from the xpub itself (BIP32 public derivation, receive and change, gap 20; tested against the BIP44/49/84 vectors), balances from mempool.space / litecoinspace.org (confirmed only), prices from the source the owner picks in the menu's Crypto section (setting `crypto_src`: Kraken (default since 1.7.0: every market coin, 5 years of history in one answer, no tight free limits), Coinbase, Bitstamp or CoinGecko; the card names the source), all keyless, at the pace the owner picks (setting `crypto_sec`, `crypto.CHOICES`, 30 seconds to 1 hour, default 30 minutes; chosen in the Add form and in the menu, not in the edit form; counted from when the last check finished; `_background` looks every 10 seconds) in `_background` and on "Check now" (`POST /api/crypto/refresh`). Value = `cbal.amt` x `cbal.usd`; part of the vault total under Crypto (fourth subtotal). A failed lookup keeps the last numbers and shows `msg` on the card. Held items are those without `sold`. Do not change valuation without asking.
- **No `type=password` input may sit in the main page** unless it is on screen (the PIN box is plain text until the lock shows; Data and security clears its boxes on close). A hidden password box makes Bitwarden and similar managers treat the page as a login form and decorate the search box. `tests/e2e.js` checks this.
- **localStorage keys** (`vault-priv`, `vault-look`, `vault-pin`, `vault-pinlen`, `vault-name`, `vault-geo`) are per-device conveniences only. Vault data is on the server.
- Default display name is "Smith Vault & Co. Ledger"; the owner can change "Smith" to their last name in Data and security (`owner_name` setting, applied by `brand.js`). Internal names are `smith-vault` / `smith_vault` (avoids clashing with HashiCorp Vault).
- Design is dark charcoal and gold, old-west-bank feel. Keep new UI in the same style (see `style.css` tokens). Text in the UI is plain, no jargon.

## Layout

```
smith_vault/server.py    HTTP server, routes, auth, static files, background spot refresh
smith_vault/db.py        SQLite (items as JSON rows, settings, spot_history, type_cache), revision counter, backups
smith_vault/sanitize.py  validation of items / backups
smith_vault/media.py     picture storage and cleanup
smith_vault/spot.py      spot providers, budgets, parsing
smith_vault/numista.py   Numista search/attach with credit and license
smith_vault/logo.py      company logo finder for private stock
smith_vault/crypto.py    crypto balances: xpub address derivation, mempool.space / litecoinspace.org lookups, prices from the chosen source (Kraken default, Coinbase, Bitstamp, CoinGecko)
smith_vault/coins.py     the other 12 coins (1.12.0): address checksums and keyless balance lookups (public RPC nodes, Koios, Horizon, Haskoin, BlockCypher, Blockbook). An error must raise, never read as zero. Account keys only for btc, ltc, doge, bch; Cardano finds the whole wallet from one address; Dogecoin answers are kept 5 minutes and Blockbook calls spaced 65 seconds because its free limits are tight
smith_vault/market.py    crypto market watch under the spot prices: price lines for up to three coins (setting `crypto_watch`, 12 in `COINS`, default btc/eth/ltc; none = section hidden) over a span (setting `crypto_range`, Day to 5 Years) from `crypto_src`, cached per range (2 minutes for Day up to 1 hour for 3 Months and longer), `GET /api/crypto/market`; CoinGecko's free tier stops at 1 year, so its 5 Years line comes from Kraken and the page says so. Coins stack as full-width rows on every screen width
smith_vault/metals.py    metal charts inside Spot prices (1.10.0): a line per metal over a span (setting `metal_range`, same spans as crypto, own setting), `GET /api/metals/market`. Day and Week come from `spot_history` (fetched prices only, never `manual`) when it reaches back at least half the span; otherwise, and for Month and longer, COMEX futures (GC=F, SI=F, PL=F, PA=F) from Yahoo Finance's keyless chart answer, cached per range, labelled "Futures" on the tile. Futures run a little above spot (Dec 2026: gold/silver ~0.3%, platinum ~1.7%). Yahoo's Day line is the latest 24 hours of trading, so weekends show Friday's session
smith_vault/update.py    git-based self update (server checks GitHub every 30 minutes, `_update_watch`, and again when a page opens or refreshes via `GET /api/update/status`, at most once a minute; /api/rev carries `update.behind`, and the app shows a notice with Update now only when something is waiting)
smith_vault/static/      index.html, style.css, app.js, sw.js, manifest, icons
deploy/                  install.sh, systemd unit, smith-vault-update
tests/                   unittest suite + e2e.js (real browser against the real server)
```

Data flow: the browser keeps `items` in memory; `save()` sends only the changes to `POST /api/sync`; other devices pick them up
through `GET /api/rev` polling. `nimg` on an item (Numista picture, credit, license, and picture width/height `w`/`h`) is owned by the server. Any real picture (Numista or your own) gets a wide frame with its own proportions when it is at least 1.12 times wider, or 1.12 times taller, than square (sizes come from `nimg.w`/`h` or are measured in the browser); the drawn placeholder uses the name (bar, ingot, brick).

Refused Numista pictures (1.16.0): numista.com photos are behind a Cloudflare check that refuses the server (403, Dec 2026; the API itself works). `attach` then saves the link and price anyway and `nimg` carries `url`/`thumb` (numista.com only, `sanitize.numista_url`) instead of `file`; `farPic` in app.js has the browser load it, with the drawn placeholder until it really loads and a plain message in the item view if refused. A copy already on disk is kept. `link_missing()` at start gives older items their address from `type_cache`. An automated Chromium was refused too. Do not disguise the client to get around the check. The owner confirmed the browser-loaded picture shows on his device.

Keeping a copy (1.17.0): once the browser has loaded such a picture, `autoKeep` tries to read it (works only if Numista sends CORS permission; not known, could not be checked from here) and posts it to `POST /api/numista/picture?nid=`, where `keep_picture` stores it for every item of that type and swaps `url`/`thumb` for `file`, credit and license unchanged. If reading is refused it stops asking for that page load, and the item view shows a `.keep` box: copy and Paste, or choose the saved file. `api_sync` never lets a stale device replace a stored `file` with an address. Numista's API terms (8.4) allow an individual's personal project to store data; keep it private and never bulk-fetch.

Folding (1.8.0): the sections between the totals and Holdings (Spot prices, Crypto markets, Gain or loss by type) fold by tapping their title. A folded section still shows its main numbers as a condensed row (`.fsum`): spot prices and the gold/silver ratio, each watched coin with price, percent and a small line, each type's gain or loss plus the vault total. Which sections are folded is the server setting `fold` (list from `server.FOLDS`, None until the first choice), so every device follows. A new section added in that band needs an entry in `FOLDS`, in `FOLDSEC` in app.js, and its own condensed summary.

Folded spot sparklines (1.11.0): the folded Spot prices row (`#spotSum`, drawn by `drawSpotSum()` from both `render()` and `renderMetals()`) shows a small line per metal in its own color next to its live spot price. The line uses the metal chart data (`mmData`, same span as `metal_range`), drawn with the shared `spark()` helper that the crypto mini lines (`mkMini`) also use; the number shown is always the live spot price, not the chart's last point. `mmData` and the other mm variables are declared near the top of app.js because `render()` reads them (a later `let` would be a temporal dead zone error). On phones the folded row goes to one metal per line (`#mkt.folded .fsum:has(.spi .mksp)`), since two columns squash the lines. Checked with sample data and screenshots only, not against a real vault's price history.

Automatic light/dark (1.9.0): Appearance > Light and dark, "Always the same" or "Automatic". Setting `look.auto` = `{on, day, night}` (profile names from `PROF`; day must be a light profile, night a dark one), shared across devices like the rest of Appearance. Sun math is in app.js (`sunAlt`, `isDay`, `nextFlip`; checked against NOAA times); it switches at sunrise and sunset, checked every minute and when the app comes back into view. Rules: Automatic never overwrites the manual profile and colors (`p`/`s`), so turning it off brings the manual look back; the Numbers font stays manual. Location comes from the device (rounded to about 1 km) and is kept only in localStorage `vault-geo`, never sent to the server; without permission it falls back to a city guessed from the time zone. Browsers only share location on https, so on a plain http LAN address it always uses the time-zone guess.

## Versions

The version number is in the `VERSION` file (the app shows it with the git hash). 1.0.0 (commit `5468d1a`) is the defined starting point; it has no git tag (this sandbox cannot push tags or create releases, and the owner chose to leave it). For a later release, change `VERSION` and commit.

## Before every push

```
python3 -m unittest discover -s tests -t .
node --check smith_vault/static/app.js
node tests/e2e.js          # needs playwright (preinstalled in the Claude sandbox)
```
CI runs the same. If you change `static/`, the version shown in the app changes automatically (it includes the git hash), and open apps show a reload bar.

## Known unverified things

- Live response shapes of MetalCharts, MetalpriceAPI, GoldAPI and Numista picture fields were not checked against real accounts.
  Numista issue and price shapes (`/types/{id}/issues`, `/issues/{id}/prices`, grade `unc`) are also from documentation only. Parsers are written from documentation; if a real response differs, fix the parser and add the real shape as a test.
- Crypto: mempool.space, litecoinspace.org and the price and history answers of Kraken, Coinbase, Bitstamp and CoinGecko were checked live (Dec 2026; real shapes are in the tests). Bitstamp lists some coins only from recent dates (Dogecoin from late 2022), so its long lines are shorter. CoinGecko refused after about 5 quick calls in a row; the other three took 12. A real Ledger Live Litecoin xpub prefix was not seen; `xpub` and `Ltub` both work (address type then found from history). The 12 coins in `coins.py` were checked live with public addresses (Dec 2026), not with the owner's own. Not counted: staked ETH, SOL and AVAX, DOT in nomination pools, and tokens on networks other than main Ethereum. Do not use api.blockchain.info for Bitcoin Cash: it reported zero for funded addresses.
- Metal charts: Yahoo Finance chart answers for all four futures were checked live (Dec 2026, real shape in `tests/test_metals.py`). Yahoo does not officially support this feed; if it breaks, the tiles keep the last line and show a message.
- `deploy/install.sh` has been syntax-checked but not run on a fresh container.
- The Google font "Abril Fatface" (brand name) loads from Google Fonts; offline it falls back to Georgia.
- Automatic light/dark: the location prompt was not tried from an iPhone Home Screen app (only desktop browsers and Playwright).
- The PIN lock is a screen hider, not security. The server password plus HTTPS/Tailscale is the security.

## Ideas the owner has not asked for yet
A value-over-time chart from `spot_history`; photos from the phone camera on the add form.
