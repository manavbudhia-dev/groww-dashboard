"""Bazaar Dashboard: python app.py -> http://127.0.0.1:8321"""
import datetime as dt, json, os, threading, webbrowser
from contextlib import asynccontextmanager
from fastapi import Body, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
import access, backtest as bt, core, history, journal, live, market, metrics, paper
from core import AppError

PORT = int(os.environ.get("DASH_PORT", "8321"))
LOCAL = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}


@asynccontextmanager
async def life(app):
    threading.Thread(target=market.INSTR.load, daemon=True).start(); paper.start(); journal.start(); yield


app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def only_this_page(req: Request, nxt):
    """Other websites open in the same browser must not be able to read this app or place orders through it."""
    pub, origin = access.public_host(), req.headers.get("origin")
    if req.url.path == "/healthz": return JSONResponse({"ok": True})
    hosts = {pub} if pub else LOCAL; origins = {f"https://{pub}"} if pub else {f"http://{h}" for h in LOCAL}
    if pub and not await run_in_threadpool(access.allowed, req.headers.get("cf-access-jwt-assertion")):
        return JSONResponse({"error": "Login zaroori hai. Page reload karo."}, 403)
    if req.headers.get("host") not in hosts or (origin and origin not in origins) or (req.url.path.startswith("/api/") and req.headers.get("x-dash") != "1"):
        return JSONResponse({"error": "Not allowed"}, 403)
    r = await nxt(req); r.headers["Cache-Control"] = "no-store"; r.headers["X-Frame-Options"] = "DENY"
    r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"
    return r


@app.exception_handler(AppError)
async def app_error(_, e): return JSONResponse({"error": str(e)}, 400)


@app.exception_handler(Exception)
async def other_error(_, e): return JSONResponse({"error": f"App me gadbad hui ({type(e).__name__}). Terminal me details dekho."}, 500)


@app.get("/api/status")
def status(): return dict(configured=market.GROWW.configured(), data_blocked=market.blocked(), time=core.now().isoformat(timespec="seconds"), live=live.status())


@app.post("/api/connect")
def connect():
    market.GROWW.connect(force=True); market._blocked.clear()
    try: market.quote("RELIANCE", 0)      # finds out right away whether live prices are allowed
    except AppError: pass
    return status()


@app.get("/api/search")
def search(q: str): return market.INSTR.search(q) if q.strip() else []


@app.get("/api/quote")
def quote(symbol: str): s = market.INSTR.get(symbol); return dict(**market.quote(s["symbol"]), name=s["name"], tick=s["tick"])


@app.get("/api/quotes")
def quotes(symbols: str):
    out = {}
    for s in symbols.split(",")[:20]:
        try: out[s] = market.quote(market.INSTR.get(s)["symbol"], 20)
        except AppError as e: out[s] = dict(error=str(e))
    return out


@app.get("/api/watch")
def watch(): return core.kv("watch", ["RELIANCE", "TCS", "HDFCBANK", "INFY", "ITC", "SBIN"])


@app.post("/api/watch")
def set_watch(d: dict = Body()):
    w = list(dict.fromkeys(market.INSTR.get(s)["symbol"] for s in (d.get("symbols") or [])[:20])); core.kv_set("watch", w); return w


@app.get("/api/candles")
def candles(symbol: str, days: int = 400):
    e = core.now().date(); h = history.get(market.INSTR.get(symbol)["symbol"], str(e - dt.timedelta(days=min(max(days, 30), 1500))), str(e)); return dict(candles=h["candles"], source=h["source"], warnings=h["warnings"])


@app.get("/api/charges")
def get_charges(side: str, value: float): return core.charges(side, value)


# ---- backtest ----
@app.get("/api/strategies")
def strategies(): return {k: dict(name=s["name"], about=s["about"], params=s["params"]) for k, s in bt.STRATEGIES.items()}


