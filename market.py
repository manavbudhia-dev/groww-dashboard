"""Prices and account access. Groww when keys are set, Yahoo Finance (delayed) as the no-keys fallback for data only."""
import csv, datetime as dt, io, json, threading, time
import requests
import core
from core import AppError, DATA, IST, env, now

INSTR_URL = "https://growwapi-assets.groww.in/instruments/instrument.csv"


class Instruments:
    """NSE cash 'EQ' series shares only, from Groww's public instrument file, refreshed once a day."""
    def __init__(self):
        self.by_symbol, self.lock, self.error = {}, threading.Lock(), None

    def load(self):
        with self.lock:
            f = DATA / "instruments.json"
            if self.by_symbol:
                return
            if f.exists() and time.time() - f.stat().st_mtime < 20 * 3600:
                self.by_symbol = json.loads(f.read_text("utf8")); return
            try:
                r = requests.get(INSTR_URL, timeout=60); r.raise_for_status()
                out = {}
                for x in csv.DictReader(io.StringIO(r.content.decode("utf8"))):
                    if x["exchange"] == "NSE" and x["segment"] == "CASH" and x["series"] == "EQ" and x["instrument_type"] == "EQ":
                        out[x["trading_symbol"]] = dict(symbol=x["trading_symbol"], name=x["name"], groww=x["groww_symbol"],
                            tick=float(x["tick_size"] or 0.05), buy=x["buy_allowed"] == "1", sell=x["sell_allowed"] == "1")
                if len(out) < 500:
                    raise ValueError("instrument file adhoori lagti hai")
                f.write_text(json.dumps(out), "utf8"); self.by_symbol, self.error = out, None
            except Exception as e:
                if f.exists():
                    self.by_symbol = json.loads(f.read_text("utf8"))
                self.error = f"Share list download nahi hui: {type(e).__name__}"

    def get(self, sym):
        self.load()
        s = self.by_symbol.get((sym or "").strip().upper())
        if not s:
            raise AppError(self.error or f"'{sym}' NSE EQ share list me nahi mila.")
        return s

    def search(self, q):
        self.load(); q = q.strip().upper()
        hits = [s for s in self.by_symbol.values() if q in s["symbol"] or q in s["name"].upper()]
        hits.sort(key=lambda s: (s["symbol"] != q, not s["symbol"].startswith(q), not s["name"].upper().startswith(q), len(s["symbol"])))
        return hits[:12]


INSTR = Instruments()


class DataBlocked(AppError):
    """Groww login works but this kind of data is not allowed for the account (usually no active data subscription)."""


def day_of(ts):
    """Groww candles carry 'yyyy-MM-dd HH:mm:ss' (or epoch seconds in the older shape)."""
    if isinstance(ts, (int, float)):
        return dt.datetime.fromtimestamp(ts, IST).strftime("%Y-%m-%d")
    return str(ts)[:10]


class Yahoo:
    name, label = "yahoo", "Yahoo Finance (delayed)"

    def quote(self, sym):
        import yfinance as yf
        try:
            t = yf.Ticker(sym + ".NS")
            m = t.history(period="1d", interval="1m", auto_adjust=False)
            d = t.history(period="5d", auto_adjust=False)
            if not len(d):
                raise ValueError("empty")
            src = m if len(m) else d
            ts = src.index[-1].to_pydatetime().astimezone(IST)
            ltp = float(src["Close"].iloc[-1]); last_day = d.index[-1].strftime("%Y-%m-%d")
            prev = float(d["Close"].iloc[-2 if last_day == ts.strftime("%Y-%m-%d") and len(d) > 1 else -1])
            r = d.iloc[-1]
            return dict(symbol=sym, ltp=round(ltp, 2), prev=round(prev, 2), open=float(r["Open"]), high=float(r["High"]), low=float(r["Low"]), ts=ts.isoformat())
        except Exception as e:
            raise AppError(f"{sym} ka price Yahoo se nahi mila ({type(e).__name__}).")

    def daily(self, sym, start, end):
        import yfinance as yf
        try:
            h = yf.Ticker(sym + ".NS").history(start=start, end=(dt.date.fromisoformat(end) + dt.timedelta(1)).isoformat(), auto_adjust=False)
        except Exception as e:
            raise AppError(f"{sym} ka history Yahoo se nahi mila ({type(e).__name__}).")
        h = h.dropna(subset=["Open", "High", "Low", "Close"])
        return [[i.strftime("%Y-%m-%d"), float(r.Open), float(r.High), float(r.Low), float(r.Close), int(r.Volume or 0)] for i, r in h.iterrows()]


