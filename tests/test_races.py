"""Regressions for bugs found in the Dec 2026 review: each failed before its fix."""
import threading, time as rt
from test_all import *          # fixtures and fakes

def auth_error():
    from growwapi.groww.exceptions import GrowwAPIAuthenticationException
    return GrowwAPIAuthenticationException()

@pytest.fixture
def login(monkeypatch):
    import growwapi, types
    n = []
    class S:
        bad = False; token_ok = True
        def __init__(s, tok): s.tok = tok
        @staticmethod
        def get_access_token(**k): n.append(1); rt.sleep(.05); return len(n) if not S.bad else (_ for _ in ()).throw(auth_error())
        def get_holdings_for_user(s, **k):
            if s.tok == 0 or not S.token_ok: rt.sleep(.05); raise auth_error()
            return {}
    monkeypatch.setattr(growwapi, "GrowwAPI", S); g = market.Groww(); monkeypatch.setenv("GROWW_TOTP_SECRET", "JBSWY3DPEHPK3PXP"); return g, S, n

def swallow(f):
    try: f()
    except AppError: pass

def test_expired_token_logs_in_once_for_many_threads(login):
    g, S, n = login; g.api = S(0); ok = []; T = [threading.Thread(target=swallow, args=(lambda: ok.append(g.read("get_holdings_for_user")),)) for _ in range(8)]
    [t.start() for t in T]; [t.join() for t in T]; assert len(n) == 1 and len(ok) == 8

def test_bad_login_backs_off(login, monkeypatch):
    """Groww allows 150 logins a day; polling with a bad key must not burn through them."""
    g, S, n = login; S.bad = True; clock = [1e9]; monkeypatch.setattr(market.time, "time", lambda: clock[0])
    for _ in range(24 * 60 * 12): clock[0] += 5; swallow(lambda: g.read("get_holdings_for_user"))
    assert len(n) < 100

def test_token_that_keeps_failing_does_not_relogin_every_call(login, monkeypatch):
    g, S, n = login; S.token_ok = False; clock = [1e9]; monkeypatch.setattr(market.time, "time", lambda: clock[0])
    for _ in range(24 * 60 * 12): clock[0] += 5; swallow(lambda: g.read("get_holdings_for_user"))
    assert len(n) < 100

def test_two_sell_previews_cannot_oversell(world, monkeypatch):
    go(monkeypatch); s = dict(symbol="ABC", side="SELL", type="LIMIT", qty=5, price=100); a, b = live.preview(s), live.preview(s)
    for t in (a, b): swallow(lambda: live.place(t["token"]))
    assert len(world.sent) == 1
    with pytest.raises(AppError): live.preview(s)              # sent, but not yet in Groww's order list
def test_open_sell_order_reduces_what_can_be_sold(world, monkeypatch):
    go(monkeypatch); world.get_order_list = lambda **k: dict(order_list=[dict(groww_order_id="Z", trading_symbol="ABC", transaction_type="SELL", order_status="TRIGGER_PENDING", quantity=5, filled_quantity=0, product="CNC")])
    with pytest.raises(AppError): live.preview(dict(symbol="ABC", side="SELL", type="LIMIT", qty=5, price=100))
def test_short_first_page_does_not_hide_orders(world):
    world.get_order_list = lambda page=0, **k: dict(order_list=[dict(groww_order_id=f"{page}-{i}") for i in range(10)] if page < 3 else []); assert len(live.all_orders()) == 30
def test_unknown_order_is_resolved_later(world, monkeypatch):
    go(monkeypatch); world.fail = ValueError("x"); r = live.place(live.preview(ORDER)["token"]); assert r["status"] == "UNKNOWN"
    world.get_order_list = lambda page=0, **k: dict(order_list=[dict(groww_order_id="G7", trading_symbol="ABC", order_reference_id=r["ref"], order_status="REJECTED")] if not page else [])
    live.account(); assert core.rows("SELECT status, groww_id FROM live_log")[0] == dict(status="REJECTED", groww_id="G7")
def test_reply_without_id_is_not_success(world, monkeypatch):
    go(monkeypatch); world.place_order = lambda **k: None; assert live.place(live.preview(ORDER)["token"])["status"] == "UNKNOWN"

def test_reset_during_fill_cannot_touch_new_order(world):
    old = buy(type="LIMIT", price=50); paper.reset(); new = buy(type="LIMIT", price=60); assert new["id"] != old["id"]
    paper.fill(old, 50); assert core.rows("SELECT status FROM paper_orders")[0]["status"] == "PENDING"
