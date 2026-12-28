"""Paper trading: virtual cash, live prices, delivery (CNC) only. Never talks to an order endpoint."""
import datetime as dt, math, threading, time
import core, market
from core import AppError, charges, kv, kv_set, now, rows, run

START = 25000.0            # default virtual cash; the person can pick another amount when resetting
OLD_START = 1000000.0     # what accounts opened before the amount was adjustable began with
MIN_START, MAX_START = 1000, 1e8
MAX_PENDING = 10   # each one costs a price request every 5 seconds
SLIP = 0.0005      # market and stop orders fill slightly worse than the last price


def setup():
    """First run, or an account from before the start amount was stored. An unused old account moves to the new amount; a used one keeps its own."""
    with core.transaction():
        if kv("paper_start") is not None: return
        if kv("paper_cash") is not None and rows("SELECT COUNT(*) n FROM paper_orders")[0]["n"]: kv_set("paper_start", OLD_START); return
        run("DELETE FROM paper_equity"); kv_set("paper_start", START); kv_set("paper_cash", START)


setup()


def begin(): return kv("paper_start", START)
def cash(): return kv("paper_cash", begin())
def holding(sym): return next(iter(rows("SELECT * FROM paper_holdings WHERE symbol=?", sym)), None)


def whole(q):
    try:
        f = float(q)
    except (TypeError, ValueError): raise AppError("Quantity number honi chahiye.")
    if not math.isfinite(f) or f < 1 or f != int(f) or f > 1e7: raise AppError("Quantity 1 ya usse zyada poora number honi chahiye.")
    return int(f)


def price(x, label):
    try: f = float(x)
    except (TypeError, ValueError): raise AppError(f"{label} daalo.")
    if not math.isfinite(f) or f <= 0: raise AppError(f"{label} 0 se zyada hona chahiye.")
    return f


def place(d):
    s = market.INSTR.get(d.get("symbol")); sym, side, typ = s["symbol"], d.get("side"), d.get("type")
    if side not in ("BUY", "SELL") or typ not in ("MARKET", "LIMIT", "SL"): raise AppError("Order ka type galat hai.")
    qty = whole(d.get("qty")); lim = price(d.get("price"), "Limit price") if typ == "LIMIT" else None
    trg = price(d.get("trigger"), "Trigger price") if typ == "SL" else None
    q = market.quote(sym); ltp = q["ltp"]
    if typ == "SL" and side == "SELL" and trg >= ltp: raise AppError(f"Sell stop-loss ka trigger abhi ke price ({ltp}) se neeche hona chahiye.")
    if typ == "SL" and side == "BUY" and trg <= ltp: raise AppError(f"Buy stop ka trigger abhi ke price ({ltp}) se upar hona chahiye.")
    with core.transaction():
        if side == "SELL":
            h = holding(sym); have = h["qty"] if h else 0
            busy = rows("SELECT COALESCE(SUM(qty),0) n FROM paper_orders WHERE symbol=? AND side='SELL' AND status='PENDING'", sym)[0]["n"]
            if qty > have - busy: raise AppError(f"Sirf {max(0, have - busy)} shares bech sakte ho ({busy} pehle se pending sell me hain).")
        else:
            v = qty * (lim or trg or ltp); need = v + charges("BUY", v)["total"]
            busy = sum(o["qty"] * (o["price"] or o["trigger"] or ltp) for o in rows("SELECT * FROM paper_orders WHERE side='BUY' AND status='PENDING'"))
            if need > cash() - busy: raise AppError(f"Cash kam hai: chahiye ₹{need:,.0f}, available ₹{max(0, cash() - busy):,.0f}.")
        if rows("SELECT COUNT(*) n FROM paper_orders WHERE status='PENDING'")[0]["n"] >= MAX_PENDING: raise AppError(f"Ek saath {MAX_PENDING} se zyada pending orders nahi. Pehle koi cancel karo.")
        oid = max(kv("paper_seq", 0), rows("SELECT COALESCE(MAX(id),0) n FROM paper_orders")[0]["n"]) + 1; kv_set("paper_seq", oid)      # ids are never reused, even after a reset
        run("INSERT INTO paper_orders(id,created,symbol,side,qty,type,price,trigger,why,status) VALUES(?,?,?,?,?,?,?,?,?,'PENDING')", oid,
                  now().isoformat(timespec="seconds"), sym, side, qty, typ, lim, trg, str(d.get("why") or "")[:400])
    match()
    return rows("SELECT * FROM paper_orders WHERE id=?", oid)[0]


def cancel(oid):
    if not run("UPDATE paper_orders SET status='CANCELLED' WHERE id=? AND status='PENDING'", oid).rowcount:
        raise AppError("Yeh order ab pending nahi hai.")


def fill_price(o, ltp):
    buy = o["side"] == "BUY"
    if o["type"] == "LIMIT":
        return ltp if (ltp <= o["price"] if buy else ltp >= o["price"]) else None
    if o["type"] == "SL" and not (ltp >= o["trigger"] if buy else ltp <= o["trigger"]):
        return None
    return round(ltp * (1 + SLIP if buy else 1 - SLIP), 2)


