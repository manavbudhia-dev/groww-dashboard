#!/usr/bin/env bash
# Oracle server (Ubuntu ya Oracle Linux, x86 ya ARM) par app ko service banata hai. Dobara chalana safe hai (update ke liye bhi).
#   bash deploy/install.sh
# Koi port internet par nahi kholta: app 127.0.0.1 par rehta hai, Cloudflare Tunnel bahar se jodta hai.
set -euo pipefail
[ "$(id -u)" -ne 0 ] || { echo "Root se nahi, apne normal user (ubuntu / opc) se chalao."; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"; APP=/opt/groww-dashboard; ME="$(id -un)"

command -v curl >/dev/null && command -v tar >/dev/null || { echo "curl aur tar install karo."; exit 1; }
sudo mkdir -p "$APP"; sudo chown "$ME" "$APP"
tar -C "$SRC" --exclude=.git --exclude=venv --exclude=data --exclude=.env --exclude=__pycache__ -cf - . | tar -C "$APP" -xf -
[ -f "$APP/.env" ] || cp "$APP/.env.example" "$APP/.env"
chmod 600 "$APP/.env"; mkdir -p "$APP/data"; chmod 700 "$APP/data"

# uv apna Python 3.12 laata hai, isliye server ka purana Python chalega
export UV_PYTHON_INSTALL_DIR="$APP/python"
[ -x "$APP/bin/uv" ] || curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$APP/bin" UV_NO_MODIFY_PATH=1 sh
[ -d "$APP/venv" ] || "$APP/bin/uv" venv -q --python 3.12 "$APP/venv"
"$APP/bin/uv" pip install -q --python "$APP/venv/bin/python" -r "$APP/requirements.txt"
command -v restorecon >/dev/null && sudo restorecon -R "$APP" || true

sudo tee /etc/systemd/system/groww-dashboard.service >/dev/null <<UNIT
[Unit]
Description=Groww dashboard
After=network-online.target
Wants=network-online.target
[Service]
User=$ME
WorkingDirectory=$APP
Environment=DASH_NO_BROWSER=1 PYTHONUNBUFFERED=1
ExecStart=/usr/bin/env $APP/venv/bin/python app.py
Restart=on-failure
RestartSec=10
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload; sudo systemctl enable -q groww-dashboard

if ! grep -Eq '^PUBLIC_HOST=.+' "$APP/.env"; then
  echo; echo "App install ho gaya, abhi chalu nahi kiya. Pehle $APP/.env me PUBLIC_HOST aur CF_ACCESS_* bharo, phir:"; echo "  sudo systemctl restart groww-dashboard"; exit 0
fi
sudo systemctl restart groww-dashboard
for _ in $(seq 20); do sleep 1; curl -fs http://127.0.0.1:8321/healthz >/dev/null && { echo "Chal raha hai. Server ka bahar wala IP (Groww me yahi jodna): $(curl -4fs --max-time 8 https://api.ipify.org || echo 'pata nahi chala')"; exit 0; }; done
echo "App shuru nahi hua:"; sudo journalctl -u groww-dashboard -n 20 --no-pager; exit 1
