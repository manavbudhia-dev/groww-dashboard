"""Candle history: chunks, gaps, bonus adjustment, impossible candles. Groww is faked; no network."""
import datetime as dt
import pytest
from test_all import world, Clock, API      # noqa: F401  (sets the test data folder; world is the shared fixture)
import backtest as bt, core, corporate_actions as corp, history, market, nse_calendar as cal
from core import AppError, IST

D = dt.date


class Feed:
    """Both Groww endpoints. rows: true raw candles. split: (ex-date, factor) that the older endpoint has already adjusted for."""
    def __init__(s, days, price=100.0):
        s.rows = {d: [price + i % 7, price + i % 7 + 2, price + i % 7 - 2, price + i % 7 + 1, 1000 + i] for i, d in enumerate(days)}
        s.split, s.null, s.new, s.old, s.calls, s.fail = None, set(), {}, {}, [], lambda src, a, b, n: False
    def candles(s, sym, src, a, b):
        s.calls.append((src, a, b))
        if s.fail(src, a, b, len(s.calls)): raise AppError("Groww: timeout")
        out = []
        for d in sorted(s.rows, reverse=True):      # wrong order on purpose: sorting is our job
            if not a.isoformat() <= d <= b.isoformat(): continue
            r = list(s.rows[d])
            if src == "candles":
                if d in s.null: r[0] = None
                r = s.new.get(d, r)
            else:
                if s.split and d < s.split[0]: r = [x / s.split[1] for x in r[:4]] + [r[4]]
                r = s.old.get(d, r)
            if r: out.append([d, *r])
        return out


@pytest.fixture
def feed(world, monkeypatch):
    for t in ("raw_candles", "candle_chunks", "candle_retries"): core.run(f"DELETE FROM {t}")
    monkeypatch.setattr(history.time, "sleep", lambda s: None); monkeypatch.setattr(core, "now", lambda: Clock.t)
    f = Feed(cal.trading_days(D(2023, 1, 2), D(2026, 12, 22))); monkeypatch.setattr(market.GROWW, "candles", f.candles); return f


def days(h): return [x[0] for x in h["candles"]]


# ---- chunks ----
def test_chunks_merge_sorted_unique_and_within_limits(feed):
    h = history.get("ABC", "2023-01-02", "2026-12-23")
    assert days(h) == cal.trading_days(D(2023, 1, 2), D(2026, 12, 22)) and not h["warnings"] and not h["report"]["missing"]
    limit = {"candles": 180, "range": 1080}
    assert all((b - a).days < limit[src] for src, a, b in feed.calls)
    for src in limit:      # no hole and no overlap between requests
        c = sorted((a, b) for s, a, b in feed.calls if s == src); assert len(c) > 1 and all(y[0] - x[1] == dt.timedelta(1) for x, y in zip(c, c[1:]))
    n = len(feed.calls); history.get("ABC", "2024-01-01", "2026-12-23"); assert len(feed.calls) == n      # any smaller range comes from the store


def test_failed_chunk_is_retried(feed):
    feed.fail = lambda src, a, b, n: n == 1
    h = history.get("ABC", "2025-01-01", "2026-12-23"); assert not h["warnings"] and h["report"]["last"] == "2026-12-22"


def test_failed_chunk_is_reported_and_never_cached_as_complete(feed):
    lo, hi = D(2025, 3, 1), D(2025, 9, 1); feed.fail = lambda src, a, b, n: a <= hi and b >= lo
    h = history.get("ABC", "2024-01-01", "2026-12-23"); assert h["report"]["missing"] and "Data adhoora hai" in h["warnings"][0] and any("abhi nahi aaya" in w for w in h["warnings"])
    feed.fail = lambda *a: False; core.run("DELETE FROM candle_retries")
    h = history.get("ABC", "2024-01-01", "2026-12-23"); assert not h["warnings"] and not h["report"]["missing"]


