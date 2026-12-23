#!/usr/bin/env bash
# App install + login settings + Cloudflare Tunnel, ek saath. Dobara chalana safe hai.
#   bash deploy/go-live.sh DOMAIN TEAM.cloudflareaccess.com AUD EMAIL
# Tunnel token poocha jayega: woh screen par nahi dikhta aur is script se kahin likha nahi jaata (cloudflared use apni service me rakhta hai).
set -euo pipefail
[ $# -eq 4 ] || { echo "Aise chalao: bash deploy/go-live.sh DOMAIN TEAM.cloudflareaccess.com AUD EMAIL"; exit 1; }
[ "$(id -u)" -ne 0 ] || { echo "Root se nahi, normal user (ubuntu / opc) se chalao."; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"; ENVF="${APP_DIR:-/opt/groww-dashboard}/.env"

echo "[1/3] App install..."
bash "$HERE/install.sh" >/tmp/groww-install.log 2>&1 || { tail -25 /tmp/groww-install.log; echo "App install me dikkat. Upar ka text bhejo."; exit 1; }
setv() { case "$2" in *[!A-Za-z0-9@._+,-]*) echo "$1 me galat akshar hai."; exit 1;; esac
  if grep -q "^$1=" "$ENVF"; then sed -i "s|^$1=.*|$1=$2|" "$ENVF"; else echo "$1=$2" >> "$ENVF"; fi; }
setv PUBLIC_HOST "$1"; setv CF_ACCESS_TEAM "$2"; setv CF_ACCESS_AUD "$3"; setv CF_ACCESS_EMAIL "$4"

echo "[2/3] App chalu..."
bash "$HERE/install.sh" | tail -4

echo "[3/3] Tunnel..."
if ! systemctl is-active -q cloudflared; then
  if systemctl cat cloudflared >/dev/null 2>&1; then
    echo "cloudflared service pehle se hai par band hai. Yeh kisi doosre tunnel ki ho sakti hai, isliye maine use nahi chheda. Yeh line bhejo."; exit 1
  fi
  if ! command -v cloudflared >/dev/null; then
    case "$(uname -m)" in x86_64) A=amd64;; aarch64) A=arm64;; *) echo "CPU support nahi: $(uname -m)"; exit 1;; esac
    D="$(mktemp -d)"; curl -fsSL -o "$D/cloudflared" "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$A"
    sudo install -m 755 "$D/cloudflared" /usr/local/bin/cloudflared; rm -r "$D"
  fi
  echo "Cloudflare > Zero Trust > Networks > Tunnels > groww-dashboard ka install command (ya sirf token) paste karke Enter dabao."
  read -rsp "Paste (screen par nahi dikhega): " RAW; echo
  TOKEN="$(grep -oE 'eyJ[A-Za-z0-9+/=_-]{60,}' <<<"$RAW" | head -1 || true)"; unset RAW
  [ -n "$TOKEN" ] || { echo "Token nahi mila (eyJ... se shuru hota hai). Script dobara chalao."; exit 1; }
  sudo "$(command -v cloudflared)" service install "$TOKEN" >/dev/null 2>&1 || { echo "Tunnel service install nahi hui."; exit 1; }
  unset TOKEN; sleep 6
fi
systemctl is-active -q cloudflared && echo "Tunnel service chal rahi hai." || { echo "Tunnel band hai:"; sudo journalctl -u cloudflared -n 15 --no-pager | sed -E 's/eyJ[A-Za-z0-9+\/=_-]+/[token]/g'; exit 1; }
echo; echo "Ho gaya. Ab https://$1 kholo."
