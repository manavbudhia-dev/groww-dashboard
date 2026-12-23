"""Prices and account access, all from the Groww API."""
import csv, datetime as dt, io, json, threading, time
import requests
import core
from core import AppError, DATA, IST, env, now

BLOCKED = "Groww ne is data ki ijazat nahi di. Groww par Trading API subscription active hai ya nahi, check karo."
INSTR_URL = "https://growwapi-assets.groww.in/instruments/instrument.csv"


class Instruments:
    """NSE cash 'EQ' series shares only, from Groww's public instrument file, refreshed daily in the background."""
    def __init__(self):
        self.by_symbol, self.lock, self.error, self.loaded, self.tried = {}, threading.Lock(), None, 0.0, -1e9

    def load(self):
        if self.by_symbol:
            if time.time() - self.loaded > 20 * 3600 and time.time() - self.tried > 600 and self.lock.acquire(blocking=False):
                self.tried = time.time()
                threading.Thread(target=self._refresh, daemon=True).start()      # keep serving the old list meanwhile
            return
        with self.lock:
            if self.by_symbol: return
            f = DATA / "instruments.json"
            if f.exists():
                try: self.by_symbol, self.loaded = json.loads(f.read_text("utf8")), f.stat().st_mtime; return
                except ValueError: pass
            if time.time() - self.tried < 60: return       # a failing download must not hold up every request
            self.tried = time.time(); self._download()

    def _refresh(self):
        try: self._download()
        finally: self.lock.release()

    def _download(self):
        try:
            r = requests.get(INSTR_URL, timeout=60); r.raise_for_status()
            out = {}
            for x in csv.DictReader(io.StringIO(r.content.decode("utf8"))):
                if x["exchange"] == "NSE" and x["segment"] == "CASH" and x["series"] == "EQ" and x["instrument_type"] == "EQ":
                    out[x["trading_symbol"]] = dict(symbol=x["trading_symbol"], name=x["name"], groww=x["groww_symbol"],
                        tick=float(x["tick_size"] or 0.05), buy=x["buy_allowed"] == "1", sell=x["sell_allowed"] == "1")
            if len(out) < 500:
                raise ValueError("instrument file adhoori lagti hai")
            t = DATA / "instruments.json.new"; t.write_text(json.dumps(out), "utf8"); t.replace(DATA / "instruments.json")
            self.by_symbol, self.error, self.loaded = out, None, time.time()
        except Exception as e:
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


class Groww:
    name, label = "groww", "Groww API"

    def __init__(self):
        self.api, self.lock, self.last_try, self.error = None, threading.Lock(), -1e9, None
        self.fails = 0

    @staticmethod
    def configured():
        return bool(env("GROWW_API_KEY") and (env("GROWW_TOTP_SECRET") or env("GROWW_API_SECRET")))

    def connect(self, force=False, stale=None):
        """force: the person pressed the button. stale: the token object that was just refused, so that many
        threads hitting an expired token log in once. Groww allows 150 logins a day; automatic ones stay under ~100."""
        with self.lock:
            if self.api and not force and self.api is not stale:
                return self.api
            if not self.configured():
                raise AppError("Groww keys .env file me nahi hain. Settings page ke steps dekho.")
            wait = 20 if force else min(1800, 30 * 2 ** (self.fails - 1)) if self.fails else 900 if stale else 0
            left = wait - (time.time() - self.last_try)
            if left > 0:
                raise AppError(self.error or f"Groww login abhi-abhi hua tha. {int(left) + 1} second baad dobara try karo.")
            self.last_try, self.api = time.time(), None
            try:
                from growwapi import GrowwAPI
                key = env("GROWW_API_KEY")
                if env("GROWW_TOTP_SECRET"):
                    import pyotp
                    tok = GrowwAPI.get_access_token(api_key=key, totp=pyotp.TOTP(env("GROWW_TOTP_SECRET").replace(" ", "")).now())
                else:
                    tok = GrowwAPI.get_access_token(api_key=key, secret=env("GROWW_API_SECRET"))
                self.api, self.error, self.fails = GrowwAPI(tok), None, 0
                return self.api
            except Exception as e:
                self.fails = min(self.fails + 1, 12)
                hint = "" if env("GROWW_TOTP_SECRET") else " API key + secret wale tareeke me key ko Groww website par aaj approve karna zaroori hai."
                self.error = f"Groww login nahi hua: {explain(e)}.{hint}"
                raise AppError(self.error)

    def read(self, fn, **kw):
        """Read-only calls: log in again once if the token has expired. Orders never go through here."""
        api = None
        for attempt in (0, 1):
            api = self.connect(stale=api)
            try:
                return getattr(api, fn)(timeout=12, **kw)
            except Exception as e:
                if type(e).__name__ == "GrowwAPIAuthenticationException" and not attempt:
                    continue
                if type(e).__name__ == "GrowwAPIAuthorisationException" or "forbidden" in str(getattr(e, "msg", "")).lower():
                    raise DataBlocked(BLOCKED)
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


GROWW = Groww()
_quotes, _qlock = {}, threading.Lock()
_blocked = {}      # kind ("quote" / "daily") -> time Groww refused it; asked again after a minute


def blocked(kind="quote"):
    return time.time() - _blocked.get(kind, -1e9) < 60


def guarded(kind, fn, *a):
    if blocked(kind): raise DataBlocked(BLOCKED)
    try: r = fn(*a)
    except DataBlocked:
        _blocked[kind] = time.time(); raise
    _blocked.pop(kind, None); return r


def quote(sym, max_age=2):
    with _qlock:
        hit = _quotes.get(sym)
    if hit and time.time() - hit[0] < max_age:
        return hit[1]
    q = guarded("quote", GROWW.quote, sym); q["source"] = GROWW.label
    with _qlock:
        _quotes[sym] = (time.time(), q)
    return q


def traded_today(q):
    """False on holidays, before the first trade, or when the feed gives no trade time."""
    return bool(q.get("ts")) and q["ts"][:10] == now().strftime("%Y-%m-%d")


def daily(sym, start, end):
    """Completed daily candles [date,o,h,l,c,v]; today's unfinished candle is dropped."""
    INSTR.get(sym); today, done = now().strftime("%Y-%m-%d"), now().time() >= dt.time(16, 0)
    k = f"groww|{sym}|{start}|{end}|{done}"
    r = core.rows("SELECT v FROM candles WHERE k=? AND day=?", k, today)
    if r:
        return json.loads(r[0]["v"]), GROWW.label
    c = [x for x in guarded("daily", GROWW.daily, sym, start, end) if x[0] < today or done]
    if c:
        core.run("DELETE FROM candles WHERE day<>?", today)
        core.run("INSERT OR REPLACE INTO candles VALUES(?,?,?)", k, today, json.dumps(c))
    return c, GROWW.label