def test_cut_off_answer_is_asked_again(feed):
    real, cut = feed.candles, "2026-12-10"; market.GROWW.candles = lambda *a: [r for r in real(*a) if r[0] <= cut]
    assert history.get("ABC", "2026-01-01", "2026-12-23")["report"]["last"] == cut
    core.run("UPDATE candle_chunks SET asked=0"); market.GROWW.candles = real
    assert history.get("ABC", "2026-01-01", "2026-12-23")["report"]["last"] == "2026-12-22"


def test_all_failed_is_an_error(feed):
    feed.fail = lambda *a: True
    with pytest.raises(AppError, match="timeout"): history.get("ABC", "2025-01-01", "2026-12-23")


def test_today_only_after_close(feed):
    feed.rows["2026-12-23"] = [101, 103, 99, 102, 5]
    assert days(history.get("ABC", "2026-01-01", "2026-12-23"))[-1] == "2026-12-22"
    Clock.t = Clock.t.replace(hour=16, minute=1); core.run("UPDATE candle_chunks SET asked=0")
    assert days(history.get("ABC", "2026-01-01", "2026-12-23"))[-1] == "2026-12-23"


# ---- the real bug: Groww sends `open` as null ----
def test_null_open_does_not_drop_the_day(feed):
    feed.null = set(cal.trading_days(D(2025, 10, 30), D(2026, 12, 22)))
    h = history.get("ABC", "2025-01-01", "2026-12-23"); assert not h["report"]["missing"] and not h["warnings"]
    assert all(x[1] == feed.rows[x[0]][0] for x in h["candles"])                     # the real open, from the other endpoint


def test_open_that_is_only_yesterdays_close_is_not_used(feed):
    feed.new["2025-05-13"] = [180.0, 180.0, 99.0, feed.rows["2025-05-13"][3], 9]
    x = {c[0]: c for c in history.get("ABC", "2025-01-01", "2026-12-23")["candles"]}["2025-05-13"]; assert x[1:5] == feed.rows["2025-05-13"][:4]


def test_without_second_endpoint_nothing_is_invented(feed):
    feed.null = {"2026-11-25", "2026-11-26"}; feed.fail = lambda src, a, b, n: src == "range"
    h = history.get("ABC", "2025-01-01", "2026-12-23"); assert not feed.null & set(days(h))
    assert "25 Nov 2026 se 26 Nov 2026" in h["warnings"][0] and any("doosri jaanch" in w for w in h["warnings"])


# ---- gaps ----
def test_gap_is_reported_but_holiday_is_not(feed):
    for d in ("2026-10-05", "2026-10-06", "2026-10-13"): del feed.rows[d]
    h = history.get("ABC", "2026-01-01", "2026-12-23"); assert h["report"]["missing"] == ["2026-10-05", "2026-10-06", "2026-10-13"]
    assert "3 trading din" in h["warnings"][0] and "5 Oct 2026 se 6 Oct 2026, 13 Oct 2026" in h["warnings"][0]
    n = len(feed.calls); history.get("ABC", "2026-01-01", "2026-12-23"); assert len(feed.calls) == n      # not asked again on every page load


def test_calendar():
    t = cal.trading_days(D(2026, 1, 1), D(2026, 12, 31))
    assert "2026-12-25" not in t and "2026-10-20" not in t and "2026-01-15" not in t and "2026-10-04" not in t      # holidays, a Sunday
    assert "2026-11-08" in t and "2026-02-01" in t and "2025-10-21" in cal.trading_days(D(2025, 10, 20), D(2025, 10, 22))      # Muhurat and Budget sessions
    for y, s in cal.HOLIDAYS.items(): assert all(D(y, int(d[:2]), int(d[2:])).weekday() < 5 for d in s.split())
    assert cal.trading_days(D(2035, 1, 1), D(2035, 2, 1)) == []


