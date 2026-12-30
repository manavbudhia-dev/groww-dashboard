# Bazaar Dashboard

Backtest, paper trading aur (alag se, lock ke saath) live trading, Groww Trading API par. App aapke apne computer par chalta hai.

## Chalana

Python 3.10 se 3.13 chahiye ([python.org](https://www.python.org/downloads/)).

- **Windows:** `run.bat` par double-click karo.
- **Mac / Linux:** terminal me is folder ke andar `bash run.sh` chalao.

Pehli baar install me kuch minute lagte hain. Phir browser me http://127.0.0.1:8321 khulega. Prices, Backtest aur Paper Trading ke liye Groww keys aur active Trading API subscription chahiye; Journal bina iske bhi chalta hai.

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

## Dashboard P&L

Gross - charges = Net, sirf beche hue shares par; kharid ke charges bikri ke hisaab se bante hain. Khule trades ka P&L alag dikhta hai. Paper, Groww aur haath se likhe trades kabhi jode nahi jaate. Light/dark theme ka button side menu me hai.

## Trade Journal

- Paper trades apne aap aate hain. Groww ke aaj ke delivery orders har 10 minute me (market ke samay) apne aap aate hain, ya button se. Purane trades "+ Trade likho" se jodo.
- Groww API sirf aaj ke orders deta hai, isliye jis din app band tha us din ke trades haath se likhne honge.
- P&L me charges ka andaza shamil hai. R = kamai ÷ plan kiya hua risk (stop-loss likhne par).

## Purane daily prices kaise saaf hote hain

- `history.py` Groww ke do endpoint se data chunks me laata hai aur jaisa mila waisa `raw_candles` table me rakhta hai. Fail hua ya adhoora chunk poora nahi maana jaata, dobara manga jaata hai.
- Do endpoint isliye: naye wale me kai din `open` khaali ya galat aata hai; purane wale (jise Groww band karne wala hai) me sahi. Purana band hua to app un dino ko gayab dikhayega, price banayega nahi.
- Gayab din NSE ke trading calendar se pakde jaate hain (`nse_calendar.py`). **Har December agle saal ki holiday list jodo.**
- Split/bonus sirf `corporate_actions.py` ki list se adjust hota hai, har entry ke source ke saath. List me na ho to sirf warning aati hai.
- Namumkin candle: High din ke close aur aas-paas ke close, teeno ke 2 guna se upar; Low teeno ke aadhe se neeche; Close dono taraf ke close ke 3 guna se upar ya tihaai se neeche; ya High/Low ka Open/Close se mel na khana. Ek baar dobara manga jaata hai, phir doosre endpoint ka sahi price liya jaata hai, warna woh din hata kar warning. Sirf bada move hone se koi candle nahi hatti.
- Report: `python history.py RELIANCE TCS`

## Simplifications

- Backtest: ek share, daily candles, sirf khareed-kar-bechna. Dividend shamil nahi. Signal close par, order agle open par.
- Charges groww.in/pricing (Dec 2026) se liye andaze hain (`core.py` me `charges`).
- Paper: orders usi din ke liye; app band ho to pending orders check nahi hote. T+1 settlement nahi dikhaya gaya.

Data `data/` folder me rehta hai. Tests: `pip install pytest httpx && python -m pytest`.

Sirf seekhne aur apne upyog ke liye. Investment advice nahi.

Domain par host karne ke liye: [deploy/README.md](deploy/README.md)
