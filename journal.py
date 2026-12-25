"""Trade journal. Fills (paper, live from Groww, typed by hand) are grouped into round trips; the person's notes hang on each trip."""
import datetime as dt, json, threading, time, uuid
import core, market
from core import AppError, charges, now, rows, run

core.DB.executescript("""
CREATE TABLE IF NOT EXISTS journal_fills(id TEXT PRIMARY KEY, source TEXT, grp TEXT, symbol TEXT, side TEXT, qty INTEGER, price REAL, at TEXT);
CREATE TABLE IF NOT EXISTS journal_notes(k TEXT PRIMARY KEY, v TEXT, updated TEXT);
""")
SETUPS = ["Breakout", "Pullback", "Trend follow", "Support se uchhal", "Reversal", "News / results", "Fundamental", "Doosra"]
EMOTIONS = ["Shaant", "Confident", "Dar", "Laalach / FOMO", "Badla lena", "Bore ho raha tha"]
MISTAKES = ["Plan nahi tha", "Stop-loss nahi lagaya", "Stop-loss hataya", "Bahut bada size", "Jaldi becha", "Der se becha", "Tezi ke peeche bhaaga", "Tip par kharida"]


def fills():
    out = [dict(id=f"{o['id']:09d}", source="paper", grp=o["symbol"], symbol=o["symbol"], side=o["side"], qty=o["qty"], price=o["fill_price"], at=o["filled"], ch=o["charges"], why=o["why"], learn=o["learn"])
           for o in rows("SELECT * FROM paper_orders WHERE status='FILLED'")]
    for f in rows("SELECT * FROM journal_fills"): out.append(dict(**f, ch=charges(f["side"], f["qty"] * f["price"])["total"], why="", learn=""))
    # same second: paper and typed ids are already in order; Groww ids are not, so its buys go first
    return sorted(out, key=lambda f: (f["at"], f["source"] == "live" and f["side"] == "SELL", f["id"]))


def trips():
    live, done = {}, []
    notes = {n["k"]: json.loads(n["v"]) for n in rows("SELECT k,v FROM journal_notes")}
    for f in fills():
        g = (f["source"], f["grp"]); t = live.get(g)
        if not t:
            t = dict(key="|".join((f["source"], f["symbol"], f["id"])), source=f["source"], symbol=f["symbol"], opened=f["at"], closed=None, bq=0, bv=0.0, sq=0, sv=0.0, open_qty=0, cost=0.0, raw=0.0, events=[], pnl=0.0, ch=0.0, why=[], learn=[], ids=[], orphan=f["side"] == "SELL")
            live[g] = t
        t["ids"].append("|".join((f["source"], f["symbol"], f["id"])))
        t["ch"] += f["ch"] or 0; val = f["qty"] * f["price"]
        if f["why"]: t["why"].append(f["why"])
        if f["learn"]: t["learn"].append(f["learn"])
        if f["side"] == "BUY":
            t["bq"] += f["qty"]; t["bv"] += val; t["open_qty"] += f["qty"]; t["cost"] += val + f["ch"]; t["raw"] += val
        else:
            t["sq"] += f["qty"]; t["sv"] += val
            if f["qty"] > t["open_qty"]: t["orphan"] = True       # sold shares whose buy was never recorded
            else:
                part, raw = t["cost"] * f["qty"] / t["open_qty"], t["raw"] * f["qty"] / t["open_qty"]; net = val - f["ch"] - part
                t["pnl"] += net; t["cost"] -= part; t["raw"] -= raw; t["events"].append(dict(at=f["at"], gross=val - raw, net=net, charges=val - raw - net))
            t["open_qty"] = max(0, t["open_qty"] - f["qty"])
            if t["open_qty"] == 0: t["closed"] = f["at"]; done.append(live.pop(g))
    out = []
    for t in done + list(live.values()):
        # a Groww order can arrive late and become the trip's first fill; keep using the key the notes were saved under
        t["key"] = next((k for k in t["ids"] if k in notes), t["key"]); out.append(finish(t, notes.get(t["key"], {})))
    return out


