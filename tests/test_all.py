import datetime as dt, os, sys, tempfile, time
from pathlib import Path
os.environ.update(DASH_DATA_DIR=tempfile.mkdtemp(), GROWW_API_KEY="", GROWW_TOTP_SECRET="", GROWW_API_SECRET="", LIVE_TRADING="off", LIVE_MAX_ORDER_VALUE="5000", LIVE_MAX_DAILY_VALUE="9000", LIVE_MAX_DAILY_ORDERS="3")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pytest
import backtest as bt, core, journal, live, market, metrics, paper
from core import AppError, IST, charges

OPEN = dt.datetime(2026, 12, 23, 11, 0, tzinfo=IST)      # a Wednesday
class Clock: t = OPEN
class API:
    """Stands in for growwapi.GrowwAPI; records orders."""
    def __init__(s): s.sent, s.fail, s.ltp, s.found = [], None, 100.0, None
    def get_quote(s, **k): return dict(last_price=s.ltp, day_change=1.0, ohlc={}, last_trade_time=int(Clock.t.timestamp() * 1000), upper_circuit_limit=110, lower_circuit_limit=90)
    def get_available_margin_details(s, **k): return dict(clear_cash=8000, equity_margin_details=dict(cnc_balance_available=8000))
    def get_holdings_for_user(s, **k): return dict(holdings=[dict(trading_symbol="ABC", quantity=5, average_price=90)])
    def get_positions_for_user(s, **k): return dict(positions=[])
    def get_order_list(s, **k): return dict(order_list=[])
    def get_ltp(s, **k): return {"NSE_ABC": s.ltp}
    def place_order(s, **k):
        s.sent.append(k)
        if s.fail: raise s.fail
        return dict(groww_order_id="G1", order_status="ACKED", remark="ok")
    def get_order_status_by_reference(s, **k):
        if s.found: return s.found
        raise RuntimeError("x")

@pytest.fixture(autouse=True)
def world(monkeypatch):
    api = API(); Clock.t = OPEN
    for m in (core, market, paper, live, journal, metrics): monkeypatch.setattr(m, "now", lambda: Clock.t)
    monkeypatch.setattr(market.INSTR, "loaded", time.time()); monkeypatch.setattr(market.INSTR, "by_symbol", {"ABC": dict(symbol="ABC", name="Abc", groww="NSE-ABC", tick=0.05, buy=True, sell=True)})
    monkeypatch.setattr(market.GROWW, "api", api); market._blocked.clear(); core.run("DELETE FROM journal_fills"); core.run("DELETE FROM journal_notes")
    monkeypatch.setattr(market, "quote", lambda s, max_age=None: market.GROWW.quote(s)); monkeypatch.setattr(live.time, "sleep", lambda s: None)
    monkeypatch.setenv("GROWW_API_KEY", "k"); monkeypatch.setenv("GROWW_TOTP_SECRET", "s"); monkeypatch.setenv("LIVE_TRADING", "off")
    paper.reset(1000000); core.run("DELETE FROM live_log"); live.disarm(); return api

def C(rows): return [[f"d{i:03}", *r, 1000] for i, r in enumerate(rows)]

# ---- charges ----
def test_charges():
    b, s = charges("BUY", 10000), charges("SELL", 10000)
    assert (b["brokerage"], b["stt"], b["stamp"], b["dp"]) == (10, 10, 1.5, 0) and s["dp"] == 20 and s["stamp"] == 0
    assert charges("BUY", 1000)["brokerage"] == 5 and charges("BUY", 1e6)["brokerage"] == 20
    assert s["gst"] == round(0.18 * (10 + 10000 * 0.0000327 + 20), 2)

# ---- backtest ----
def test_fill_next_open_not_signal_close():
    c = C([(10, 10, 10, 10), (10, 20, 10, 20), (30, 30, 30, 30), (40, 40, 40, 40), (50, 50, 50, 50)])
    r = bt.simulate(c, [0, 1, 0, 0, 0], 1, 100000, slip=0); t = r["trades"][0]
    assert (t["buy"], t["buy_px"], t["sell"], t["sell_px"]) == ("d002", 30, "d003", 40)
    assert r["equity"][-1] == pytest.approx(100000 + t["pnl"], abs=.01)