def test_share_listed_later_has_no_gap(feed):
    feed.rows = {d: r for d, r in feed.rows.items() if d >= "2026-06-01"}; h = history.get("ABC", "2025-01-01", "2026-12-23")
    assert h["report"]["first"] == "2026-06-01" and not h["report"]["missing"]


# ---- bonus ----
BONUS = dict(symbol="ABC", ex="2024-10-28", kind="bonus", ratio="1:1", factor=2.0, source="test")
def halve(feed, ex="2024-10-28"):
    for d, r in feed.rows.items():
        if d >= ex: feed.rows[d] = [x / 2 for x in r[:4]] + [r[4]]


@pytest.mark.parametrize("already", [True, False])
def test_bonus_adjusted_once(feed, monkeypatch, already):
    halve(feed); monkeypatch.setattr(corp, "ACTIONS", [BONUS]); feed.split = ("2024-10-28", 2) if already else None
    h = history.get("ABC", "2024-01-01", "2026-12-23"); adj, raw = {x[0]: x for x in h["candles"]}, {x[0]: x for x in h["raw"]}; b, e = "2024-10-25", "2024-10-28"
    assert raw[b][1:5] == feed.rows[b][:4] and adj[b][1:5] == [x / 2 for x in feed.rows[b][:4]] and adj[b][5] == 2 * feed.rows[b][4]
    assert adj[e][1:6] == raw[e][1:6] == feed.rows[e] and [x["ex"] for x in h["report"]["adjusted"]] == [e] and not h["warnings"]
    i = [x[0] for x in h["candles"]].index(e); assert abs(h["candles"][i][1] / h["candles"][i - 1][4] - 1) < 0.1
    assert core.rows("SELECT c FROM raw_candles WHERE symbol='ABC' AND src='candles' AND day=?", b)[0]["c"] == feed.rows[b][3]      # stored raw stays raw


def test_bonus_makes_buy_and_hold_flat_not_half(feed, monkeypatch):
    halve(feed); run = lambda: (lambda c: bt.benchmark(c, 1, 100000, 0)[-1])(history.get("ABC", "2024-01-01", "2026-12-23")["candles"])
    assert run() < 60000; monkeypatch.setattr(corp, "ACTIONS", [BONUS]); assert 90000 < run() < 110000


def test_no_double_adjustment_when_groww_changes(feed, monkeypatch):
    monkeypatch.setattr(corp, "ACTIONS", [BONUS])      # listed bonus, but both endpoints already smooth
    h = history.get("ABC", "2024-01-01", "2026-12-23"); assert h["candles"] == h["raw"] and any("adjust nahi kiya" in w for w in h["warnings"])


def test_unlisted_drop_is_warned_not_adjusted(feed):
    halve(feed); h = history.get("ABC", "2024-01-01", "2026-12-23"); assert h["candles"] == h["raw"] and any("28 Oct 2024" in w and "list me nahi" in w for w in h["warnings"])


def test_table_entries_are_complete():
    for a in corp.ACTIONS: assert a["source"].startswith("https://") and D.fromisoformat(a["ex"]) and (a["factor"] is None or a["factor"] > 1)


# ---- impossible candles ----
def test_bad_high_repaired_from_other_endpoint(feed):
    d = "2025-05-12"; feed.new[d] = [100, 142450.0, 98, feed.rows[d][3], 5]; h = history.get("ABC", "2025-01-01", "2026-12-23")
    assert {x[0]: x for x in h["candles"]}[d][2] == feed.rows[d][1] and any("12 May 2025" in w and "142450" in w for w in h["warnings"])
    assert [f["kind"] for f in h["report"]["flagged"]] == ["repaired"] and sum(a == b == D(2025, 5, 12) for _, a, b in feed.calls) == 2      # asked once more