def finish(t, n):
    entry = t["bv"] / t["bq"] if t["bq"] else None; pnl = None if t["orphan"] or not t["sq"] else round(t["pnl"], 2)
    stop, target = n.get("stop"), n.get("target"); risk = entry - stop if entry and stop and stop < entry else None
    end = dt.date.fromisoformat((t["closed"] or now().isoformat())[:10])
    return dict(key=t["key"], source=t["source"], symbol=t["symbol"], opened=t["opened"], closed=t["closed"], qty=t["bq"] or t["sq"], open_qty=t["open_qty"], entry=round(entry, 2) if entry else None, exit=round(t["sv"] / t["sq"], 2) if t["sq"] else None,
                pnl=pnl, pct=round(pnl / (entry * t["sq"]) * 100, 2) if pnl is not None and entry else None, charges=round(t["ch"], 2), days=(end - dt.date.fromisoformat(t["opened"][:10])).days, orphan=t["orphan"], events=[] if t["orphan"] else t["events"], cost=t["cost"],
                r=round(pnl / (risk * t["sq"]), 2) if risk and pnl is not None else None, plan_rr=round((target - entry) / risk, 2) if risk and target and target > entry else None,
                reason=n.get("reason", " · ".join(t["why"])), learning=n.get("learning", " · ".join(t["learn"])), setup=n.get("setup", ""), emotion=n.get("emotion", ""), rating=n.get("rating", 0), mistakes=n.get("mistakes", []), stop=stop, target=target)


def breakdown(T, get):
    d = {}
    for t in T:
        for k in get(t):
            x = d.setdefault(k, dict(name=k, n=0, wins=0, pnl=0.0)); x["n"] += 1; x["wins"] += t["pnl"] > 0; x["pnl"] += t["pnl"]
    return sorted((dict(x, pnl=round(x["pnl"], 2), win_rate=round(x["wins"] / x["n"] * 100)) for x in d.values()), key=lambda x: x["pnl"])


def insights(T, C):
    out = []; W, L = [t for t in C if t["pnl"] > 0], [t for t in C if t["pnl"] <= 0]; avg = lambda a: sum(a) / len(a)
    if len(C) < 5: return [dict(good=None, text=f"Pattern pehchanne ke liye kam se kam 5 poore trades chahiye. Abhi {len(C)} hain.")]
    if W and L:
        w, l = avg([t["pnl"] for t in W]), avg([-t["pnl"] for t in L])
        if l > w: out.append(dict(good=False, text=f"Aapka ausat loss (₹{l:,.0f}) ausat profit (₹{w:,.0f}) se bada hai. Loss jaldi kaato."))
        elif w >= 1.5 * l: out.append(dict(good=True, text=f"Ausat profit (₹{w:,.0f}) ausat loss (₹{l:,.0f}) se kaafi bada hai."))
        dw, dl = avg([t["days"] for t in W]), avg([t["days"] for t in L])
        if dl > 1.5 * dw and dl >= 2: out.append(dict(good=False, text=f"Loss wale trades {dl:.0f} din rakhte ho, profit wale sirf {dw:.0f} din."))
    ns = sum(1 for t in C if not t["stop"]) / len(C)
    if ns > .5: out.append(dict(good=False, text=f"{ns * 100:.0f}% trades me stop-loss plan nahi likha."))
    nr = sum(1 for t in C if t["reason"]) / len(C)
    out.append(dict(good=nr >= .7, text=f"{nr * 100:.0f}% trades ki wajah likhi hai."))
    m = [x for x in breakdown(C, lambda t: t["mistakes"]) if x["pnl"] < 0]
    if m: out.append(dict(good=False, text=f"Sabse mehngi galti: \"{m[0]['name']}\" ({m[0]['n']} trades, ₹{-m[0]['pnl']:,.0f} ka nuksan)."))
    s = [x for x in breakdown(C, lambda t: [t["setup"]] if t["setup"] else []) if x["n"] >= 3]
    if s and s[-1]["pnl"] > 0: out.append(dict(good=True, text=f"Sabse achha setup ab tak: {s[-1]['name']} ({s[-1]['n']} trades, ₹{s[-1]['pnl']:,.0f})."))
    return out


