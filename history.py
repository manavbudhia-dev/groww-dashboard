"""Daily candle history: fetch in chunks, keep raw rows, check them, then back-adjust. Charts and backtests read only from here.

Groww has two daily-candle endpoints and neither is enough alone (measured Dec 2026, six large shares, 2020 to 2026):
  candles : current one, raw prices. `open` is null on 286 days (mostly since 30 Oct 2025), on many 2025 days `open` is just the previous
            close, and 12 May 2025 has a high 100 times too big. Close is good.
  range   : deprecated one. Complete and sane, but its prices are already back-adjusted by Groww while its volume is not always.
So: open/high/low/close come from `range`, put back on the raw price scale with the ratio of the two closes, and then OUR table
(corporate_actions.py) does the adjusting. If `range` stops working, `candles` rows are used only where they are complete.
Rows of both endpoints are stored exactly as received in raw_candles; the adjusted series is computed on every read and never stored.
"""
import datetime as dt, statistics, threading, time
import core, market, nse_calendar as cal
import corporate_actions as corp
from core import AppError

FIRST = dt.date(2020, 1, 1)                    # Groww history starts here
CHUNK = {"candles": 175, "range": 1000}        # days per request; Groww's limits are 180 and 1080
AGAIN, AGAIN_OLD, TRIES = 600, 6 * 3600, 3     # seconds before asking again for a short recent / older range; attempts per chunk
D1 = dt.timedelta(1)

core.DB.executescript("""
CREATE TABLE IF NOT EXISTS raw_candles(symbol TEXT, src TEXT, day TEXT, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY(symbol,src,day));
CREATE TABLE IF NOT EXISTS candle_chunks(symbol TEXT, src TEXT, start TEXT, through TEXT, asked REAL, PRIMARY KEY(symbol,src,start));
CREATE TABLE IF NOT EXISTS candle_retries(symbol TEXT, day TEXT, asked REAL, PRIMARY KEY(symbol,day));
""")
_locks, _guard = {}, threading.Lock()


def _lock(sym):
    with _guard: return _locks.setdefault(sym, threading.Lock())


def last_done():
    """Latest date whose session is over. Today's unfinished candle is never stored."""
    t = core.now(); return t.date() if t.time() >= dt.time(16, 0) else t.date() - D1


# ---- fetch ----
def fetch(sym, src, a, b):
    """One request, retried. Raises AppError when it fails, so a failure can never look like an empty range."""
    err = None
    for i in range(TRIES):
        if i: time.sleep(2 * i)
        try: out = market.GROWW.candles(sym, src, a, b)
        except market.DataBlocked: raise
        except AppError as e: err = e; continue
        time.sleep(0.12); return [r for r in out if a.isoformat() <= r[0] <= b.isoformat()]
    raise err


def store(sym, src, got):
    with core.transaction():
        for r in got:
            if None in r[1:5] and core.rows("SELECT 1 x FROM raw_candles WHERE symbol=? AND src=? AND day=? AND o+h+l+c IS NOT NULL", sym, src, r[0]): continue      # keep the fuller row
            core.run("INSERT OR REPLACE INTO raw_candles VALUES(?,?,?,?,?,?,?,?)", sym, src, *r)


