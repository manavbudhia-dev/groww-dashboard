"""Daily-candle backtester. Signals use data up to a day's close; orders fill at the NEXT day's open."""
import math, statistics
from core import AppError, charges


def sma(v, n):
    out, s = [], 0.0
    for i, x in enumerate(v):
        s += x
        if i >= n: s -= v[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


def ema(v, n):
    out, e = [], None
    for i, x in enumerate(v):
        if i == n - 1: e = sum(v[:n]) / n
        elif i >= n: e += (x - e) * 2 / (n + 1)
        out.append(e)
    return out


def rsi(v, n):
    out, g, l = [None] * min(len(v), n), 0.0, 0.0
    for i in range(1, len(v)):
        d = v[i] - v[i - 1]; up, dn = max(d, 0), max(-d, 0)
        if i <= n:
            g += up / n; l += dn / n
        else:
            g, l = (g * (n - 1) + up) / n, (l * (n - 1) + dn) / n
        if i >= n: out.append(100.0 if l == 0 else 100 - 100 / (1 + g / l))
    return out


def cross(fn, c, p):
    f, s = fn([x[4] for x in c], p["fast"]), fn([x[4] for x in c], p["slow"])
    return [int(a is not None and b is not None and a > b) for a, b in zip(f, s)]


def hold(enter, leave):
    pos, out = 0, []
    for a, b in zip(enter, leave):
        pos = 0 if pos and b else 1 if not pos and a else pos
        out.append(pos)
    return out


def s_rsi(c, p):
    r = rsi([x[4] for x in c], p["period"])
    return hold([x is not None and x < p["buy"] for x in r], [x is not None and x > p["sell"] for x in r])


def s_break(c, p):
    e, x = p["entry"], p["exit"]
    return hold([i >= e and c[i][4] > max(k[2] for k in c[i - e:i]) for i in range(len(c))],
                [i >= x and c[i][4] < min(k[3] for k in c[i - x:i]) for i in range(len(c))])


def s_boll(c, p):
    v, n = [x[4] for x in c], p["period"]; m = sma(v, n)
    low = [m[i] - p["width"] * statistics.pstdev(v[i - n + 1:i + 1]) if m[i] is not None else None for i in range(len(v))]
    return hold([l is not None and x < l for x, l in zip(v, low)], [a is not None and x > a for x, a in zip(v, m)])


def P(k, label, d, lo, hi, step=1): return dict(k=k, label=label, d=d, lo=lo, hi=hi, step=step)


STRATEGIES = {
    "sma": dict(name="SMA Crossover", about="Chhoti SMA badi SMA ke upar jaye to kharido, neeche aaye to becho. Trend pakadta hai, sideways market me baar-baar galat signal deta hai.",
                params=[P("fast", "Chhoti SMA", 20, 2, 100), P("slow", "Badi SMA", 50, 5, 250)], fn=lambda c, p: cross(sma, c, p)),
    "ema": dict(name="EMA Crossover", about="SMA jaisa hi, par naye price ko zyada weight. Tez react karta hai, isliye trades aur charges zyada.",
                params=[P("fast", "Chhoti EMA", 12, 2, 100), P("slow", "Badi EMA", 26, 5, 250)], fn=lambda c, p: cross(ema, c, p)),
    "rsi": dict(name="RSI Reversal", about="RSI bahut neeche (oversold) ho to kharido, wapas upar aaye to becho. Girte trend me jaldi phas sakta hai, stop-loss zaroor rakho.",
                params=[P("period", "RSI period", 14, 2, 50), P("buy", "Kharido jab RSI <", 30, 5, 50), P("sell", "Becho jab RSI >", 55, 40, 95)], fn=s_rsi),
    "breakout": dict(name="Breakout", about="Price pichhle N din ka high tode to kharido, M din ka low tode to becho. Jeet kam baar, par badi.",
                     params=[P("entry", "High kitne din ka", 20, 5, 250), P("exit", "Low kitne din ka", 10, 3, 100)], fn=s_break),
    "bollinger": dict(name="Bollinger Bounce", about="Price neeche wale band se neeche band ho to kharido, average par wapas aaye to becho.",
                      params=[P("period", "Period", 20, 5, 100), P("width", "Band chaudai", 2.0, 0.5, 4, 0.1)], fn=s_boll),
}


def clean(strategy, params):
    if strategy not in STRATEGIES: raise AppError("Strategy nahi mili.")
    out = {}
    for p in STRATEGIES[strategy]["params"]:
        try: v = float(params.get(p["k"], p["d"]))
        except (TypeError, ValueError): raise AppError(f"{p['label']}: number daalo.")
        if not p["lo"] <= v <= p["hi"]: raise AppError(f"{p['label']}: {p['lo']} se {p['hi']} ke beech rakho.")
        out[p["k"]] = v if p["step"] < 1 else int(v)
    if "fast" in out and out["fast"] >= out["slow"]: raise AppError("Chhoti average badi se kam honi chahiye.")
    return out


def stats(eq):
    """eq: daily portfolio values."""
    if len(eq) < 2: return dict(ret=0, cagr=None, dd=0, sharpe=None)
    peak, dd = eq[0], 0.0
    for v in eq:
        peak = max(peak, v); dd = min(dd, v / peak - 1)
    r = [b / a - 1 for a, b in zip(eq, eq[1:])]; sd = statistics.pstdev(r); yrs = len(r) / 250
    return dict(ret=(eq[-1] / eq[0] - 1) * 100, cagr=((eq[-1] / eq[0]) ** (1 / yrs) - 1) * 100 if yrs >= 0.5 else None, dd=dd * 100,
                sharpe=statistics.mean(r) / sd * math.sqrt(250) if sd > 0 else None)


def simulate(c, sig, first, capital, size=100, stop=0, target=0, slip=0.05):
    """c: candles incl. warm-up; trading starts at index `first`. size/stop/target/slip are percentages."""
    s, cash, qty, entry, eq, trades, blocked = slip / 100, float(capital), 0, None, [], [], False
    paid = 0.0

    def leave(i, px, why):
        nonlocal cash, qty, entry, paid
        px *= 1 - s; val = px * qty; ch = charges("SELL", val)["total"]; cash += val - ch; paid += ch
        pnl = val - ch - entry["cost"]
        trades.append(dict(buy=entry["day"], buy_px=round(entry["px"], 2), sell=c[i][0], sell_px=round(px, 2), qty=qty, pnl=round(pnl, 2),
                           pct=round(pnl / entry["cost"] * 100, 2), days=i - entry["i"], why=why))
        qty, entry = 0, None

    for i in range(first, len(c)):
        day, o, h, l, close, _ = c[i]; want = sig[i - 1] if i else 0
        if not want: blocked = False
        if qty and not want: leave(i, o, "Signal")
        elif not qty and want and not blocked:
            px = o * (1 + s); equity = cash; n = int(min(equity * size / 100, cash) / px)
            while n > 0 and n * px + charges("BUY", n * px)["total"] > cash: n -= 1
            if n > 0:
                ch = charges("BUY", n * px)["total"]; cost = n * px + ch; cash -= cost; paid += ch; qty = n
                entry = dict(i=i, day=day, px=px, cost=cost)
        if qty:
            sp, tp = entry["px"] * (1 - stop / 100), entry["px"] * (1 + target / 100)
            if stop and l <= sp: leave(i, min(o, sp), "Stop-loss"); blocked = True      # stop assumed first if both hit
            elif target and h >= tp: leave(i, max(o, tp), "Target"); blocked = True
        eq.append(cash + qty * close)
    open_pos = None
    if qty: open_pos = dict(buy=entry["day"], buy_px=round(entry["px"], 2), qty=qty, value=round(qty * c[-1][4], 2), pnl=round(qty * c[-1][4] - entry["cost"], 2))
    return dict(equity=eq, trades=trades, open=open_pos, charges=round(paid, 2))


def rnd(d): return {k: round(v, 2) if isinstance(v, float) else v for k, v in d.items()}


def run_one(c, first, strategy, params, capital, size, stop, target, slip):
    sig = STRATEGIES[strategy]["fn"](c, params)
    r = simulate(c, sig, first, capital, size, stop, target, slip)
    eq = [capital] + r["equity"]; cut = max(1, int(len(eq) * 0.7)); T = r["trades"]
    win, loss = [t["pnl"] for t in T if t["pnl"] > 0], [-t["pnl"] for t in T if t["pnl"] <= 0]
    r["summary"] = rnd(dict(**stats(eq), trades=len(T), win_rate=len(win) / len(T) * 100 if T else None, avg_win=statistics.mean(win) if win else None,
                            avg_loss=statistics.mean(loss) if loss else None, profit_factor=sum(win) / sum(loss) if win and sum(loss) > 0 else None,
                            charges=r["charges"], final=eq[-1]))
    r["parts"] = [rnd(stats(eq[:cut])), rnd(stats(eq[cut - 1:]))]
    r["cut_day"] = c[first + cut - 1][0] if first + cut - 1 < len(c) else c[-1][0]
    return r


def benchmark(c, first, capital, slip):
    return simulate(c, [1] * len(c), first, capital, 100, 0, 0, slip)["equity"]


def data_warnings(c, first):
    w = []
    for a, b in zip(c[max(0, first - 1):], c[max(1, first):]):
        if abs(b[1] / a[4] - 1) > 0.25:
            w.append(f"{b[0]} ko price raaton-raat {(b[1] / a[4] - 1) * 100:+.0f}% badla. Yeh split/bonus ho sakta hai jo data me adjust nahi hua, tab result galat hoga.")
    return w[:3]
