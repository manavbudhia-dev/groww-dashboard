"""NSE cash-market trading days. Used only to tell a holiday from a missing candle.

Weekday holidays are from NSE's yearly circulars (nsearchives.nseindia.com/content/circulars/): 2020 CMTR42877, 2021 CMTR46623,
2022 CMTR50560, 2023 CMTR54757, 2024 CMTR59722, 2025 CMTR65587, 2026 FAOP71777, 2027 CMTR78111. Days NSE closed later, by separate
notice, are marked "extra". Muhurat days that fall on a weekday are trading days, so they are not listed as holidays.
Every December: add next year's circular here. A year that is not listed is never used to claim that candles are missing.
"""
import datetime as dt

HOLIDAYS = {
    2020: "0221 0310 0402 0406 0410 0414 0501 0525 1002 1116 1130 1225",
    2021: "0126 0311 0329 0402 0414 0421 0513 0721 0819 0910 1015 1105 1119",
    2022: "0126 0301 0318 0414 0415 0503 0809 0815 0831 1005 1026 1108",
    2023: "0126 0307 0330 0404 0407 0414 0501 0629 0815 0919 1002 1024 1114 1127 1225",      # NSE moved Bakri Id from 28 to 29 Jun
    2024: "0122 0126 0308 0325 0329 0411 0417 0501 0520 0617 0717 0815 1002 1115 1120 1225",      # extra: 22 Jan, 20 May, 20 Nov
    2025: "0226 0314 0331 0410 0414 0418 0501 0815 0827 1002 1022 1105 1225",
    2026: "0115 0126 0303 0326 0331 0403 0414 0501 0528 0626 0914 1002 1020 1110 1124 1225",      # extra: 15 Jan
    2027: "0126 0310 0322 0326 0414 0415 0419 0517 0616",
}
# Saturday/Sunday sessions: Union Budget days, Muhurat trading and NSE's 2024 disaster-recovery drills
WEEKEND_SESSIONS = {"2020-02-01", "2020-11-14", "2023-11-12", "2024-01-20", "2024-03-02", "2024-05-18", "2025-02-01", "2026-02-01", "2026-11-08"}

_closed = {f"{y}-{d[:2]}-{d[2:]}" for y, s in HOLIDAYS.items() for d in s.split()}


def is_trading_day(d):
    s = d.isoformat()
    return s in WEEKEND_SESSIONS or (d.weekday() < 5 and s not in _closed)


def trading_days(a, b):
    """ISO dates of the sessions from a to b, both included. Years without a published holiday list are left out."""
    out = []
    while a <= b:
        if a.year in HOLIDAYS and is_trading_day(a): out.append(a.isoformat())
        a += dt.timedelta(1)
    return out


def known(d): return d.year in HOLIDAYS
