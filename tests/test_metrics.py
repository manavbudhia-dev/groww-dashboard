from test_all import *
import metrics
def man(q, b, bd, s=None, sd=None, sym="ABC"): return journal.add_manual(dict(symbol=sym, qty=q, buy_price=b, buy_date=bd, sell_price=s, sell_date=sd))

def test_net_is_gross_minus_charges_by_hand(world):
    man(10, 100, "2026-12-01", 120, "2026-12-10"); m = metrics.view("manual", "all"); ch = charges("BUY", 1000)["total"] + charges("SELL", 1200)["total"]
    assert (m["gross"], m["charges"], m["net"]) == (200, round(ch, 2), round(200 - ch, 2)) and m["wins"] == 1 and m["profit_factor"] is None
def test_paper_net_plus_open_equals_account(world):
    buy(qty=100); world.ltp = 108; buy(qty=50); world.ltp = 112; paper.place(dict(symbol="ABC", side="SELL", type="MARKET", qty=70)); world.ltp = 95
    m, o, s = metrics.view("paper", "all"), metrics.open_pnl("paper"), paper.snapshot(); assert m["net"] + o["pnl"] == pytest.approx(s["pnl"], abs=.03) and m["sales"] == 1 and m["trades"] == 0 and m["open"] == 1
    paper.place(dict(symbol="ABC", side="SELL", type="MARKET", qty=80)); m = metrics.view("paper", "all")
    assert m["net"] == pytest.approx(paper.snapshot()["pnl"], abs=.03) and m["charges"] == pytest.approx(paper.snapshot()["stats"]["charges"], abs=.03) and m["trades"] == 1 and metrics.open_pnl("paper")["pnl"] == 0
def test_stats_periods_and_separation(world):
    man(10, 100, "2026-01-05", 90, "2026-01-10"); man(10, 100, "2026-12-01", 130, "2026-12-05"); man(10, 100, "2026-12-01", 80, "2026-12-20"); man(10, 100, "2026-12-01", 140, "2026-12-23")
    n = {p: metrics.view("manual", p)["trades"] for p in ("today", "7", "30", "fy", "all")}; assert n == {"today": 1, "7": 2, "30": 3, "fy": 3, "all": 4}
    m = metrics.view("manual", "all"); assert m["win_rate"] == 50 and m["streak"] == dict(now=1, win=1, loss=1) and m["best"]["closed"][:10] == "2026-12-23" and m["worst"]["closed"][:10] == "2026-12-20"
    assert m["profit"] - m["loss"] == pytest.approx(m["net"], abs=.02) and sum(x["net"] for x in m["months"]) == pytest.approx(m["net"], abs=.05) and m["curve"][-1][1] == pytest.approx(m["net"], abs=.05) and m["expectancy"] == pytest.approx(m["net"] / 4, abs=.01)
    assert metrics.view("paper", "all")["net"] == 0 and metrics.view("live", "all")["trades"] == 0
    for a in (("all", "all"), ("paper", "x")):
        with pytest.raises(AppError): metrics.view(*a)
def test_drawdown_and_streaks(): assert metrics.drawdown([100, -30, -50, 20, 200, -10]) == -80 and metrics.drawdown([-40, 10]) == -40 and metrics.streaks([1, 1, 0, 0, 0, 1]) == dict(now=1, win=2, loss=3)
def test_unknown_buy_and_missing_price_are_not_guessed(world):
    core.run("INSERT INTO journal_fills VALUES('Z','live','OLD','OLD','SELL',5,100,'2026-12-20T10:00:00+05:30')"); m = metrics.view("live", "all"); assert m["net"] == 0 and m["unknown"] == 1 and m["trades"] == 0
    man(1, 10, "2026-12-01"); world.ltp = 0; o = metrics.open_pnl("manual"); assert o["pnl"] is None and o["missing"] == ["ABC"]
def test_same_day_trades_give_the_same_numbers_every_time(world):
    seen = set()
    for _ in range(12):
        core.run("DELETE FROM journal_fills"); man(10, 100, "2026-12-01", 150, "2026-12-10"); man(10, 100, "2026-12-01", 110, "2026-12-14"); man(10, 100, "2026-12-01", 60, "2026-12-14")
        m = metrics.view("manual", "all"); seen.add((m["drawdown"], m["streak"]["now"], m["streak"]["win"]))
    assert len(seen) == 1 and seen.pop()[1:] == (-1, 2)