def test_snapshot_is_consistent_while_an_order_fills(world, monkeypatch):
    buy(); q = market.quote; did = []
    def slow(s, max_age=None):
        if not did: did.append(1); paper.fill(core.rows("SELECT * FROM paper_orders WHERE status='PENDING'")[0], 100)
        return q(s)
    Clock.t = OPEN.replace(hour=20); paper.place(dict(symbol="ABC", side="SELL", type="MARKET", qty=10)); monkeypatch.setattr(market, "quote", slow); assert paper.snapshot()["total"] < 1000100
def test_one_bad_quote_does_not_stop_other_orders(world, monkeypatch):
    market.INSTR.by_symbol["XYZ"] = market.INSTR.by_symbol["ABC"] | dict(symbol="XYZ"); Clock.t = OPEN.replace(hour=8); buy(symbol="XYZ"); buy(); q = market.quote; Clock.t = OPEN
    monkeypatch.setattr(market, "quote", lambda s, max_age=None: q(s) if s == "ABC" else None["x"]); paper.match(); assert paper.holding("ABC")
def test_pending_orders_capped(world):
    for i in range(10): buy(type="LIMIT", price=50, qty=1)
    with pytest.raises(AppError): buy(type="LIMIT", price=50, qty=1)

def test_odd_groww_time_does_not_break_journal(world):
    b = dict(trading_symbol="ABC", transaction_type="BUY", product="CNC", filled_quantity=1, average_fill_price=9)
    world.get_order_list = lambda page=0, **k: dict(order_list=[b | dict(groww_order_id="A", exchange_time=1766460000000), b | dict(groww_order_id="B", exchange_time="soon"), dict(groww_order_id="C", transaction_type="BUY", product="CNC", filled_quantity=1, average_fill_price=9)] if not page else [])
    journal.sync(); assert journal.view()["trips"][0]["qty"] == 2
def test_notes_survive_an_earlier_fill_arriving_late(world):
    o = dict(trading_symbol="ABC", transaction_type="BUY", product="CNC", filled_quantity=1, average_fill_price=9); L = [o | dict(groww_order_id="B", exchange_time="2026-12-23T11:00:00")]
    world.get_order_list = lambda page=0, **k: dict(order_list=L if not page else []); journal.sync(); journal.save(dict(key=journal.trips()[0]["key"], learning="yaad rakho"))
    L.append(o | dict(groww_order_id="A", exchange_time="2026-12-23T10:00:00")); journal.sync(); t, = journal.trips(); assert t["learning"] == "yaad rakho"
    journal.save(dict(key=t["key"], learning="naya")); assert journal.trips()[0]["learning"] == "naya"
def test_fill_time_is_when_it_filled(world):
    o = buy(type="LIMIT", price=50); Clock.t = OPEN + dt.timedelta(minutes=5); paper.fill(o, 50); assert core.rows("SELECT filled FROM paper_orders")[0]["filled"].startswith("2026-12-23T11:05")

def test_share_list_refreshes_and_failure_does_not_hang(monkeypatch, tmp_path):
    I = market.Instruments(); monkeypatch.setattr(market, "DATA", tmp_path); n = []
    def boom(*a, **k): n.append(1); raise OSError()
    monkeypatch.setattr(market.requests, "get", boom)
    for _ in range(5): I.search("a")
    assert len(n) == 1
    n.clear(); I = market.Instruments(); (tmp_path / "instruments.json").write_text('{"A":{"symbol":"A","name":"A"}}'); I.load(); clock = rt.time() + 86400 * 3; monkeypatch.setattr(market.time, "time", lambda: clock); I.load(); rt.sleep(.2); assert n and I.by_symbol

def test_parallel_paper_sells_cannot_oversell(world):
    buy(); T = [threading.Thread(target=swallow, args=(lambda: paper.place(dict(symbol="ABC", side="SELL", type="MARKET", qty=10)),)) for _ in range(12)]
    [t.start() for t in T]; [t.join() for t in T]; assert len(core.rows("SELECT * FROM paper_orders WHERE side='SELL'")) == 1 and not paper.holding("ABC")
def test_parallel_confirm_sends_once(world, monkeypatch):
    go(monkeypatch); p = live.preview(ORDER); T = [threading.Thread(target=swallow, args=(lambda: live.place(p["token"]),)) for _ in range(12)]
    [t.start() for t in T]; [t.join() for t in T]; assert len(world.sent) == 1