@app.post("/api/backtest")
def backtest(d: dict = Body()):
    def num(k, df, lo, hi, label):
        try: v = float(d.get(k, df) or 0)
        except (TypeError, ValueError): raise AppError(f"{label}: number daalo.")
        if not lo <= v <= hi: raise AppError(f"{label}: {lo:g} se {hi:g} ke beech rakho.")
        return v
    sym = market.INSTR.get(d.get("symbol"))["symbol"]; st = d.get("strategy"); p = bt.clean(st, d.get("params") or {})
    try: a, b = dt.date.fromisoformat(d.get("start", "")), dt.date.fromisoformat(d.get("end", ""))
    except ValueError: raise AppError("Date sahi se chuno.")
    b = min(b, core.now().date())
    if (b - a).days < 90: raise AppError("Kam se kam 3 mahine ka period chuno.")
    cap, size, stop, tgt, slip = num("capital", 100000, 1000, 1e9, "Capital"), num("size", 100, 1, 100, "Position size %"), num("stop", 0, 0, 50, "Stop-loss %"), num("target", 0, 0, 500, "Target %"), num("slip", 0.05, 0, 2, "Slippage %")
    h = history.get(sym, str(a - dt.timedelta(days=420)), str(b), test_from=str(a)); c, src = h["candles"], h["source"]      # extra year warms up long averages, from the same checked and adjusted data
    first = next((i for i, x in enumerate(c) if x[0] >= str(a)), None)
    if first is None or len(c) - first < 40: raise AppError("Is period ka data kam hai.")
    first = max(first, 1); r = bt.run_one(c, first, st, p, cap, size, stop, tgt, slip); bench = bt.benchmark(c, first, cap, slip)
    warn = list(h["warnings"])
    if c[first][0] > str(a + dt.timedelta(days=10)): warn.append(f"Data {c[first][0]} se hi mila, isliye test wahin se shuru hua.")
    if r["summary"]["trades"] < 20: warn.append(f"Sirf {r['summary']['trades']} poore trades hue. Itne kam trades se strategy achhi hai ya kismat, kehna mushkil hai.")
    if (r["parts"][0]["ret"] > 0) != (r["parts"][1]["ret"] > 0): warn.append("Period ke pehle 70% aur aakhri 30% ka result ulta hai. Strategy har market me ek jaisi nahi chali.")
    compare = []
    for k, s in bt.STRATEGIES.items():
        pp = p if k == st else {x["k"]: x["d"] for x in s["params"]}
        compare.append(dict(id=k, name=s["name"], **bt.run_one(c, first, k, pp, cap, size, stop, tgt, slip)["summary"]))
    days = [x[0] for x in c[first:]]; bs = bt.rnd(bt.stats([cap] + bench))
    cfg = dict(symbol=sym, strategy=st, params=p, start=str(a), end=str(b), capital=cap, size=size, stop=stop, target=tgt, slip=slip)
    core.run("INSERT INTO runs(created,symbol,strategy,config,summary) VALUES(?,?,?,?,?)", core.now().isoformat(timespec="seconds"), sym, st, json.dumps(cfg), json.dumps(dict(r["summary"], bench=bs["ret"], source=src)))
    return dict(config=cfg, source=src, summary=r["summary"], bench=bs, parts=r["parts"], cut_day=r["cut_day"], open=r["open"], trades=r["trades"], warnings=warn, compare=compare,
                candles=c[first:], equity=[[x, round(y, 2)] for x, y in zip(days, r["equity"])], bench_equity=[[x, round(y, 2)] for x, y in zip(days, bench)])


@app.get("/api/runs")
def runs(): return [dict(id=r["id"], created=r["created"], symbol=r["symbol"], strategy=bt.STRATEGIES.get(r["strategy"], {}).get("name", r["strategy"]), config=json.loads(r["config"]), summary=json.loads(r["summary"])) for r in core.rows("SELECT * FROM runs ORDER BY id DESC LIMIT 30")]


# ---- paper ----
@app.get("/api/paper")
def paper_get(): return paper.snapshot()


@app.post("/api/paper/order")
def paper_order(d: dict = Body()): return paper.place(d)


@app.post("/api/paper/cancel")
def paper_cancel(d: dict = Body()): paper.cancel(d.get("id")); return {}


@app.post("/api/paper/reset")
def paper_reset(d: dict = Body()):
    if d.get("confirm") != "RESET": raise AppError("Confirm nahi hua.")
    paper.reset(d.get("start")); return dict(start=paper.begin())


# ---- dashboard P&L ----
@app.get("/api/metrics")
def metrics_get(source: str = "paper", period: str = "all"): return metrics.view(source, period)


@app.get("/api/metrics/open")
def metrics_open(source: str = "paper"): return metrics.open_pnl(source)


# ---- journal ----
@app.get("/api/journal")
def journal_get(source: str = "all"): return journal.view(source)


@app.post("/api/journal/save")
def journal_save(d: dict = Body()): journal.save(d); return {}


@app.post("/api/journal/add")
def journal_add(d: dict = Body()): return dict(key=journal.add_manual(d))


@app.post("/api/journal/close")
def journal_close(d: dict = Body()): journal.close_manual(d); return {}


@app.post("/api/journal/delete")
def journal_delete(d: dict = Body()): journal.delete_manual(d); return {}


@app.post("/api/journal/sync")
def journal_sync(): return dict(count=journal.sync())


# ---- live ----
@app.get("/api/live/account")
def live_account(): return live.account()


@app.post("/api/live/arm")
def live_arm(d: dict = Body()): live.arm(d.get("phrase")); return live.status()


@app.post("/api/live/disarm")
def live_disarm(): live.disarm(); return live.status()


@app.post("/api/live/preview")
def live_preview(d: dict = Body()): return live.preview(d)


@app.post("/api/live/place")
def live_place(d: dict = Body()): return live.place(d.get("token"))


@app.post("/api/live/cancel")
def live_cancel(d: dict = Body()): return live.cancel(d.get("id"))


@app.get("/")
def index(): return FileResponse(core.ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=core.ROOT / "static"))

if __name__ == "__main__":
    import uvicorn
    access.check_config()
    if os.environ.get("DASH_NO_BROWSER") != "1": threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    print(f"\n  Dashboard: http://127.0.0.1:{PORT}   (band karne ke liye Ctrl+C)\n")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")      # local only: never exposed to the network