def view(source="all"):
    T = [t for t in trips() if source == "all" or t["source"] == source]; C = [t for t in T if t["closed"] and t["pnl"] is not None]; W = [t["pnl"] for t in C if t["pnl"] > 0]; L = [-t["pnl"] for t in C if t["pnl"] <= 0]; days = {}
    for t in C: d = t["closed"][:10]; x = days.setdefault(d, dict(pnl=0.0, n=0)); x["pnl"] = round(x["pnl"] + t["pnl"], 2); x["n"] += 1
    R = [t["r"] for t in C if t["r"] is not None]
    return dict(trips=sorted(T, key=lambda t: t["closed"] or "9", reverse=True), days=days, options=dict(setups=SETUPS, emotions=EMOTIONS, mistakes=MISTAKES), sync=core.kv("journal_sync"),
                stats=dict(closed=len(C), open=sum(1 for t in T if not t["closed"]), win_rate=round(len(W) / len(C) * 100) if C else None, pnl=round(sum(W) - sum(L), 2), avg_win=round(sum(W) / len(W), 2) if W else None, avg_loss=round(sum(L) / len(L), 2) if L else None,
                           charges=round(sum(t["charges"] for t in T), 2), avg_r=round(sum(R) / len(R), 2) if R else None, unwritten=sum(1 for t in T if t["closed"] and not t["learning"])),
                insights=insights(T, C), by_setup=breakdown(C, lambda t: [t["setup"]] if t["setup"] else []), by_mistake=breakdown(C, lambda t: t["mistakes"]), by_emotion=breakdown(C, lambda t: [t["emotion"]] if t["emotion"] else []))


def opt_price(v, label):
    if v in (None, ""): return None
    from paper import price
    return price(v, label)


def save(d):
    k = str(d.get("key")); t = next((t for t in trips() if t["key"] == k), None)
    if not t: raise AppError("Yeh trade nahi mila.")
    stop, target = opt_price(d.get("stop"), "Stop-loss"), opt_price(d.get("target"), "Target")
    if t["entry"] and stop and stop >= t["entry"]: raise AppError(f"Stop-loss kharid price ({t['entry']}) se neeche hona chahiye.")
    if t["entry"] and target and target <= t["entry"]: raise AppError(f"Target kharid price ({t['entry']}) se upar hona chahiye.")
    try: rating = min(5, max(0, int(d.get("rating") or 0)))
    except (TypeError, ValueError): rating = 0
    v = dict(reason=str(d.get("reason") or "")[:1000], learning=str(d.get("learning") or "")[:1000], setup=d.get("setup") if d.get("setup") in SETUPS else "", emotion=d.get("emotion") if d.get("emotion") in EMOTIONS else "",
             rating=rating, mistakes=[m for m in MISTAKES if m in (d.get("mistakes") or [])], stop=stop, target=target)
    run("INSERT OR REPLACE INTO journal_notes VALUES(?,?,?)", k, json.dumps(v), now().isoformat(timespec="seconds"))


def day(v, label):
    try: x = dt.date.fromisoformat(str(v))
    except ValueError: raise AppError(f"{label} sahi se chuno.")
    if x > now().date(): raise AppError(f"{label} aane wale din ki nahi ho sakti.")
    return x


