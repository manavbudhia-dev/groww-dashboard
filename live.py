"""LIVE trading: real money through Groww. Manual, delivery (CNC), LIMIT and SL orders only.

Every order needs: LIVE_TRADING=on in .env -> arm for 15 min by typing a phrase -> preview (all checks) -> confirm a one-time token.
An order is sent at most once. It is never retried automatically, even after a timeout.
"""
import math, secrets, threading, time
import core, market
from core import AppError, charges, env, env_num, now, rows, run
from paper import price, whole

PHRASE, ARM_SECONDS, TOKEN_SECONDS = "ASLI PAISA", 900, 45
_armed_until, _tokens, _epoch, _tlock = 0.0, {}, 0, threading.Lock()
REFUSED = {"GrowwAPIBadRequestException", "GrowwAPIAuthenticationException", "GrowwAPIAuthorisationException", "GrowwAPINotFoundException", "GrowwAPIRateLimitException"}
REFUSED_CODES = {"GA001", "GA004", "GA005", "GA006"}      # bad request, not found, not authorised, cannot process
OPEN = {"NEW", "ACKED", "TRIGGER_PENDING", "APPROVED", "OPEN", "MODIFICATION_REQUESTED", "CANCELLATION_REQUESTED"}


def enabled(): return env("LIVE_TRADING", "off").lower() == "on"
def limits(): return dict(order=env_num("LIVE_MAX_ORDER_VALUE", 5000), day=env_num("LIVE_MAX_DAILY_VALUE", 15000), count=int(env_num("LIVE_MAX_DAILY_ORDERS", 5)))
def armed(): return enabled() and time.time() < _armed_until


def used():
    # anything that may have reached the exchange counts, including UNKNOWN
    r = rows("SELECT COUNT(*) n, COALESCE(SUM(value),0) v FROM live_log WHERE day=? AND action='ORDER' AND side='BUY' AND status<>'FAILED'", now().strftime("%Y-%m-%d"))[0]
    return dict(count=r["n"], value=round(r["v"], 2))


def status():
    return dict(configured=market.GROWW.configured(), connected=bool(market.GROWW.api), error=market.GROWW.error, enabled=enabled(), armed=armed(),
                armed_left=max(0, int(_armed_until - time.time())) if armed() else 0, phrase=PHRASE, limits=limits(), used=used(), market_open=core.market_hours())


def arm(phrase):
    global _armed_until
    if not enabled(): raise AppError("Live trading band hai. .env me LIVE_TRADING=on karke app restart karo.")
    if (phrase or "").strip().upper() != PHRASE: raise AppError(f'Chalu karne ke liye bilkul yeh likho: {PHRASE}')
    market.GROWW.connect(); _armed_until = time.time() + ARM_SECONDS


def disarm():
    global _armed_until
    _armed_until = 0.0
    with _tlock: _tokens.clear()


def all_orders():
    out, seen = [], set()
    for page in range(20):
        got = market.GROWW.read("get_order_list", segment="CASH", page=page).get("order_list") or []
        new = [o for o in got if o.get("groww_order_id") not in seen]
        if not new: break
        out += new; seen |= {o.get("groww_order_id") for o in new}
    return out


def account():
    g = market.GROWW
    h = g.read("get_holdings_for_user").get("holdings") or []
    m = g.read("get_available_margin_details"); eq = m.get("equity_margin_details") or {}
    H, stale = [], []
    if h:
        px = {}
        syms = [x["trading_symbol"] for x in h if x.get("trading_symbol")]
        for i in range(0, len(syms), 50):
            try: px.update(g.read("get_ltp", segment="CASH", exchange_trading_symbols=tuple("NSE_" + s for s in syms[i:i + 50])))
            except AppError: pass
        for x in h:
            q, a, l = float(x.get("quantity") or 0), float(x.get("average_price") or 0), px.get(f"NSE_{x.get('trading_symbol')}")
            if not isinstance(l, (int, float)): l = None; stale.append(x.get("trading_symbol"))
            H.append(dict(symbol=x.get("trading_symbol"), qty=q, avg=a, ltp=l, value=round(l * q, 2) if l else None, pnl=round((l - a) * q, 2) if l else None, free=x.get("demat_free_quantity")))
    pos = [dict(symbol=p.get("trading_symbol"), product=p.get("product"), qty=p.get("quantity"), price=p.get("net_price"), pnl=p.get("realised_pnl")) for p in g.read("get_positions_for_user", segment="CASH").get("positions") or []]
    raw = all_orders(); reconcile(raw)
    od = [{k: o.get(k) for k in ("groww_order_id", "trading_symbol", "order_status", "remark", "quantity", "price", "trigger_price", "filled_quantity", "average_fill_price", "order_type", "transaction_type", "product", "created_at")} for o in raw]
    for o in od: o["can_cancel"] = o["order_status"] in OPEN
    return dict(cash=m.get("clear_cash"), cnc=eq.get("cnc_balance_available"), holdings=H, positions=pos, orders=od, no_price=stale, log=rows("SELECT * FROM live_log ORDER BY id DESC LIMIT 50"))