def test_bad_in_both_is_removed_and_refetch_can_heal(feed):
    d = "2025-05-12"; bad = [100, 142450.0, 98, feed.rows[d][3], 5]; feed.new[d] = feed.old[d] = bad; h = history.get("ABC", "2025-01-01", "2026-12-23")
    assert d not in days(h) and any("hata di" in w for w in h["warnings"]) and max(x[2] for x in h["candles"]) < 200
    feed.new.clear(); feed.old.clear(); core.run("DELETE FROM candle_retries"); h = history.get("ABC", "2025-01-01", "2026-12-23"); assert d in days(h) and not h["warnings"]


@pytest.mark.parametrize("move", [0.6, 1.45, 1.7])
def test_genuine_large_move_stays(feed, move):
    """A crash or a jump that the close and the next days confirm is real, however large."""
    d = "2025-05-12"
    for x, r in feed.rows.items():
        if x >= d: feed.rows[x] = [v * move for v in r[:4]] + [r[4]]
    feed.rows[d][0] = 100.0; feed.rows[d][1] = max(feed.rows[d][:4]) + 1; feed.rows[d][2] = min(feed.rows[d][:4]) - 1      # opens at the old price, moves during the day
    h = history.get("ABC", "2025-01-01", "2026-12-23"); assert {x[0]: x for x in h["candles"]}[d][1:5] == [round(v, 2) for v in feed.rows[d][:4]] and not h["report"]["flagged"] and h["candles"] == h["raw"]


def test_one_day_spike_that_reverses_stays(feed):
    d = "2025-05-12"; feed.rows[d][1] = 160.0; h = history.get("ABC", "2025-01-01", "2026-12-23"); assert {x[0]: x for x in h["candles"]}[d][2] == 160.0 and not h["warnings"]


def test_impossible_rules():
    f = history.impossible
    assert not f([100, 110, 90, 105], 100, 104) and f([100, 1000, 90, 105], 100, 104) and f([100, 110, 9, 105], 100, 104) and f([100, 104, 90, 105]) and f([0, 1, 0, 1]) and f([100, 1100, 90, 1050], 100, 104)
    assert not f([2687, 2688.7, 2644, 2655.7], 2680, 1334.35) and not f([1337, 1353, 1322.1, 1334.35], 2655.7, 1340)      # real days around Reliance's bonus


# ---- pages ----
def test_backtest_and_chart_get_clean_data_and_warnings(feed, monkeypatch):
    from fastapi.testclient import TestClient; import app
    halve(feed); monkeypatch.setattr(corp, "ACTIONS", [BONUS]); del feed.rows["2026-10-05"]; c = TestClient(app.app, base_url="http://127.0.0.1:8321"); H = {"X-Dash": "1"}
    r = c.get("/api/candles?symbol=ABC", headers=H).json(); assert "5 Oct 2026" in r["warnings"][0] and len(r["candles"]) > 200
    r = c.post("/api/backtest", headers=H, json=dict(symbol="ABC", strategy="sma", params={}, start="2024-02-01", end="2026-12-23", capital=25000)).json()
    assert "5 Oct 2026" in r["warnings"][0] and abs(r["bench"]["ret"]) < 15 and max(x[2] for x in r["candles"]) < 60


def test_warm_up_uses_adjusted_prices(feed, monkeypatch):
    halve(feed); monkeypatch.setattr(corp, "ACTIONS", [BONUS]); h = history.get("ABC", "2023-09-05", "2026-12-23"); s = [x for x in bt.sma([x[4] for x in h["candles"]], 50) if x]; assert max(s) < 60


def test_demerger_is_only_reported(feed, monkeypatch):
    monkeypatch.setattr(corp, "ACTIONS", [dict(BONUS, kind="demerger", ratio="XYZ", factor=None)]); g = lambda **k: history.get("ABC", "2024-01-01", "2026-12-23", **k)
    assert g()["candles"] == g()["raw"] and "demerger" in g()["warnings"][0] and not g(test_from="2024-11-01")["warnings"]