def add_manual(d):
    from paper import price, whole
    s = market.INSTR.get(d.get("symbol"))["symbol"]; q, bp, bd = whole(d.get("qty")), price(d.get("buy_price"), "Kharid price"), day(d.get("buy_date"), "Kharid date"); g = f"{time.time_ns():016x}{uuid.uuid4().hex[:4]}"; sell = None      # ids sort in the order typed: same-day trades have no clock time
    if d.get("sell_price") not in (None, ""): sell = (price(d["sell_price"], "Bechne ka price"), day(d.get("sell_date"), "Bechne ki date"))
    if sell and sell[1] < bd: raise AppError("Bechne ki date kharid se pehle ki hai.")
    with core.transaction():
        run("INSERT INTO journal_fills VALUES(?,?,?,?,?,?,?,?)", g + "b", "manual", g, s, "BUY", q, bp, f"{bd}T00:00:00+05:30")
        if sell: run("INSERT INTO journal_fills VALUES(?,?,?,?,?,?,?,?)", g + "s", "manual", g, s, "SELL", q, sell[0], f"{sell[1]}T00:00:00+05:30")
    return f"manual|{s}|{g}b"


def manual_group(key):
    p = str(key).split("|")
    r = rows("SELECT * FROM journal_fills WHERE source='manual' AND id=?", p[2]) if len(p) == 3 and p[0] == "manual" else []
    if not r: raise AppError("Sirf haath se likhe trade badal sakte ho.")
    return r[0]


def close_manual(d):
    from paper import price
    b = manual_group(d.get("key")); p, x = price(d.get("price"), "Bechne ka price"), day(d.get("date"), "Bechne ki date")
    if str(x) < b["at"][:10]: raise AppError("Bechne ki date kharid se pehle ki hai.")
    done = run("INSERT OR IGNORE INTO journal_fills VALUES(?,?,?,?,?,?,?,?)", b["grp"] + "s", "manual", b["grp"], b["symbol"], "SELL", b["qty"], p, f"{x}T00:00:00+05:30").rowcount
    if not done: raise AppError("Yeh trade pehle se band hai.")


def delete_manual(d):
    b = manual_group(d.get("key"))
    with core.transaction(): run("DELETE FROM journal_fills WHERE grp=? AND source='manual'", b["grp"]); run("DELETE FROM journal_notes WHERE k=?", d["key"])


def stamp(v):
    """Groww times as IST ISO text. Anything unreadable becomes 'now', so one odd row cannot break the page."""
    try:
        x = dt.datetime.fromtimestamp(v / 1000 if v > 1e11 else v, core.IST) if isinstance(v, (int, float)) else dt.datetime.fromisoformat(str(v).strip().replace(" ", "T").replace("Z", "+00:00"))
        x = x.replace(tzinfo=core.IST) if x.tzinfo is None else x.astimezone(core.IST)
    except (ValueError, OverflowError, OSError): x = now()
    return x.isoformat(timespec="seconds")


def sync():
    """Copy today's executed delivery orders from Groww (its order list only covers the current day). Read-only."""
    import live
    n = 0
    for o in live.all_orders():
        try: q, p = int(float(o.get("filled_quantity") or 0)), float(o.get("average_fill_price") or 0)
        except (TypeError, ValueError): continue
        if q <= 0 or p <= 0 or o.get("product") != "CNC" or o.get("transaction_type") not in ("BUY", "SELL") or not o.get("groww_order_id") or not o.get("trading_symbol"): continue
        run("INSERT INTO journal_fills VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET qty=excluded.qty, price=excluded.price", str(o["groww_order_id"]), "live", o["trading_symbol"], o["trading_symbol"], o["transaction_type"], q, p, stamp(o.get("exchange_time") or o.get("created_at"))); n += 1
    core.kv_set("journal_sync", now().isoformat(timespec="seconds")); return n


def loop():
    while True:
        t = now()
        if market.GROWW.configured() and t.weekday() < 5 and dt.time(9, 20) <= t.time() <= dt.time(16, 30):
            try: sync()
            except Exception as e: print("journal sync:", type(e).__name__, e)
        time.sleep(600)


def start(): threading.Thread(target=loop, daemon=True).start()