def reconcile(orders):
    """Settle orders whose outcome we never heard, by the reference id we sent with them."""
    by_ref = {o["order_reference_id"]: o for o in orders if o.get("order_reference_id")}
    for l in rows("SELECT id, ref FROM live_log WHERE action='ORDER' AND day=? AND status IN ('SENDING','UNKNOWN')", now().strftime("%Y-%m-%d")):
        o = by_ref.get(l["ref"])
        if o: run("UPDATE live_log SET status=?, groww_id=? WHERE id=? AND status IN ('SENDING','UNKNOWN')", str(o.get("order_status")), o.get("groww_order_id"), l["id"])


def on_tick(p, tick): return abs(p / tick - round(p / tick)) < 1e-6


def sellable(sym):
    g = market.GROWW
    n = sum(float(x.get("quantity") or 0) for x in g.read("get_holdings_for_user").get("holdings") or [] if x.get("trading_symbol") == sym)
    n += sum(float(p.get("quantity") or 0) for p in g.read("get_positions_for_user", segment="CASH").get("positions") or [] if p.get("trading_symbol") == sym and p.get("product") == "CNC")
    od = all_orders(); refs = {o.get("order_reference_id") for o in od}
    # shares already promised: open sell orders at Groww, plus ones we just sent that its list does not show yet
    n -= sum(float(o.get("quantity") or 0) - float(o.get("filled_quantity") or 0) for o in od if o.get("trading_symbol") == sym and o.get("transaction_type") == "SELL" and o.get("order_status") in OPEN)
    n -= sum(l["qty"] for l in rows("SELECT qty, ref FROM live_log WHERE action='ORDER' AND side='SELL' AND symbol=? AND day=? AND status<>'FAILED'", sym, now().strftime("%Y-%m-%d")) if l["ref"] not in refs)
    return max(0, int(n))


def preview(d):
    if not armed(): raise AppError("Pehle live trading ko chalu (arm) karo.")
    epoch = _epoch
    s = market.INSTR.get(d.get("symbol")); sym, side, typ = s["symbol"], d.get("side"), d.get("type")
    if side not in ("BUY", "SELL"): raise AppError("Buy ya Sell chuno.")
    if typ not in ("LIMIT", "SL"): raise AppError("Live me sirf Limit aur Stop-loss order chalte hain.")
    if not s["buy" if side == "BUY" else "sell"]: raise AppError(f"{sym} me abhi {side} allowed nahi hai.")
    qty, px = whole(d.get("qty")), price(d.get("price"), "Limit price"); trg = price(d.get("trigger"), "Trigger price") if typ == "SL" else None
    for v, n in ((px, "Limit price"), (trg, "Trigger price")):
        if v is not None and not on_tick(v, s["tick"]): raise AppError(f"{n} {s['tick']} ke multiple me hona chahiye.")
    q = market.GROWW.quote(sym); ltp = q["ltp"]; warn = []
    if typ == "LIMIT" and (px > ltp * 1.03 if side == "BUY" else px < ltp * 0.97): raise AppError(f"Limit price abhi ke price ({ltp}) se 3% se zyada kharab hai. Typing ki galti ho sakti hai.")
    if typ == "SL":
        if side == "SELL" and not (px <= trg < ltp): raise AppError(f"Sell stop-loss me: limit price ≤ trigger < abhi ka price ({ltp}).")
        if side == "BUY" and not (px >= trg > ltp): raise AppError(f"Buy stop me: limit price ≥ trigger > abhi ka price ({ltp}).")
        if abs(px / trg - 1) > 0.05: raise AppError("Limit price aur trigger ke beech 5% se zyada fark hai.")
        warn.append("Stop-loss LIMIT order hai: price tezi se nikal gaya to order bina bike reh sakta hai.")
    if q.get("upper") and px > q["upper"] or q.get("lower") and px < q["lower"]: raise AppError("Price aaj ki circuit limit ke bahar hai.")
    val = round(px * qty, 2); ch = charges(side, val)
    if side == "BUY":
        L, U = limits(), used()
        if val > L["order"]: raise AppError(f"Order ₹{val:,.0f} ka hai, aapki limit ₹{L['order']:,.0f} hai (.env me LIVE_MAX_ORDER_VALUE).")
        if U["value"] + val > L["day"]: raise AppError(f"Aaj ki kul limit ₹{L['day']:,.0f} paar ho jayegi (ab tak ₹{U['value']:,.0f}).")
        if U["count"] >= L["count"]: raise AppError(f"Aaj ke {L['count']} buy orders poore ho gaye.")
        eq = market.GROWW.read("get_available_margin_details").get("equity_margin_details") or {}; bal = eq.get("cnc_balance_available")
        if bal is not None and val + ch["total"] > float(bal): raise AppError(f"Groww me delivery balance ₹{float(bal):,.0f} hai, chahiye ₹{val + ch['total']:,.0f}.")
    else:
        have = sellable(sym)
        if qty > have: raise AppError(f"Aapke Groww account me {sym} ke {have} shares bechne ke liye khaali hain (pending sell orders ghata kar), {qty} nahi bech sakte.")
        warn.append("Bechne ke liye Groww par TPIN/DDPI authorisation zaroori ho sakta hai.")
    if not market.traded_today(q): warn.append("Is share me aaj koi trade nahi dikha: market band ho sakta hai.")
    elif not core.market_hours(): warn.append("Market abhi band hai. Order reject ya agle din ke liye ho sakta hai.")
    tok = secrets.token_urlsafe(18); ref = "GD" + secrets.token_hex(7).upper()
    o = dict(symbol=sym, name=s["name"], side=side, type=typ, qty=qty, price=px, trigger=trg, value=val, charges=ch, ltp=ltp, ref=ref)
    with _tlock:
        if epoch != _epoch: raise AppError("Is beech ek aur order gaya. Dobara check karo.")
        for k in [k for k, v in _tokens.items() if v["exp"] < time.time()]: _tokens.pop(k)
        _tokens[tok] = dict(o=o, exp=time.time() + TOKEN_SECONDS)
    return dict(token=tok, order=o, warnings=warn, seconds=TOKEN_SECONDS)