def test_no_lookahead():
    import random; random.seed(1); p, rows = 100, []
    for _ in range(300): o = p; p *= 1 + random.gauss(0, .02); rows.append((o, max(o, p) * 1.01, min(o, p) * .99, p))
    c = C(rows)
    for k, s in bt.STRATEGIES.items():
        P = {x["k"]: x["d"] for x in s["params"]}; full = s["fn"](c, P)
        assert any(full) and all(s["fn"](c[:n], P) == full[:n] for n in (60, 150, 299)), k

def test_stop_gap_and_no_instant_reentry():
    c = C([(100, 100, 100, 100), (100, 101, 99, 100), (80, 82, 79, 81), (81, 90, 81, 90), (90, 95, 90, 95)])
    r = bt.simulate(c, [1] * 5, 1, 100000, stop=5, slip=0)
    assert len(r["trades"]) == 1 and r["trades"][0]["sell_px"] == 80 and r["open"] is None     # gap: fills at open, not at 95

def test_stop_wins_when_both_hit():
    r = bt.simulate(C([(100,) * 4, (100, 120, 90, 100)]), [1, 1], 1, 100000, stop=5, target=10, slip=0)
    assert r["trades"][0]["why"] == "Stop-loss" and r["trades"][0]["sell_px"] == 95

def test_indicators():
    assert bt.sma([1, 2, 3, 4], 2) == [None, 1.5, 2.5, 3.5] and bt.ema([1, 2, 3], 2) == [None, 1.5, 2.5]
    r = bt.rsi([1, 2, 3, 2, 3, 4], 3); assert r[:3] == [None] * 3 and len(r) == 6 and r[3] == pytest.approx(66.667, abs=.01)

# ---- paper ----
def buy(**k): return paper.place(dict(symbol="ABC", side="BUY", type="MARKET", qty=10) | k)
def test_paper_round_trip(world):
    o = buy(); assert o["status"] == "FILLED" and o["fill_price"] == 100.05
    world.ltp = 110; s = paper.place(dict(symbol="ABC", side="SELL", type="MARKET", qty=10)); snap = paper.snapshot()
    assert s["pnl"] == pytest.approx(snap["pnl"], abs=.02) and not snap["holdings"] and not world.sent
def test_paper_limits_and_stop(world):
    assert buy(type="LIMIT", price=95)["status"] == "PENDING"; world.ltp = 94; paper.match()
    assert paper.holding("ABC")["qty"] == 10
    s = paper.place(dict(symbol="ABC", side="SELL", type="SL", trigger=90, qty=10)); assert s["status"] == "PENDING"
    with pytest.raises(AppError): paper.place(dict(symbol="ABC", side="SELL", type="MARKET", qty=1))        # shares already reserved
    world.ltp = 89; paper.match(); assert core.rows("SELECT status FROM paper_orders WHERE id=?", s["id"])[0]["status"] == "FILLED"
def test_paper_closed_market_holiday_expiry(world, monkeypatch):
    Clock.t = OPEN.replace(hour=20); assert buy()["status"] == "PENDING"
    Clock.t = OPEN + dt.timedelta(1); real = world.get_quote
    world.get_quote = lambda **k: real(**k) | dict(last_trade_time=int(OPEN.timestamp() * 1000)); paper.match(); assert not paper.holding("ABC")      # holiday: old price
    world.get_quote = real; paper.match(); assert paper.holding("ABC")
    o = buy(type="LIMIT", price=50); Clock.t = Clock.t.replace(hour=16); paper.match(); assert core.rows("SELECT status FROM paper_orders WHERE id=?", o["id"])[0]["status"] == "EXPIRED"
def test_paper_rejects_bad(world):
    for bad in (dict(qty=0), dict(qty=1.5), dict(qty="x"), dict(qty="nan"), dict(qty=999999), dict(type="LIMIT", price="nan"), dict(symbol="ZZZ"), dict(type="SL", trigger=90)):
        with pytest.raises(AppError): buy(**bad)

