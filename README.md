# Bazaar Dashboard

Backtest, paper trading aur (alag se, lock ke saath) live trading, Groww Trading API par. App aapke apne computer par chalta hai.

## Chalana

Python 3.10 se 3.13 chahiye ([python.org](https://www.python.org/downloads/)).

- **Windows:** `run.bat` par double-click karo.
- **Mac / Linux:** terminal me is folder ke andar `bash run.sh` chalao.

Pehli baar install me kuch minute lagte hain. Phir browser me http://127.0.0.1:8321 khulega. Bina Groww keys ke bhi Backtest aur Paper Trading chalte hain (Yahoo Finance ke delayed prices par).

## Groww jodna

1. Groww par Trading API subscription lo: https://groww.in/trade-api
2. https://groww.in/trade-api/api-keys par "Generate TOTP token" dabao.
3. `.env.example` ko `.env` naam se copy karo, token `GROWW_API_KEY` me aur secret `GROWW_TOTP_SECRET` me daalo.
4. App dobara chalao, Settings me "Connection test karo" dabao.

`.env` file kisi ko mat bhejo aur kisi chat me paste mat karo.

## Live trading

Asli order ke liye Groww par registered **static IP** zaroori hai. `.env` me `LIVE_TRADING=on` karo, limits chuno, app dobara chalao. Phir har baar:

lock kholo (15 minute) → order check karo → confirm karo.

- Sirf NSE delivery (CNC), Limit aur Stop-loss orders. Market, intraday aur F&O nahi.
- App khud se koi order nahi lagata. Backtest ki strategy live order me nahi badalti.
- Jawab na aaye to status UNKNOWN dikhta hai aur app dobara order nahi bhejta. Groww app me order list dekho.
- App ki limits sirf isi app ke orders ginti hain, Groww app se lagaye orders nahi.

## Simplifications

- Backtest: ek share, daily candles, sirf khareed-kar-bechna. Dividend shamil nahi. Signal close par, order agle open par.
- Charges groww.in/pricing (Dec 2026) se liye andaze hain (`core.py` me `charges`).
- Paper: orders usi din ke liye; app band ho to pending orders check nahi hote. T+1 settlement nahi dikhaya gaya.

Data `data/` folder me rehta hai. Tests: `pip install pytest httpx && python -m pytest`.

Sirf seekhne aur apne upyog ke liye. Investment advice nahi.

Domain par host karne ke liye: [deploy/README.md](deploy/README.md)