def place(token):
    global _epoch
    with _tlock:                                 # one-time, and every other open preview dies with it: they were checked against old shares and limits
        t = _tokens.pop(token or "", None)
        if t: _tokens.clear(); _epoch += 1
    if not t or t["exp"] < time.time(): raise AppError("Preview purana ho gaya. Dobara preview karo.")
    if not armed(): raise AppError("Live trading band ho gaya hai. Dobara chalu karo.")
    o, L = t["o"], limits(); api = market.GROWW.connect()
    with core.transaction():                      # re-check limits and book the order before it leaves
        U = used()
        if o["side"] == "BUY" and (U["value"] + o["value"] > L["day"] or U["count"] >= L["count"] or o["value"] > L["order"]): raise AppError("Aaj ki limit poori ho gayi.")
        lid = run("INSERT INTO live_log(created,day,action,symbol,side,qty,value,ref,status,detail) VALUES(?,?,'ORDER',?,?,?,?,?,'SENDING',?)", now().isoformat(timespec="seconds"), now().strftime("%Y-%m-%d"),
                  o["symbol"], o["side"], o["qty"], o["value"], o["ref"], f"{o['type']} @ {o['price']}" + (f" trigger {o['trigger']}" if o["trigger"] else "")).lastrowid
    kw = dict(validity="DAY", exchange="NSE", segment="CASH", product="CNC", order_type=o["type"], transaction_type=o["side"], trading_symbol=o["symbol"], quantity=o["qty"], price=o["price"], order_reference_id=o["ref"], timeout=15)
    if o["trigger"]: kw["trigger_price"] = o["trigger"]
    def log(st, gid=None, note=""): run("UPDATE live_log SET status=?, groww_id=?, detail=detail||? WHERE id=?", st, gid, f" · {note}" if note else "", lid)
    try:
        r = api.place_order(**kw)
        if not isinstance(r, dict) or not r.get("groww_order_id"): raise ValueError("no order id in reply")
    except Exception as e:
        # Only a clear refusal means "nothing was placed". Timeouts, server errors and odd replies are UNKNOWN.
        n, code = type(e).__name__, str(getattr(e, "code", ""))
        if n in REFUSED or (n == "GrowwAPIException" and code in REFUSED_CODES):
            log("FAILED", note=market.explain(e)); raise AppError(f"Groww ne order nahi liya: {market.explain(e)}")
        return check_unknown(o, log)
    st = str(r.get("order_status") or "SENT"); log(st, r.get("groww_order_id"), str(r.get("remark") or "")[:200])
    return dict(status=st, id=r.get("groww_order_id"), remark=r.get("remark"), ref=o["ref"])


def check_unknown(o, log):
    try:
        time.sleep(1.5); r = market.GROWW.read("get_order_status_by_reference", segment="CASH", order_reference_id=o["ref"])
        if r.get("groww_order_id"):
            st = str(r.get("order_status")); log(st, r["groww_order_id"], "timeout ke baad mila"); return dict(status=st, id=r["groww_order_id"], remark=r.get("remark"), ref=o["ref"])
    except AppError: pass
    log("UNKNOWN", note="Groww se jawab nahi aaya")
    return dict(status="UNKNOWN", id=None, ref=o["ref"], remark="Pata nahi chala ki order laga ya nahi. Dobara order MAT lagao. Pehle Groww app me order list dekho.")


def cancel(gid):
    if not enabled(): raise AppError("Live trading band hai. Groww app se cancel karo.")
    try: r = market.GROWW.connect().cancel_order(groww_order_id=str(gid), segment="CASH", timeout=15)
    except AppError: raise
    except Exception as e: raise AppError(f"Cancel pakka nahi hua: {market.explain(e)}. Order list dobara dekho.")
    run("INSERT INTO live_log(created,day,action,groww_id,status) VALUES(?,?,'CANCEL',?,?)", now().isoformat(timespec="seconds"), now().strftime("%Y-%m-%d"), str(gid), str(r.get("order_status")))
    return dict(status=r.get("order_status"))