# ---- live ----
ORDER = dict(symbol="ABC", side="BUY", type="LIMIT", qty=10, price=100)
def go(monkeypatch): monkeypatch.setenv("LIVE_TRADING", "on"); live.arm("asli paisa")
def test_live_locked(world, monkeypatch):
    with pytest.raises(AppError): live.arm("ASLI PAISA")
    monkeypatch.setenv("LIVE_TRADING", "on")
    for f in (lambda: live.preview(ORDER), lambda: live.arm("yes"), lambda: live.place("x")):
        with pytest.raises(AppError): f()
    assert not world.sent
def test_live_once(world, monkeypatch):
    go(monkeypatch); p = live.preview(ORDER); assert not world.sent
    assert live.place(p["token"])["status"] == "ACKED" and len(world.sent) == 1; k = world.sent[0]
    assert (k["product"], k["segment"], k["order_type"], k["quantity"], k["price"]) == ("CNC", "CASH", "LIMIT", 10, 100) and 8 <= len(k["order_reference_id"]) <= 20
    with pytest.raises(AppError): live.place(p["token"])
    p = live.preview(ORDER); live.disarm()
    with pytest.raises(AppError): live.place(p["token"])
    assert len(world.sent) == 1
def test_live_checks(world, monkeypatch):
    go(monkeypatch)
    for bad in (dict(type="MARKET"), dict(qty=60), dict(price=104), dict(price=100.03), dict(side="SELL", qty=6), dict(side="SELL", price=95), dict(type="SL", trigger=99, price=99), dict(side="SELL", type="SL", qty=5, trigger=95, price=96)):
        with pytest.raises(AppError): live.preview(ORDER | bad)
    assert live.preview(dict(symbol="ABC", side="SELL", type="SL", qty=5, trigger=95, price=94.5))["warnings"]
def test_live_daily_limit_across_previews(world, monkeypatch):
    go(monkeypatch); a, b = live.preview(ORDER | dict(qty=48)), live.preview(ORDER | dict(qty=48)); live.place(a["token"])
    with pytest.raises(AppError): live.place(b["token"])
    assert len(world.sent) == 1
def test_live_timeout_is_unknown_never_resent(world, monkeypatch):
    from growwapi.groww.exceptions import GrowwAPITimeoutException, GrowwAPIException, GrowwAPIAuthorisationException
    go(monkeypatch)
    for e, want in ((GrowwAPITimeoutException(), "UNKNOWN"), (GrowwAPIException(code="GA000", msg="x"), "UNKNOWN"), (ValueError("bad json"), "UNKNOWN")):
        core.run("DELETE FROM live_log"); world.fail = e; n = len(world.sent); r = live.place(live.preview(ORDER)["token"])
        assert r["status"] == want and len(world.sent) == n + 1 and live.used()["count"] == 1
    world.found = dict(groww_order_id="G9", order_status="ACKED"); assert live.place(live.preview(ORDER)["token"])["id"] == "G9"
    core.run("DELETE FROM live_log"); world.fail = GrowwAPIAuthorisationException()
    with pytest.raises(AppError, match="static IP"): live.place(live.preview(ORDER)["token"])
    assert live.used()["count"] == 0
def test_real_sdk_accepts_our_arguments(world, monkeypatch):
    """Bind every call we make to the installed growwapi signatures."""
    import inspect; from growwapi import GrowwAPI
    go(monkeypatch); live.place(live.preview(ORDER)["token"]); inspect.signature(GrowwAPI.place_order).bind(None, **world.sent[0])
    for fn, kw in (("get_quote", dict(exchange="", segment="", trading_symbol="")), ("get_ltp", dict(segment="", exchange_trading_symbols=())), ("get_order_list", dict(segment="", page=0)), ("get_positions_for_user", dict(segment="")),
                   ("get_historical_candles", dict(exchange="", segment="", groww_symbol="", start_time="", end_time="", candle_interval="")), ("get_order_status_by_reference", dict(segment="", order_reference_id="")), ("cancel_order", dict(groww_order_id="", segment=""))):
        inspect.signature(getattr(GrowwAPI, fn)).bind(None, timeout=1, **kw)

def test_history_chunks(world):
    calls = []
    def h(**k): calls.append(k); return dict(candles=[[k["start_time"], 1, 2, 1, 2, 5, None]])
    world.get_historical_candles = h; out = market.Groww.daily(market.GROWW, "ABC", "2024-01-01", "2025-12-31")
    assert len(calls) == 5 and len(out) == 5 and all((dt.date.fromisoformat(k["end_time"][:10]) - dt.date.fromisoformat(k["start_time"][:10])).days < 180 for k in calls)

