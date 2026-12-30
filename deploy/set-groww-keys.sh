#!/usr/bin/env bash
# Groww TOTP token + secret ko server ki .env me rakhta hai aur login test karta hai. Koi order nahi bhejta.
#   bash deploy/set-groww-keys.sh          (keys daalo + test)
#   bash deploy/set-groww-keys.sh --test   (sirf test, keys wahi)
# Dono cheezein type/paste karte waqt screen par nahi dikhti.
set -euo pipefail
APP="${APP_DIR:-/opt/groww-dashboard}"
[ -f "$APP/.env" ] || { echo "Pehle go-live.sh chalao: $APP/.env nahi mila."; exit 1; }
if [ "${1:-}" != "--test" ]; then
read -rsp "1) TOTP token paste karo, phir Enter (nahi dikhega): " GK; echo
read -rsp "2) TOTP secret paste karo, phir Enter (nahi dikhega): " GS; echo
cd "$APP"
GK="$GK" GS="$GS" "$APP/venv/bin/python" - <<'PY'
import os, re, sys
key, sec = os.environ.pop("GK").strip(), re.sub(r"[\s-]", "", os.environ.pop("GS")).upper()
if not re.fullmatch(r"[A-Za-z0-9._~+/=-]{20,}", key): sys.exit("Token sahi nahi lagta. Kuch save nahi hua, dobara chalao.")
if not re.fullmatch(r"[A-Z2-7]{16,}=*", sec): sys.exit("Secret sahi nahi lagta (A-Z aur 2-7 hota hai; 6 ank ka code nahi). Kuch save nahi hua, dobara chalao.")
new = {"GROWW_API_KEY": key, "GROWW_TOTP_SECRET": sec, "GROWW_API_SECRET": ""}
lines, seen = [], set()
for l in open(".env", encoding="utf8").read().splitlines():
    k = l.split("=", 1)[0].strip()
    if k in new: l = f"{k}={new[k]}"; seen.add(k)
    lines.append(l)
lines += [f"{k}={v}" for k, v in new.items() if k not in seen]
fd = os.open(".env.new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="utf8") as f: f.write("\n".join(lines) + "\n")
os.replace(".env.new", ".env"); print("Keys save ho gayi.")
PY
unset GK GS
sudo systemctl restart groww-dashboard
fi
cd "$APP"
echo "Groww login test..."
"$APP/venv/bin/python" - <<'PY'
import sys
import core, market
try:
    market.GROWW.connect(); print("GROWW LOGIN: OK")
except core.AppError as e: sys.exit(f"GROWW LOGIN: FAIL - {e}")
try: q = market.GROWW.quote("RELIANCE"); print("PRICE: OK - RELIANCE", q["ltp"], q["ts"])
except core.AppError as e: print("PRICE: FAIL -", e)
try:
    import datetime as dt, history
    e = core.now().date(); c = history.get("RELIANCE", str(e - dt.timedelta(days=1095)), str(e))["candles"]; print("HISTORY: OK -", len(c), "din,", c[0][0] if c else "-", "se")
except core.AppError as e: print("HISTORY: FAIL -", e)
try: market.GROWW.read("get_holdings_for_user"); print("ACCOUNT: OK")
except core.AppError as e: print("ACCOUNT: FAIL -", e)
print("LIVE TRADING:", core.env("LIVE_TRADING", "off"))
PY
