# Smith Vault & Co. Ledger

A private ledger for your coins, bullion, and paper currency. It runs on your own server (for
example a Proxmox LXC container), values everything at live spot prices, and works like an app
on your phone.

- Bullion valued by metal, weight, and purity at spot. Classic US silver coins valued at the
  higher of your own grade price or silver melt.
- Gain and loss by metal, sold items and realized gains, search and sort, a hide-amounts button.
- Prices from MetalCharts (default), gold-api.com (free, no key), MetalpriceAPI, GoldAPI.io, any JSON feed you point it at, or
  typed by hand. A monthly call budget stops it before your plan's limit.
- Optional Numista lookup, with each picture's credit and license shown on the card.
- Your own pictures, CSV export, full backup and restore.
- Updates itself from this GitHub repository when you ask it to.

There is nothing to install except Python 3.11 or newer and git. The server uses only Python's
standard library.

## Install on a Proxmox LXC container

1. Create a Debian 12 container (1 CPU, 512 MB memory, 4 GB disk is plenty) and open its console as root.
2. Download and run the installer. The repository is public, so no key or login is needed:

   ```
   apt-get update && apt-get install -y git
   git clone https://github.com/pootsounds/smith-vault.git /root/sv-setup
   bash /root/sv-setup/deploy/install.sh
   ```

3. It starts the service. Open `http://<container address>:8000` right away. The first screen
   lets you choose your own user name and password, or skip the password if the server is only on
   a private network. Do this promptly: until you do, anyone who reaches the address could set it first.
   You can delete `/root/sv-setup` afterwards.

Installing from a private fork instead? Give the installer its SSH address
(`bash /root/sv-setup/deploy/install.sh git@github.com:you/your-fork.git`). It makes a key and
shows it, so you can add it on GitHub under Settings > Deploy keys (leave "Allow write access" off).

Already installed with the old key-based steps? Nothing to do: updates keep working. To switch
to HTTPS later, run `runuser -u smithvault -- git -C /opt/smith-vault remote set-url origin https://github.com/pootsounds/smith-vault.git`.

Change the user name or password, turn the password off, or sign out later from the menu
(top right) > Data and security > Sign-in. Passwords are stored only as salted hashes.
A `VAULT_PASSWORD` in `/etc/smith-vault.env` still works as a fallback, but your own choice in the app wins.

## Put it behind HTTPS (needed for the phone app)

Phones only install this as a proper app, with its offline shell and icon, over HTTPS. The
easiest private way is Tailscale: install Tailscale on the container and your phone, then on the
container run

```
tailscale serve --bg 8000
```

and open the `https://<name>.<tailnet>.ts.net` address it prints. Nothing is exposed to the
internet. On the phone, use Share > Add to Home Screen (iPhone) or Install app (Android).
Avoid opening port 8000 to the public internet. Over plain http the password crosses the network
unencrypted; HTTPS (Tailscale) fixes that.

## Updating

Two ways, both back up the database first:

- In the app: Data and security > Updates > Check for updates > Update now. (Offered only when a password is required, since it changes the server.)
- On the server: `smith-vault-update` (or `smith-vault-update --check`).

Open apps show a "new version is ready" bar, and the page reloads onto the new version.
If the server has changes of its own that GitHub does not, or files were edited by hand, the
update stops instead of overwriting them.

## Where things live

| Path | What |
| --- | --- |
| `/opt/smith-vault` | the program (a git clone of this repository) |
| `/var/lib/smith-vault/data` | your vault: `vault.db`, `media/` pictures, `backups/` |
| `/etc/smith-vault.env` | settings and optional keys (see `.env.example`) |

Back up `/var/lib/smith-vault/data`, or use Data and security > Full backup, which also embeds
your pictures. Database copies are kept automatically before every update and restore (newest 14).

## Spot price sources and keys

Choose the source under Data and security. Keys can be pasted there (stored in the server's
private data folder, never sent back to the browser) or set in `/etc/smith-vault.env`.
gold-api.com is free and needs no key or account: pick it and press Use. A custom source can be any https JSON feed; addresses on private networks are refused unless
`SPOT_ALLOW_PRIVATE=1`.

## What has and has not been checked

Automatic tests cover the server, the app in a real browser, backup and restore, login, the
update mechanism, and the spot price and Numista logic with simulated responses. Not yet checked
against the real services: the response formats of MetalCharts, MetalpriceAPI, GoldAPI and the
Numista picture fields (only the license field names come from Numista's documentation), the
installer on a fresh Debian container, and the phone "Add to Home Screen" flow. Check the first
real price fetch and the first Numista lookup and report anything odd.

## Development

```
python3 -m unittest discover -s tests -t .    # server tests
node tests/e2e.js                             # browser test (needs: npm i playwright)
VAULT_PORT=8000 DATA_DIR=/tmp/sv python3 -m smith_vault
```

See `CLAUDE.md` for how the code is organized and the rules for changing it.

## App icon

The icon is a polished gold bank-vault door on a charcoal tile, drawn in the style of an iOS app icon. `branding/` holds it as SVG, ICO and PNG (512 and 1024 px) for use anywhere else. `node tools/make_icons.js` redraws every size (uses the Playwright that the tests already install).
