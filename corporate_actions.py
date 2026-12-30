"""Splits and bonuses used to back-adjust old prices, kept by hand. Nothing is adjusted unless it is listed here.

factor = shares held after / shares held before (1:1 bonus = 2, a Rs 10 to Rs 2 split = 5). ex = first day the share trades at the new price.
Every entry needs a source that states both the ratio and the ex-date. A demerger has no factor: its price is not adjusted, only reported.
"""
ACTIONS = [
    dict(symbol="RELIANCE", ex="2024-10-28", kind="bonus", ratio="1:1", factor=2.0, source="https://zerodha.com/z-connect/updates/reliance-industries-bonus-issue",
         filing="https://bseindia.com/xml-data/corpfiling/AttachLive/886692d7-f9f4-49a0-b3f5-a49beebe5c07.pdf"),
    dict(symbol="RELIANCE", ex="2023-07-20", kind="demerger", ratio="Jio Financial, 1 share har 1 par", factor=None,
         source="https://www.nseindia.com/static/resources/nse-corporate-adjustment-for-reliance-Industries-Ltd-in-nifty-indices"),
    dict(symbol="HDFCBANK", ex="2025-08-26", kind="bonus", ratio="1:1", factor=2.0, source="https://www.indiainfoline.com/company/hdfc-bank-ltd/corporate-action/bonus"),
    dict(symbol="ITC", ex="2025-01-06", kind="demerger", ratio="ITC Hotels, 1 share har 10 par", factor=None,
         source="https://www.businesstoday.in/markets/stocks/story/itc-hotels-demerger-stock-listing-date-share-price-calculation-fo-inclusion-more-459177-2025-01-01"),
]


def of(symbol): return sorted((a for a in ACTIONS if a["symbol"] == symbol), key=lambda a: a["ex"])