def test_http_guard(world):
    from fastapi.testclient import TestClient; import app
    c = TestClient(app.app, base_url="http://127.0.0.1:8321"); ok = {"X-Dash": "1"}
    assert c.get("/api/status", headers=ok).status_code == 200 and c.get("/api/status").status_code == 403
    assert c.post("/api/live/arm", json={}, headers=ok | {"Origin": "https://evil.example"}).status_code == 403
    assert c.get("/api/status", headers=ok | {"Host": "evil.example"}).status_code == 403

# ---- hosted login ----
def test_public_mode_needs_valid_token(world, monkeypatch):
    import jwt, access, app; from cryptography.hazmat.primitives.asymmetric import rsa; from fastapi.testclient import TestClient
    key, other = (rsa.generate_private_key(65537, 2048) for _ in range(2)); T = "https://me.cloudflareaccess.com"
    c = TestClient(app.app, base_url="https://trade.example.com"); monkeypatch.setenv("PUBLIC_HOST", "trade.example.com")
    with pytest.raises(SystemExit): access.check_config()
    for k, v in dict(CF_ACCESS_TEAM="me.cloudflareaccess.com", CF_ACCESS_AUD="aud1", CF_ACCESS_EMAIL="me@example.com").items(): monkeypatch.setenv(k, v)
    access.check_config(); monkeypatch.setattr(access, "signing_key", lambda t: key.public_key()); n = int(time.time())
    def get(k=key, path="/api/status", **o):
        t = jwt.encode(dict(aud=["aud1"], iss=T, email="me@example.com", iat=n, exp=n + 60) | o, k, "RS256"); return c.get(path, headers={"X-Dash": "1", "Cf-Access-Jwt-Assertion": t}).status_code
    assert get() == 200 and get(path="/") == 200
    assert {get(other), get(aud=["x"]), get(iss="https://evil.cloudflareaccess.com"), get(email="you@example.com"), get(exp=n - 5)} == {403}
    for path in ("/", "/static/app.js", "/api/status"): assert c.get(path, headers={"X-Dash": "1"}).status_code == 403
    assert c.get("/api/status", headers={"X-Dash": "1", "Host": "127.0.0.1:8321"}).status_code == 403 and c.get("/healthz").json() == {"ok": True}

def test_refused_data_is_an_error_not_a_guess(world, monkeypatch):
    from growwapi.groww.exceptions import GrowwAPIException
    n = []
    def no(**k): n.append(1); raise GrowwAPIException(code="403", msg="Access forbidden for this request.")
    world.get_quote = world.get_historical_candles = no
    for _ in range(3):
        with pytest.raises(market.DataBlocked): market.guarded("quote", market.GROWW.quote, "ABC")
    assert len(n) == 1 and market.blocked() and not market.blocked("daily")          # does not hammer Groww
    with pytest.raises(market.DataBlocked): market.daily("ABC", "2024-01-01", "2024-02-01")
    assert not any("yahoo" in f.read_text("utf8").lower() or "yfinance" in f.read_text("utf8") for f in core.ROOT.glob("*.py"))

# ---- journal ----
def test_journal_paper_trip_matches_paper_pnl(world):
    buy(why="breakout"); world.ltp = 105; buy(qty=5); world.ltp = 110
    a = paper.place(dict(symbol="ABC", side="SELL", type="MARKET", qty=6)); t, = journal.trips(); assert not t["closed"] and t["open_qty"] == 9
    b = paper.place(dict(symbol="ABC", side="SELL", type="MARKET", qty=9)); t, = journal.trips()
    assert t["closed"] and t["pnl"] == pytest.approx(a["pnl"] + b["pnl"], abs=.02) and t["reason"] == "breakout" and t["qty"] == 15
    journal.save(dict(key=t["key"], stop=95, target=120, setup="Breakout", mistakes=["Jaldi becha", "bogus"], learning="x", rating=9)); t, = journal.trips()
    assert t["r"] == pytest.approx(t["pnl"] / ((t["entry"] - 95) * 15), abs=.01) and t["mistakes"] == ["Jaldi becha"] and t["rating"] == 5
    with pytest.raises(AppError): journal.save(dict(key=t["key"], stop=500))
    buy(); assert len(journal.trips()) == 2; paper.reset(); buy(); t, = journal.trips(); assert t["learning"] == "" and t["setup"] == ""