def sync(sym, start, end):
    """Download what is not stored yet. Returns [(src, a, b, error)] for the ranges that failed."""
    failed, done, t = [], last_done(), time.time()
    for src, n in CHUNK.items():
        have = {r["start"]: r for r in core.rows("SELECT * FROM candle_chunks WHERE symbol=? AND src=?", sym, src)}
        a = FIRST + dt.timedelta(days=(max(start, FIRST) - FIRST).days // n * n)
        while a <= min(end, done):
            b = min(a + dt.timedelta(days=n - 1), done); days = cal.trading_days(a, b); need = days[-1] if days else b.isoformat(); h = have.get(a.isoformat())
            wait = AGAIN if (done - b).days < 10 else AGAIN_OLD
            if days and not (h and ((h["through"] or "") >= need or t - h["asked"] < wait)):
                try:
                    got = market.guarded("daily", fetch, sym, src, a, b) if src == "candles" else fetch(sym, src, a, b)
                    store(sym, src, got)
                    # "through" is the last day really received, so a cut-off answer is asked for again
                    core.run("INSERT OR REPLACE INTO candle_chunks VALUES(?,?,?,?,?)", sym, src, a.isoformat(), max((r[0] for r in got), default=None), t)
                except AppError as e:
                    if src == "candles" and isinstance(e, market.DataBlocked): raise
                    failed.append((src, max(a, start), min(b, end), str(e)))
            a += dt.timedelta(days=n)
    return failed


def refetch(sym, days):
    """Ask once more, for just these days. The same day is not asked again for a few hours. True if anything was asked."""
    t = time.time(); seen = {r["day"]: r["asked"] for r in core.rows("SELECT day,asked FROM candle_retries WHERE symbol=?", sym)}
    todo = spans([d for d in sorted(days) if t - seen.get(d, 0) > AGAIN_OLD])[-12:]
    for a, b, inside in todo:
        for src in CHUNK:
            x = dt.date.fromisoformat(a)
            while x <= dt.date.fromisoformat(b):
                y = min(x + dt.timedelta(days=CHUNK[src] - 1), dt.date.fromisoformat(b))
                try: store(sym, src, fetch(sym, src, x, y))
                except AppError: pass                    # stays missing, and is reported as missing
                x = y + D1
        for d in inside: core.run("INSERT OR REPLACE INTO candle_retries VALUES(?,?,?)", sym, d, t)
    return bool(todo)


# ---- check and merge ----
def impossible(r, prev=None, nxt=None):
    """Why a candle [o,h,l,c] cannot be real, or None. prev/nxt are the neighbouring closes.

    A big move alone is never a reason: a real move shows in the close or in the next days. A price is impossible only when it is far
    (2x for high/low, 3x for close) from every one of the day's close and both neighbours, or when high/low contradict open/close."""
    o, h, l, c = r[:4]; near = [x for x in (prev, nxt) if x]; ref = [c, *near]
    if min(o, h, l, c) <= 0: return "price 0 ya usse kam"
    if len(near) == 2 and (c > 3 * max(near) or c < min(near) / 3): return f"Close {c:.2f}"
    if h > 2 * max(ref): return f"High {h:.2f}"
    if l < min(ref) / 2: return f"Low {l:.2f}"
    if h < max(o, c) - 0.051 or l > min(o, c) + 0.051: return "High/Low, Open/Close se mel nahi khate"
    return None


def scales(new, old):
    """raw price / `range` price for each day both have. Steps in it are the splits and bonuses Groww has already adjusted for."""
    days = sorted(d for d in new if d in old and new[d][3] and old[d][3]); own = [new[d][3] / old[d][3] for d in days]; out = {}
    for i, d in enumerate(days):
        m = statistics.median(own[max(0, i - 5):i + 6]); k = m if abs(own[i] / m - 1) <= 0.02 else own[i]      # small close differences are noise, not a new scale
        out[d] = 1.0 if abs(k - 1) < 0.004 else k
    return out


def merge(new, old):
    """Both endpoints -> one raw candle per day. Returns (candles by day, flags, scale by day, days taken from `candles` alone)."""
    K = scales(new, old); kd = sorted(K); every = sorted(set(new) | set(old)); out, flags, alone, scaled = {}, [], [], {}
    def near(d): return next((x for x in kd if x >= d), kd[-1] if kd else None)
    for d in old:
        if None in old[d][:4]: continue
        n = K.get(d); at = d if n else near(d); k = K.get(at, 1.0); v = new[d][4] if d in new else None
        if v is None:
            v = old[d][4] or 0; ov, nv = (old[at][4], new[at][4]) if at else (0, 0)
            if ov and nv and abs(ov / nv - k) < abs(ov / nv - 1): v /= k          # Groww had adjusted this volume too
        scaled[d] = [*(round(x * k, 2) for x in old[d][:4]), int(v)]
    close = {d: (scaled[d][3] if d in scaled else new[d][3]) for d in every if d in scaled or new[d][3]}; cd = sorted(close); at = {d: i for i, d in enumerate(cd)}
    for d in every:
        i = at.get(d); p, q = (close[cd[i - 1]] if i else None, close[cd[i + 1]] if i + 1 < len(cd) else None) if i is not None else (None, None)
        n, o = new.get(d), scaled.get(d); full = n is not None and None not in n[:4]
        why_n = impossible(n, p, q) if full else None; why_o = impossible(o, p, q) if o else None
        if o and not why_o:
            out[d] = [d, *o]
            if why_n and not why_n.startswith("High/Low"): flags.append(dict(day=d, kind="repaired", detail=why_n))
        elif full and not why_n:
            out[d] = [d, *map(float, n[:4]), int(n[4] or 0)]; alone.append(d)
            if why_o: flags.append(dict(day=d, kind="repaired", detail=why_o))
        else: flags.append(dict(day=d, kind="bad" if why_n or why_o else "incomplete", detail=why_n or why_o or "Open/High/Low/Close me se kuch khaali"))
    return out, flags, K, alone


# ---- adjust ----
def adjust(raw, actions):
    """Back-adjust days before each ex-date: price / factor, volume x factor. raw is left untouched. Returns (candles, applied, warnings)."""
    out, applied, warn = [list(x) for x in raw], [], []
    for a in actions:
        i = next((i for i, x in enumerate(raw) if x[0] >= a["ex"]), None)
        if not i: continue                               # ex-date outside this range
        if not a["factor"]:
            warn.append(f"{nice(a['ex'])} ko {a['symbol']} ka demerger hua ({a['ratio']}). Us din ki girawat asli nuksan nahi hai; mile hue shares ki value backtest me nahi judti."); continue
        gap = raw[i - 1][4] / raw[i][1]
        if abs(gap / a["factor"] - 1) > abs(gap - 1):    # Groww already sent adjusted prices: dividing again would be wrong
            warn.append(f"{nice(a['ex'])} ka {a['kind']} ({a['ratio']}) adjust nahi kiya, kyunki price me utna farak dikha hi nahi. Is data ko jaancho."); continue
        for x in out[:i]:
            for j in range(1, 5): x[j] = round(x[j] / a["factor"], 4)
            x[5] = int(round(x[5] * a["factor"]))
        applied.append(a)
    return out, applied, warn


# ---- words ----
def nice(d): x = dt.date.fromisoformat(d); return f"{x.day} {x:%b %Y}"


def spans(days):
    """[(first, last, days)] of runs with no trading day in between."""
    out = []
    for d in days:
        if out and not cal.trading_days(dt.date.fromisoformat(out[-1][1]) + D1, dt.date.fromisoformat(d) - D1): out[-1] = (out[-1][0], d, out[-1][2] + [d])
        else: out.append((d, d, [d]))
    return out


def say(days, most=8):
    s = spans(sorted(days)); t = [nice(a) if a == b else f"{nice(a)} se {nice(b)}" for a, b, _ in s[:most]]
    return ", ".join(t) + (f" aur {len(s) - most} jagah" if len(s) > most else "")


def load(sym, src, a, b):
    return {r["day"]: [r["o"], r["h"], r["l"], r["c"], r["v"]] for r in core.rows("SELECT * FROM raw_candles WHERE symbol=? AND src=? AND day BETWEEN ? AND ?", sym, src, a.isoformat(), b.isoformat())}


def get(sym, start, end, test_from=None):
    """Checked daily candles [date,o,h,l,c,v] for completed days, oldest first.

    candles: split/bonus adjusted, for charts, indicators and backtests. raw: same days as traded. warnings: Hinglish, safe to show.
    test_from: first day of a backtest; a demerger before it only touched the warm-up, so it is not mentioned."""
    market.INSTR.get(sym); a, b = max(dt.date.fromisoformat(start), FIRST), min(dt.date.fromisoformat(end), last_done()); pad = dt.timedelta(days=15)
    def build():
        m, flags, K, alone = merge(load(sym, "candles", a - pad, b + pad), load(sym, "range", a - pad, b + pad)); A, B = a.isoformat(), b.isoformat()
        flags = [f for f in flags if A <= f["day"] <= B]; raw = [m[d] for d in sorted(m) if A <= d <= B]; seen = {f["day"] for f in flags}
        # nothing is "missing" before the first candle: the share may not have been listed yet
        gone = [d for d in cal.trading_days(dt.date.fromisoformat(raw[0][0]), b) if d not in m and d not in seen] if raw else []
        return raw, flags, K, alone, gone
    with _lock(sym):
        failed = sync(sym, a, b); raw, flags, K, alone, gone = build()
        if refetch(sym, {*gone, *(f["day"] for f in flags)}): raw, flags, K, alone, gone = build()
    if not raw:
        if failed: raise AppError(failed[0][3])
        return dict(candles=[], raw=[], warnings=[], source=market.GROWW.label, report=dict(candles=0, first=None, last=None, missing=[], flagged=flags, adjusted=[]))
    out, applied, notes = adjust(raw, [x for x in corp.of(sym) if x["factor"] or x["ex"] >= (test_from or "")]); w = []
    lost = [f["day"] for f in flags if f["kind"] != "repaired"]; hurt = sorted(gone + lost)
    if hurt: w.append(f"Data adhoora hai: {len(hurt)} trading din ki poori candle nahi mili ({say(hurt)}). Khaali jagah andaze se nahi bhari, isliye result thoda alag ho sakta hai.")
    for f in [f for f in flags if f["kind"] == "bad"][:5]: w.append(f"{nice(f['day'])} ki candle galat thi ({f['detail']}). Dobara maangne par bhi theek nahi mili, isliye hata di.")
    for f in [f for f in flags if f["kind"] == "repaired"][:5]: w.append(f"{nice(f['day'])} ki candle me galat data tha ({f['detail']}). Groww ke doosre record se us din ka sahi price liya.")
    bad = [x for x in failed if x[0] == "candles"]; old = [x for x in failed if x[0] == "range"]
    if bad: w.append(f"Groww se {', '.join(f'{nice(x[1].isoformat())} se {nice(x[2].isoformat())}' for x in bad[:4])} ka data abhi nahi aaya ({bad[0][3]}). Thodi der baad dobara chalao.")
    alone = [d for d in alone if a.isoformat() <= d <= b.isoformat()]
    if old or len(alone) > 5: w.append(f"{len(alone)} din ke price ki doosri jaanch nahi ho payi. Un dino ka Open galat ho sakta hai.")
    w += notes; listed = {x["ex"] for x in corp.of(sym)}; kd = sorted(K); step = {y: K[x] / K[y] for x, y in zip(kd, kd[1:]) if abs(K[x] / K[y] - 1) > 0.09}
    jumps = {y[0]: y[1] / x[4] - 1 for x, y in zip(out, out[1:]) if abs(y[1] / x[4] - 1) > 0.25}
    for d in sorted({*jumps, *(s for s in step if a.isoformat() < s <= b.isoformat())} - listed)[:4]:
        move = f"price raaton-raat {jumps[d] * 100:+.0f}% badla" if d in jumps else "split/bonus jaisa badlav dikha"
        hint = f" Groww ka apna adjusted data bhi 1 share ke {step[d]:.2f} share batata hai." if d in step else ""
        w.append(f"{nice(d)} ko {move}.{hint} Yeh split/bonus ho sakta hai jo hamari list me nahi hai, isliye adjust nahi kiya. Result galat ho sakta hai.")
    if not cal.known(b): w.append(f"{b.year} ki NSE holiday list app me nahi hai, isliye us saal ke gayab din check nahi hue.")
    return dict(candles=out, raw=raw, warnings=w, source=market.GROWW.label,
                report=dict(candles=len(out), first=out[0][0], last=out[-1][0], missing=gone, flagged=flags, adjusted=[dict(ex=x["ex"], ratio=x["ratio"], kind=x["kind"]) for x in applied]))


if __name__ == "__main__":      # python history.py RELIANCE TCS ... : refresh these shares and print a report
    import sys
    for s in sys.argv[1:]:
        try: h = get(s.upper(), "2020-01-01", core.now().date().isoformat())
        except AppError as e: print(s, "FAIL:", e); continue
        r = h["report"]; print(f"{s}: {r['candles']} candles, {r['first']} to {r['last']}, missing {len(r['missing'])} {r['missing'][:10]}, flagged {[(f['day'], f['kind'], f['detail']) for f in r['flagged']]}, adjusted {[(x['ex'], x['ratio']) for x in r['adjusted']]}")
        for x in h["warnings"]: print("   !", x)
