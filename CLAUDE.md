# Notes for Claude (read this first in any new session)

Smith Vault & Co. Ledger is a self-hosted tracker for coins, bullion and paper currency. The owner
(GitHub user `pootsounds`, repo `smith-vault`) is a collector, not a developer: explain in plain
words, keep answers short, and say plainly what was and was not verified. The owner asks for changes
in chat and expects them made here and pushed to `main`; they then press "Update now" in the app.
Do the change, run the tests, commit with a clear one-line message, push. Do not ask permission for
ordinary design changes. Ask only when a choice cannot be undone or could reasonably go either way.

## Rules that must not be broken

- **No third-party dependencies** on the server. Standard library only, Python 3.11 compatible (no 3.12-only syntax).
  The only optional import is Pillow in `tools/make_icons.py`.
- **Secrets never leave the server.** API keys live in env or the `settings` table; no endpoint returns them;
  error text is redacted (`spot._redact`). Add a test when adding anything that touches a key.
- **Everything from outside is sanitized** in `sanitize.py` before storage. `static/app.js` `sanitizeBackup` mirrors it
  for the restore preview only; the server is the authority. Pictures must be files in `data/media` (`media.py`).
- **Network calls** go through `httpc.py` (https only, no redirects, size cap). Custom spot feeds are checked for private addresses.
  Numista pictures only from `*.numista.com`.
- **Sign-in** is in `auth.py`: own user name and password (PBKDF2 hash) or none, chosen on first run; `VAULT_PASSWORD` is only a fallback. Cookie sessions (hash stored), Basic accepted for scripts. The in-app updater is offered only when a password is required.
- **Writes require** the `X-SV: 1` header and a matching Origin (CSRF guard with Basic auth). The CSP forbids inline scripts: keep JS in `app.js`.
- **Money logic** lives in `val()` in `app.js`: bullion = oz x purity x qty x spot; coin = max(unit value, silver melt) x qty;
  note = manual value. Exception (owner's choice): any item with a Numista link is valued at its own price (`nman`) if set, else the stored Numista price for its condition (`ngrade`, default unc, from `nprice.prices`), x qty, instead. Numista prices refresh every 24 hours (setting `numista_prices_mode`, auto or manual) and on the "Update Numista prices now" button; items with `nman` are skipped. Private stock (`kind` "stock": `shares`, `value` = price per share the owner enters, `vdate`, `vsrc`, `vhist` of earlier prices with their source, `divs` of dividends paid per share; dividends are shown, not added to value) = shares x price; it is part of the vault total, which is split into Metals (bullion), Numismatic (coins and paper) and Private stock. Stock cards use the same card styles; the picture is `img` (evened out in the browser by `toneLogo` per the Appearance "Company logos" choice, `lo` in vault-look: one tone, grayscale or original), either the owner's own or a logo found on the company website (`site`) by `logo.py` (https only, public addresses checked on every redirect hop, JPEG/PNG/WebP only, PNG taken out of .ico, never SVG). Held items are those without `sold`. Do not change valuation without asking.
- **No `type=password` input may sit in the main page** unless it is on screen (the PIN box is plain text until the lock shows; Data and security clears its boxes on close). A hidden password box makes Bitwarden and similar managers treat the page as a login form and decorate the search box. `tests/e2e.js` checks this.
- **Ornaments** (Appearance, `orn` in `vault-look` as `o`; list `ORN` and artwork `bakeOrn` in `app.js`; CSS at the end of `style.css`): engraved borders, corners and rules (framed, rosette, engraved edges, hairline corners, classical key, ledger paper). The artwork is drawn as inline SVG in the theme's own gold and set as CSS variables (`--o-*`), shown through `.card::after` and `.total::after` keyed on `html[data-orn]`. Each profile in `PROF` has a fourth value, its ornament; with nothing saved the one for the current profile is used. Keep ornaments behind or around content and `pointer-events:none`; the Appearance samples use `.osc`, not `.card` (tests count `.card`).
- **localStorage keys** (`vault-priv`, `vault-look`, `vault-pin`, `vault-pinlen`, `vault-name`) are per-device conveniences only. Vault data is on the server.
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
smith_vault/update.py    git-based self update (server checks GitHub every 30 minutes, `_update_watch`, and again when a page opens or refreshes via `GET /api/update/status`, at most once a minute; /api/rev carries `update.behind`, and the app shows a notice with Update now only when something is waiting)
smith_vault/static/      index.html, style.css, app.js, sw.js, manifest, icons
deploy/                  install.sh, systemd unit, smith-vault-update
tests/                   unittest suite + e2e.js (real browser against the real server)
```

Data flow: the browser keeps `items` in memory; `save()` sends only the changes to `POST /api/sync`; other devices pick them up
through `GET /api/rev` polling. `nimg` on an item (Numista picture, credit, license, and picture width/height `w`/`h`) is owned by the server. Any real picture (Numista or your own) gets a wide frame with its own proportions when it is at least 1.12 times wider, or 1.12 times taller, than square (sizes come from `nimg.w`/`h` or are measured in the browser); the drawn placeholder uses the name (bar, ingot, brick).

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
- `deploy/install.sh` has been syntax-checked but not run on a fresh container.
- The Google font "Abril Fatface" (brand name) loads from Google Fonts; offline it falls back to Georgia.
- The PIN lock is a screen hider, not security. The server password plus HTTPS/Tailscale is the security.

## Ideas the owner has not asked for yet
Sync Appearance choices across devices; a value-over-time chart from `spot_history`; photos from the phone camera on the add form.