def test_journal_manual(world):
    k = journal.add_manual(dict(symbol="abc", qty=10, buy_price=100, buy_date="2026-12-01")); k2 = journal.add_manual(dict(symbol="ABC", qty=1, buy_price=50, buy_date="2026-12-02", sell_price=40, sell_date="2026-12-02"))
    with pytest.raises(AppError): journal.close_manual(dict(key=k, price=110, date="2026-11-01"))
    journal.close_manual(dict(key=k, price=110, date="2026-12-10")); T = {t["key"]: t for t in journal.trips()}
    assert T[k]["pnl"] == pytest.approx(100 - charges("BUY", 1000)["total"] - charges("SELL", 1100)["total"], abs=.01) and T[k]["days"] == 9 and T[k2]["pnl"] < 0
    v = journal.view("manual"); assert v["days"]["2026-12-10"]["n"] == 1 and v["stats"]["closed"] == 2 and journal.view("paper")["stats"]["closed"] == 0
    for f in (journal.close_manual, journal.delete_manual):
        with pytest.raises(AppError): f(dict(key="live|ABC|G1", price=1, date="2026-12-10"))
    journal.delete_manual(dict(key=k)); assert len(journal.trips()) == 1
def test_journal_groww_sync(world):
    o = dict(groww_order_id="G1", trading_symbol="ABC", transaction_type="BUY", product="CNC", filled_quantity=4, average_fill_price=100, exchange_time="2026-12-23T10:00:00", order_status="EXECUTED")
    L = [o, o | dict(groww_order_id="G2", filled_quantity=0), o | dict(groww_order_id="G3", product="MIS")]; world.get_order_list = lambda **k: dict(order_list=L)
    assert journal.sync() == 1; L[0] = o | dict(filled_quantity=10); journal.sync(); t, = journal.trips(); assert t["qty"] == 10
    L.append(o | dict(groww_order_id="G4", transaction_type="SELL", filled_quantity=10, average_fill_price=120, exchange_time="2026-12-23T11:00:00")); journal.sync(); t, = journal.trips(); assert t["closed"] and t["pnl"] > 0
    L.append(o | dict(groww_order_id="G5", trading_symbol="OLD", transaction_type="SELL")); journal.sync(); t = [t for t in journal.trips() if t["symbol"] == "OLD"][0]; assert t["orphan"] and t["pnl"] is None and not world.sent

# ---- paper start amount ----
def test_paper_start_amount(world):
    paper.reset(25000); p = paper.snapshot(); assert (p["start"], p["cash"], p["total"], p["pnl"], p["pct"]) == (25000, 25000, 25000, 0, 0)
    with pytest.raises(AppError): paper.place(dict(symbol="ABC", side="BUY", type="MARKET", qty=300))      # 30,000 > 25,000
    paper.place(dict(symbol="ABC", side="BUY", type="MARKET", qty=10)); paper.reset(); assert paper.cash() == 25000 and not paper.snapshot()["orders"]
    assert metrics.open_pnl("paper")["start"] == 25000 and metrics.open_pnl("manual")["start"] is None
    for bad in (0, -5, 999, 2e8, "x", "nan"):
        with pytest.raises(AppError): paper.reset(bad)
    assert paper.begin() == 25000


def test_old_account_migration(world):
    def old(): core.run("DELETE FROM kv WHERE k='paper_start'"); core.kv_set("paper_cash", 1000000.0)
    paper.reset(); old(); paper.snapshot(); paper.setup(); assert paper.begin() == paper.cash() == 25000 and not core.rows("SELECT * FROM paper_equity")
    paper.reset(1000000); paper.place(dict(symbol="ABC", side="BUY", type="MARKET", qty=10)); c = paper.cash()
    core.run("DELETE FROM kv WHERE k='paper_start'"); paper.setup(); assert paper.begin() == 1000000 and paper.cash() == c