def fill(o, px):
    with core.transaction():
        o = next(iter(rows("SELECT * FROM paper_orders WHERE id=? AND status='PENDING'", o["id"])), None)
        if not o: return
        val = px * o["qty"]; ch = charges(o["side"], val)["total"]; h = holding(o["symbol"]); pnl = None
        if o["side"] == "BUY":
            if val + ch > cash():
                run("UPDATE paper_orders SET status='REJECTED', note='Fill ke waqt cash kam tha' WHERE id=?", o["id"]); return
            q = o["qty"] + (h["qty"] if h else 0); avg = (val + ch + (h["qty"] * h["avg"] if h else 0)) / q   # avg includes buy charges
            run("INSERT OR REPLACE INTO paper_holdings VALUES(?,?,?)", o["symbol"], q, avg); kv_set("paper_cash", cash() - val - ch)
        else:
            if not h or h["qty"] < o["qty"]:
                run("UPDATE paper_orders SET status='REJECTED', note='Itne shares nahi the' WHERE id=?", o["id"]); return
            pnl = round(val - ch - h["avg"] * o["qty"], 2); kv_set("paper_cash", cash() + val - ch)
            if h["qty"] == o["qty"]: run("DELETE FROM paper_holdings WHERE symbol=?", o["symbol"])
            else: run("UPDATE paper_holdings SET qty=qty-? WHERE symbol=?", o["qty"], o["symbol"])
        run("UPDATE paper_orders SET status='FILLED', filled=?, fill_price=?, charges=?, pnl=? WHERE id=?", now().isoformat(timespec="microseconds"), px, ch, pnl, o["id"])


def match():
    """Fill or expire pending orders. Orders are DAY orders, valid for the first session they see."""
    t = now(); today = t.strftime("%Y-%m-%d")
    for o in rows("SELECT * FROM paper_orders WHERE status='PENDING' ORDER BY id"):
        if o["active_day"] and (o["active_day"] < today or (o["active_day"] == today and t.time() >= dt.time(15, 30))):
            run("UPDATE paper_orders SET status='EXPIRED', note='Din khatam, order poora nahi hua' WHERE id=? AND status='PENDING'", o["id"]); continue
        if not core.market_hours(t): continue
        try: q = market.quote(o["symbol"])
        except Exception as e:                         # one bad price must not hold up the other orders
            if not isinstance(e, AppError): print("paper match:", o["symbol"], type(e).__name__, e)
            continue
        if not market.traded_today(q): continue        # holiday or stale feed: never fill on an old price
        if not o["active_day"]: run("UPDATE paper_orders SET active_day=? WHERE id=?", today, o["id"])
        px = fill_price(o, q["ltp"])
        if px: fill(o, px)


def snapshot():
    H, val, bad, day = [], 0.0, [], 0.0
    with core.LOCK:      # cash, holdings and orders from the same moment; prices are fetched after, without the lock
        held, c, s0, orders = rows("SELECT * FROM paper_holdings ORDER BY symbol"), cash(), begin(), rows("SELECT * FROM paper_orders ORDER BY id DESC LIMIT 200")
        closed = rows("SELECT pnl FROM paper_orders WHERE status='FILLED' AND side='SELL'")
    for h in held:
        try: q = market.quote(h["symbol"], max_age=15); ltp, prev = q["ltp"], q.get("prev")
        except AppError: ltp, prev = h["avg"], None; bad.append(h["symbol"])
        v = ltp * h["qty"]; val += v
        if prev: day += (ltp - prev) * h["qty"]
        H.append(dict(**h, ltp=ltp, value=round(v, 2), pnl=round(v - h["avg"] * h["qty"], 2), pct=round((ltp / h["avg"] - 1) * 100, 2)))
    total = c + val
    if not bad: run("INSERT OR REPLACE INTO paper_equity VALUES(?,?)", now().strftime("%Y-%m-%d"), round(total, 2))
    w = [x["pnl"] for x in closed if x["pnl"] > 0]; l = [x["pnl"] for x in closed if x["pnl"] <= 0]
    return dict(cash=round(c, 2), value=round(val, 2), total=round(total, 2), start=s0, pnl=round(total - s0, 2), pct=round((total / s0 - 1) * 100, 2), day=round(day, 2), holdings=H, no_price=bad,
                orders=orders, equity=rows("SELECT * FROM paper_equity ORDER BY day"),
                stats=dict(closed=len(closed), win_rate=round(len(w) / len(closed) * 100) if closed else None, avg_win=round(sum(w) / len(w), 2) if w else None,
                           avg_loss=round(-sum(l) / len(l), 2) if l else None, realised=round(sum(w) + sum(l), 2),
                           charges=round(rows("SELECT COALESCE(SUM(charges),0) n FROM paper_orders WHERE status='FILLED'")[0]["n"], 2)))


def reset(start=None):
    """Clear all paper trades. start: new virtual cash; left out, the account keeps its present start amount."""
    if start is not None:
        start = price(start, "Shuruaati balance")
        if not MIN_START <= start <= MAX_START: raise AppError("Shuruaati balance ₹1,000 se ₹10 crore ke beech rakho.")
        start = round(start, 2)
    with core.transaction():
        for t in ("paper_orders", "paper_holdings", "paper_equity"): run(f"DELETE FROM {t}")
        start = start or begin(); kv_set("paper_start", start); kv_set("paper_cash", start)
        run("DELETE FROM journal_notes WHERE k LIKE 'paper|%'")


def loop():
    while True:
        try: match()
        except Exception as e: print("paper loop:", type(e).__name__, e)
        time.sleep(5)


def start(): threading.Thread(target=loop, daemon=True).start()
