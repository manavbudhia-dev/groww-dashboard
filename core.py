"""Settings, database, market clock and charges shared by every part of the app."""
import datetime as dt, json, os, sqlite3, threading
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DASH_DATA_DIR", ROOT / "data"))
DATA.mkdir(parents=True, exist_ok=True)
load_dotenv(ROOT / ".env")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


class AppError(Exception):
    """An error whose text is safe and useful to show to the person."""


def env(k, d=""):
    return (os.environ.get(k) or d).strip()


def env_num(k, d):
    try:
        return max(0.0, float(env(k, str(d))))
    except ValueError:
        raise AppError(f".env me {k} ek number hona chahiye.")


def now():
    return dt.datetime.now(IST)


def market_hours(t=None):
    """Weekday 9:15-15:30 IST. Holidays are caught by the 'price must be from today' check, not here."""
    t = t or now()
    return t.weekday() < 5 and dt.time(9, 15) <= t.time() < dt.time(15, 30)


# ---- charges: equity delivery (CNC) on NSE, from groww.in/pricing (read Dec 2026) ----
def charges(side, value):
    if value <= 0:
        return dict(brokerage=0, stt=0, exchange=0, stamp=0, dp=0, gst=0, total=0)
    brokerage = min(20.0, max(5.0, value * 0.001))
    stt = value * 0.001
    exch = value * (0.0000307 + 0.000001 + 0.000001)  # NSE transaction + SEBI + IPFT
    stamp = value * 0.00015 if side == "BUY" else 0.0
    dp = (3.5 + (16.5 if value >= 100 else 0)) if side == "SELL" else 0.0
    gst = 0.18 * (brokerage + exch + dp)
    c = dict(brokerage=brokerage, stt=stt, exchange=exch, stamp=stamp, dp=dp, gst=gst)
    c["total"] = sum(c.values())
    return {k: round(v, 2) for k, v in c.items()}


# ---- sqlite ----
LOCK = threading.RLock()
DB = sqlite3.connect(DATA / "dashboard.db", check_same_thread=False, isolation_level=None)
DB.row_factory = sqlite3.Row
DB.executescript("""
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS candles(k TEXT PRIMARY KEY, day TEXT, v TEXT);
CREATE TABLE IF NOT EXISTS paper_orders(id INTEGER PRIMARY KEY, created TEXT, symbol TEXT, side TEXT, qty INTEGER, type TEXT,
  price REAL, trigger REAL, why TEXT, status TEXT, active_day TEXT, note TEXT, filled TEXT, fill_price REAL, charges REAL, pnl REAL, learn TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS paper_holdings(symbol TEXT PRIMARY KEY, qty INTEGER, avg REAL);
CREATE TABLE IF NOT EXISTS paper_equity(day TEXT PRIMARY KEY, value REAL);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, created TEXT, symbol TEXT, strategy TEXT, config TEXT, summary TEXT);
CREATE TABLE IF NOT EXISTS live_log(id INTEGER PRIMARY KEY, created TEXT, day TEXT, action TEXT, symbol TEXT, side TEXT, qty INTEGER,
  value REAL, ref TEXT, groww_id TEXT, status TEXT, detail TEXT);
""")


def rows(sql, *a):
    with LOCK:
        return [dict(r) for r in DB.execute(sql, a).fetchall()]


def run(sql, *a):
    with LOCK:
        return DB.execute(sql, a)


def kv(k, default=None):
    r = rows("SELECT v FROM kv WHERE k=?", k)
    return json.loads(r[0]["v"]) if r else default


def kv_set(k, v):
    run("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, json.dumps(v))


class transaction:
    """All-or-nothing write; holds the lock so the fill loop and web requests never interleave."""
    def __enter__(self):
        LOCK.acquire()
        try:
            DB.execute("BEGIN IMMEDIATE")
        except BaseException:
            LOCK.release()
            raise

    def __exit__(self, et, ev, tb):
        try:
            DB.execute("ROLLBACK" if et else "COMMIT")
        finally:
            LOCK.release()