class Groww:
    name, label = "groww", "Groww API"

    def __init__(self):
        self.api, self.lock, self.last_try, self.error = None, threading.Lock(), 0.0, None

    @staticmethod
    def configured():
        return bool(env("GROWW_API_KEY") and (env("GROWW_TOTP_SECRET") or env("GROWW_API_SECRET")))

    def connect(self, force=False):
        with self.lock:
            if self.api and not force:
                return self.api
            if not self.configured():
                raise AppError("Groww keys .env file me nahi hain. Settings page ke steps dekho.")
            if time.time() - self.last_try < 20:      # auth endpoint: 30/min and 150/day
                raise AppError(self.error or "Abhi-abhi connect kiya tha. 20 second baad dobara try karo.")
            self.last_try, self.api = time.time(), None
            try:
                from growwapi import GrowwAPI
                key = env("GROWW_API_KEY")
                if env("GROWW_TOTP_SECRET"):
                    import pyotp
                    tok = GrowwAPI.get_access_token(api_key=key, totp=pyotp.TOTP(env("GROWW_TOTP_SECRET").replace(" ", "")).now())
                else:
                    tok = GrowwAPI.get_access_token(api_key=key, secret=env("GROWW_API_SECRET"))
                self.api, self.error = GrowwAPI(tok), None
                return self.api
            except Exception as e:
                hint = "" if env("GROWW_TOTP_SECRET") else " API key + secret wale tareeke me key ko Groww website par aaj approve karna zaroori hai."
                self.error = f"Groww login nahi hua: {explain(e)}.{hint}"
                raise AppError(self.error)

    def read(self, fn, **kw):
        """Read-only calls: log in again once if the token has expired. Orders never go through here."""
        for attempt in (0, 1):
            api = self.connect(force=attempt == 1)
            try:
                return getattr(api, fn)(timeout=12, **kw)
            except Exception as e:
                if type(e).__name__ == "GrowwAPIAuthenticationException" and not attempt:
                    self.last_try = 0
                    continue
                if type(e).__name__ == "GrowwAPIAuthorisationException" or "forbidden" in str(getattr(e, "msg", "")).lower():
                    raise DataBlocked("Groww ne is data ki ijazat nahi di. Groww par Trading API subscription active hai ya nahi, check karo.")
                raise AppError(f"Groww: {explain(e)}")

    def quote(self, sym):
        q = self.read("get_quote", exchange="NSE", segment="CASH", trading_symbol=sym)
        o = q.get("ohlc") or {}
        if isinstance(o, str):
            o = {}
        ltp = q.get("last_price")
        if not ltp:
            raise AppError(f"Groww ne {sym} ka price nahi diya.")
        ts = q.get("last_trade_time")
        if ts:
            ts = float(ts); ts = dt.datetime.fromtimestamp(ts / 1000 if ts > 1e11 else ts, IST).isoformat()
        prev = ltp - q["day_change"] if q.get("day_change") is not None else o.get("close")
        return dict(symbol=sym, ltp=float(ltp), prev=round(prev, 2) if prev else None, open=o.get("open"), high=o.get("high"), low=o.get("low"),
                    ts=ts, upper=q.get("upper_circuit_limit"), lower=q.get("lower_circuit_limit"))

    def daily(self, sym, start, end):
        g, a, stop, out = INSTR.get(sym)["groww"], dt.date.fromisoformat(start), dt.date.fromisoformat(end), {}
        a = max(a, dt.date(2020, 1, 1))                # Groww history starts in 2020
        while a <= stop:
            b = min(a + dt.timedelta(days=175), stop)   # max 180 days per request for daily candles
            r = self.read("get_historical_candles", exchange="NSE", segment="CASH", groww_symbol=g,
                          start_time=f"{a} 09:15:00", end_time=f"{b} 15:30:00", candle_interval="1day")
            for c in r.get("candles") or []:
                if None not in c[1:5]:
                    out[day_of(c[0])] = [day_of(c[0]), *map(float, c[1:5]), int(c[5] or 0)]
            a = b + dt.timedelta(1); time.sleep(0.12)
        return [out[k] for k in sorted(out)]


def explain(e):
    n = type(e).__name__
    known = {"GrowwAPIAuthenticationException": "key/token galat hai ya expire ho gaya", "GrowwAPIAuthorisationException": "ijazat nahi mili (Trading API subscription, key approval ya static IP check karo)",
             "GrowwAPIRateLimitException": "bahut requests ho gayi, thodi der ruko", "GrowwAPITimeoutException": "jawab aane me der lagi (timeout)", "ConnectionError": "internet connection ki dikkat"}
    msg = str(getattr(e, "msg", "") or "")[:200]
    return known.get(n) or msg or n


GROWW, YAHOO = Groww(), Yahoo()
_quotes, _qlock = {}, threading.Lock()


_blocked = {}      # kind ("quote" / "daily") -> time Groww refused it; tried again after 15 minutes


def blocked(kind="quote"):
    return time.time() - _blocked.get(kind, -1e9) < 900


def source(kind="quote"):
    """Where backtest and paper data come from. Live order checks always ask Groww directly, never this."""
    return GROWW if GROWW.configured() and not blocked(kind) else YAHOO


def quote(sym, max_age=None):
    s = source(); max_age = max_age if max_age is not None else (2 if s.name == "groww" else 25)
    k = (s.name, sym)
    with _qlock:
        hit = _quotes.get(k)
    if hit and time.time() - hit[0] < max_age:
        return hit[1]
    try:
        q = s.quote(sym)
    except DataBlocked:
        _blocked["quote"] = time.time()
        return quote(sym, max_age)
    q["source"] = s.label
    with _qlock:
        _quotes[k] = (time.time(), q)
    return q


def traded_today(q):
    """False on holidays, before the first trade, or when the feed gives no trade time."""
    return bool(q.get("ts")) and q["ts"][:10] == now().strftime("%Y-%m-%d")


def daily(sym, start, end):
    """Completed daily candles [date,o,h,l,c,v]; today's unfinished candle is dropped."""
    INSTR.get(sym); s, today = source("daily"), now().strftime("%Y-%m-%d")
    done = now().time() >= dt.time(16, 0)
    k = f"{s.name}|{sym}|{start}|{end}|{done}"
    r = core.rows("SELECT v FROM candles WHERE k=? AND day=?", k, today)
    if r:
        return json.loads(r[0]["v"]), s.label
    try:
        c = [x for x in s.daily(sym, start, end) if x[0] < today or done]
    except DataBlocked:
        _blocked["daily"] = time.time()
        return daily(sym, start, end)
    if c:
        core.run("DELETE FROM candles WHERE day<>?", today)
        core.run("INSERT OR REPLACE INTO candles VALUES(?,?,?)", k, today, json.dumps(c))
    return c, s.label
