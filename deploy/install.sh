#!/usr/bin/env bash
# Installs Smith Vault & Co. Ledger on a Debian 12 (or Ubuntu) machine or LXC container.
# Run as root:   bash install.sh git@github.com:pootsounds/smith-vault.git
# For a private repository over SSH it reuses /root/.ssh/id_ed25519 (the deploy key used to
# download this script) or, if there is none, makes a new one and waits while you add it on GitHub.
set -euo pipefail
REPO="${1:-}"
[[ $EUID -eq 0 ]] || { echo "Run this as root."; exit 1; }
[[ -n "$REPO" ]] || { echo "Usage: bash install.sh <git address of the repository>"; exit 1; }
APP=/opt/smith-vault HOME_DIR=/var/lib/smith-vault ENVFILE=/etc/smith-vault.env

apt-get update -qq
apt-get install -y -qq python3 git ca-certificates openssh-client >/dev/null
python3 - <<'PY'
import sys
sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11 or newer is needed.")
PY

id -u smithvault >/dev/null 2>&1 || useradd --system --home-dir "$HOME_DIR" --create-home --shell /usr/sbin/nologin smithvault
chmod 700 "$HOME_DIR"
as_app() { runuser -u smithvault -- env HOME="$HOME_DIR" "$@"; }

if [[ "$REPO" == git@* || "$REPO" == ssh://* ]]; then
  KEY="$HOME_DIR/.ssh/id_ed25519"
  if [[ ! -f "$KEY" ]]; then
    as_app mkdir -p "$HOME_DIR/.ssh"; as_app chmod 700 "$HOME_DIR/.ssh"
    if [[ -f /root/.ssh/id_ed25519 ]]; then
      # reuse the deploy key that was used to download this installer
      install -o smithvault -g smithvault -m 600 /root/.ssh/id_ed25519 "$KEY"
      install -o smithvault -g smithvault -m 644 /root/.ssh/id_ed25519.pub "$KEY.pub"
    else
      as_app ssh-keygen -q -t ed25519 -N "" -C "smith-vault-server" -f "$KEY"
      echo; echo "Add this key on GitHub: your repository > Settings > Deploy keys > Add deploy key"
      echo "(leave 'Allow write access' OFF):"; echo; cat "$KEY.pub"; echo
      read -r -p "Press Enter once the key is added... " _
    fi
  fi
fi

if [[ -d "$APP/.git" ]]; then
  echo "Already installed in $APP, leaving the files as they are."
else
  mkdir -p "$APP"; chown smithvault: "$APP"
  as_app env GIT_SSH_COMMAND="ssh -o StrictHostKeyChecking=accept-new" git clone "$REPO" "$APP"
fi

mkdir -p "$HOME_DIR/data"; chown -R smithvault: "$HOME_DIR"; chmod 700 "$HOME_DIR/data"

if [[ ! -f "$ENVFILE" ]]; then
  PASS=$(python3 -c "import secrets; print(secrets.token_urlsafe(14))")
  sed "s/^VAULT_PASSWORD=.*/VAULT_PASSWORD=$PASS/" "$APP/.env.example" > "$ENVFILE"
  chown root:smithvault "$ENVFILE"; chmod 640 "$ENVFILE"
  echo "Login password (also saved in $ENVFILE): $PASS"
fi

install -m 644 "$APP/deploy/smith-vault.service" /etc/systemd/system/smith-vault.service
install -m 755 "$APP/deploy/smith-vault-update" /usr/local/bin/smith-vault-update
systemctl daemon-reload
systemctl enable --now smith-vault
sleep 2
systemctl --no-pager --lines=3 status smith-vault || true
echo
echo "Smith Vault is running on port 8000. Open http://$(hostname -I | awk '{print $1}'):8000 and sign in with any user name and the password above."
echo "For phones, put it behind HTTPS (see the README: Tailscale)."
