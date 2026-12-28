"""Dashboard P&L. Every figure comes from the journal's round trips, one source at a time: paper and real money are never added together.

gross - charges = net, per sale. A sale's charges include its share of the buying charges, so nothing is counted before shares are sold.
"""
import datetime as dt
import journal, market, paper
from core import AppError, now

SOURCES = ("paper", "live", "manual")


def start_of(period):
    d = now().date()
    if period == "today": return d
    if period in ("7", "30"): return d - dt.timedelta(days=int(period) - 1)
    if period == "fy": return dt.date(d.year if d.month >= 4 else d.year - 1, 4, 1)      # Indian financial year
    if period == "all": return dt.date.min
    raise AppError("Period sahi nahi hai.")


def drawdown(steps):
    total = peak = worst = 0.0
    for s in steps:
        total += s; peak = max(peak, total); worst = min(worst, total - peak)
    return worst


def streaks(wins):
    best = worst = run = 0
    for w in wins:
        run = run + 1 if w and run >= 0 else 1 if w else run - 1 if run <= 0 else -1
        best, worst = max(best, run), min(worst, run)
    return dict(now=run, win=best, loss=-worst)


def group(ev, key):
    d = {}
    for e in ev:
        x = d.setdefault(key(e), dict(gross=0.0, charges=0.0, net=0.0, n=0)); x["n"] += 1
        for k in ("gross", "charges", "net"): x[k] += e[k]
    return {k: {a: round(b, 2) for a, b in v.items()} for k, v in d.items()}


def view(source, period):
    if source not in SOURCES: raise AppError("Source sahi nahi hai.")
    a = start_of(period).isoformat(); T = [t for t in journal.trips() if t["source"] == source]
    ev = sorted((dict(e, symbol=t["symbol"]) for t in T for e in t["events"] if e["at"][:10] >= a), key=lambda e: e["at"])
    C = sorted((t for t in T if t["closed"] and t["pnl"] is not None and t["closed"][:10] >= a), key=lambda t: t["closed"])
    W, L = [t for t in C if t["pnl"] > 0], [t for t in C if t["pnl"] <= 0]; s = lambda X: sum(t["pnl"] for t in X); r = lambda v: None if v is None else round(v, 2)
    gross, ch, net = (sum(e[k] for e in ev) for k in ("gross", "charges", "net")); days = group(ev, lambda e: e["at"][:10]); run, curve = 0.0, []
    for d in sorted(days): run += days[d]["net"]; curve.append([d, round(run, 2)])
    brief = lambda t: dict(symbol=t["symbol"], pnl=t["pnl"], pct=t["pct"], closed=t["closed"]) if t else None; aw, al = s(W) / len(W) if W else None, -s(L) / len(L) if L else None; dn = [x["net"] for x in days.values()]
    return dict(source=source, period=period, gross=r(gross), charges=r(ch), net=r(net), sales=len(ev), trades=len(C), wins=len(W), losses=len(L), open=sum(1 for t in T if not t["closed"]), unknown=sum(1 for t in T if t["orphan"]),
                win_rate=round(len(W) / len(C) * 100) if C else None, profit=r(s(W)), loss=r(-s(L)), profit_factor=r(s(W) / -s(L)) if L and s(L) < 0 else None, avg_win=r(aw), avg_loss=r(al), payoff=r(aw / al) if aw and al else None,
                expectancy=r(s(C) / len(C)) if C else None, drawdown=r(drawdown(days[d]["net"] for d in sorted(days))), best=brief(max(C, key=lambda t: t["pnl"], default=None)), worst=brief(min(C, key=lambda t: t["pnl"], default=None)),
                hold_win=r(sum(t["days"] for t in W) / len(W)) if W else None, hold_loss=r(sum(t["days"] for t in L) / len(L)) if L else None, streak=streaks([t["pnl"] > 0 for t in C]), green_days=sum(1 for x in dn if x > 0), red_days=sum(1 for x in dn if x < 0),
                days=[[d, days[d]["net"]] for d in sorted(days)], curve=curve, months=[dict(v, month=k) for k, v in sorted(group(ev, lambda e: e["at"][:7]).items(), reverse=True)][:12],
                symbols=sorted((dict(v, symbol=k) for k, v in group(ev, lambda e: e["symbol"]).items()), key=lambda x: -x["net"]))


def open_pnl(source):
    """What the still-open trades are worth right now, against cost including buying charges. Selling charges are not deducted yet."""
    if source not in SOURCES: raise AppError("Source sahi nahi hai.")
    O = {}
    for t in journal.trips():
        if t["source"] == source and not t["closed"] and not t["orphan"]:
            x = O.setdefault(t["symbol"], dict(symbol=t["symbol"], qty=0, cost=0.0)); x["qty"] += t["open_qty"]; x["cost"] += t["cost"]
    out, missing = [], []
    for i, x in enumerate(O.values()):
        try:
            if i >= 25: raise AppError("bahut zyada")        # keeps one page load well inside Groww's rate limit
            p = market.quote(x["symbol"], 15)["ltp"]; v = p * x["qty"]
            out.append(dict(symbol=x["symbol"], qty=x["qty"], avg=round(x["cost"] / x["qty"], 2), ltp=p, cost=round(x["cost"], 2), value=round(v, 2), pnl=round(v - x["cost"], 2), pct=round((v / x["cost"] - 1) * 100, 2)))
        except AppError: missing.append(x["symbol"])
    return dict(start=paper.begin() if source == "paper" else None, rows=sorted(out, key=lambda x: -x["pnl"]), missing=missing, invested=round(sum(x["cost"] for x in O.values()), 2), pnl=None if missing else round(sum(x["pnl"] for x in out), 2))
