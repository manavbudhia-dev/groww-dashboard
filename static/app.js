'use strict';
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const num = (x, d = 2) => x == null || isNaN(x) ? '—' : Number(x).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d });
const inr = (x, d = 2) => x == null || isNaN(x) ? '—' : (x < 0 ? '-' : '') + '₹' + num(Math.abs(x), d);
const pc = x => x == null || isNaN(x) ? '—' : (x >= 0.005 ? '+' : '') + num(Math.abs(x) < 0.005 ? 0 : x) + '%', col = x => x == null ? '' : x >= 0 ? 'up' : 'down';
const when = s => s ? new Date(s).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }) : '—';
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
async function api(path, body) {
  let r;
  try { r = await fetch('/api/' + path, { method: body === undefined ? 'GET' : 'POST', headers: { 'X-Dash': '1', 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) }); }
  catch { throw new Error('Server se jawab nahi aaya. Page reload karo; login khatam hua ho sakta hai.'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(j.error || 'Kuch galat hua (' + r.status + ').'), { refused: r.status === 400 && !!j.error });
  return j;
}
let tt; function toast(m, bad) { const t = $('#toast'); t.textContent = m; t.className = 'on' + (bad ? ' err' : ''); clearTimeout(tt); tt = setTimeout(() => t.className = '', bad ? 7000 : 3500); }
async function busy(btn, fn) { if (btn) btn.disabled = true; try { return await fn(); } catch (e) { toast(e.message, true); } finally { if (btn) btn.disabled = false; } }
const tile = (l, v, c = '', s = '') => `<div class="tile"><small>${l}</small><b class="${c}">${v}</b>${s ? `<i>${s}</i>` : ''}</div>`;
const head = (a, b, p) => `<div class="head"><h1>${a} <b>${b}</b></h1><p>${p}</p></div>`;
const table = (h, rows, empty) => rows.length ? `<div class="tw"><table><thead><tr>${h.map(x => `<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>` : `<p class="empty">${empty}</p>`;
const tag = s => `<span class="tag ${esc(s)}">${esc(s)}</span>`;

/* charts */
let charts = [];
function chart(el, extra = {}) {
  const c = LightweightCharts.createChart(el, { autoSize: true, layout: { background: { type: 'solid', color: css('--card') }, textColor: css('--muted') }, grid: { vertLines: { color: css('--grid') }, horzLines: { color: css('--grid') } }, rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false }, crosshair: { mode: 0 }, localization: { locale: 'en-IN' }, ...extra });
  charts.push(c); return c;
}
function candles(el, data, markers) {
  const c = chart(el), s = c.addCandlestickSeries({ upColor: css('--up'), downColor: css('--down'), wickUpColor: css('--up'), wickDownColor: css('--down'), borderVisible: false });
  s.setData(data.map(x => ({ time: x[0], open: x[1], high: x[2], low: x[3], close: x[4] })));
  const v = c.addHistogramSeries({ priceScaleId: 'v', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false }); c.priceScale('v').applyOptions({ scaleMargins: { top: .84, bottom: 0 } });
  v.setData(data.map(x => ({ time: x[0], value: x[5], color: x[4] >= x[1] ? '#22C55E55' : '#F43F5E55' })));
  if (markers) { s.setMarkers(markers); c.timeScale().fitContent(); } else c.timeScale().setVisibleLogicalRange({ from: data.length - 110, to: data.length + 3 });
}
function lines(el, sets) { const c = chart(el, { rightPriceScale: { borderVisible: false, minimumWidth: 80 } }); for (const [d, color, w] of sets) c.addLineSeries({ color, lineWidth: w || 2, priceLineVisible: false, priceFormat: { type: 'custom', minMove: 1, formatter: v => inr(v, 0) } }).setData(d.map(x => ({ time: x[0], value: x[1] }))); c.timeScale().fitContent(); }

/* symbol picker */
const symBox = (id, v) => `<div class="f sym"><label for="${id}">Share</label><input id="${id}" value="${esc(v)}" autocomplete="off" spellcheck="false" placeholder="Naam ya symbol likho"><div class="pop" hidden></div></div>`;
function wireSym(id, pick) {
  const i = $('#' + id), p = i.parentNode.querySelector('.pop'); let t, seq = 0, last = i.value;
  const choose = s => { i.value = last = s; p.hidden = true; pick(s); };
  i.oninput = () => { clearTimeout(t); t = setTimeout(async () => { const n = ++seq; try { const r = await api('search?q=' + encodeURIComponent(i.value)); if (n !== seq) return; p.innerHTML = r.map((s, k) => `<button type="button" class="${k ? '' : 'hi'}" data-s="${esc(s.symbol)}"><b>${esc(s.symbol)}</b><small>${esc(s.name)}</small></button>`).join('') || '<p class="empty">Nahi mila</p>'; p.hidden = !i.value.trim(); } catch (e) { toast(e.message, true); } }, 180); };
  i.onfocus = () => i.select();
  i.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); const b = p.querySelector('[data-s]'); if (!p.hidden && b) choose(b.dataset.s); } if (e.key === 'Escape') { p.hidden = true; i.value = last; } };
  p.onmousedown = e => { e.preventDefault(); const b = e.target.closest('[data-s]'); if (b) choose(b.dataset.s); };
  i.onblur = () => setTimeout(() => { p.hidden = true; i.value = last; }, 150);
}

/* shell */
const I = { home: 'M3 10.5 12 3l9 7.5V21h-6v-7H9v7H3z', test: 'M4 21V12M10 21V7M16 21v-6M22 21V3', paper: 'M4 4h16v16H4zM8 9h8M8 13h8M8 17h4', live: 'M13 2 4 14h7l-1 8 9-12h-7z', book: 'M6 3h13v18H6zM9 8h6M9 12h6', gear: 'M4 7h10M18 7h2M4 17h2M10 17h10M14 4.5v5M8 14.5v5' };
const PAGES = [['home', 'Dashboard', 'home'], ['backtest', 'Backtest', 'test'], ['paper', 'Paper Trading', 'paper'], ['live', 'Live Trading', 'live'], ['journal', 'Trade Journal', 'book'], ['settings', 'Settings', 'gear']];
$('#nav').innerHTML = PAGES.map(p => `<button data-go="${p[0]}" class="${p[0] === 'live' ? 'live' : ''}"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${I[p[2]]}"/></svg>${p[1]}</button>`).join('');
let S = null, cur = '', gen = 0, timer = null, sym = 'RELIANCE', cfg = null, lastRun = null;
async function getStatus() { S = await api('status'); $('#src').innerHTML = `<b>${!S.configured ? 'Groww juda nahi hai' : S.data_blocked ? 'Price data band' : 'Groww API'}</b>Live trading: ${S.live.armed ? '<span class="down">CHALU</span>' : S.live.enabled ? 'on, lock laga hai' : 'band'}`; return S; }
document.addEventListener('click', e => { const g = e.target.closest('[data-go]'); if (g) location.hash = g.dataset.go; });
async function show() {
  const h = location.hash.slice(1); cur = PAGES.some(p => p[0] === h) ? h : 'home'; const my = ++gen;
  clearInterval(timer); charts.forEach(c => c.remove()); charts = [];
  $$('#nav button').forEach(b => b.classList.toggle('on', b.dataset.go === cur));
  $('#main').className = cur === 'live' ? 'live-page' : ''; $('#main').innerHTML = '<p class="empty">Load ho raha hai...</p>'; window.scrollTo(0, 0);
  try { await getStatus(); if (my === gen) await VIEW[cur](my); } catch (e) { if (my === gen) $('#main').innerHTML = `<div class="note bad">${esc(e.message)}</div>`; }
}
const every = (my, ms, fn) => { if (my !== gen) return; let running = false; const id = timer = setInterval(async () => { if (my !== gen) return clearInterval(id); if (document.hidden || running) return; running = true; try { await fn(); } catch { } running = false; }, ms); };
const srcNote = () => !S.configured ? '<div class="note">Groww keys abhi nahi lagi hain, isliye prices nahi aayenge. <a href="#settings">Groww connect karo</a></div>' : S.data_blocked ? '<div class="note bad">Groww login chal raha hai, par Groww ne price data ki ijazat nahi di. Prices, paper trading aur backtest ke liye active Trading API subscription chahiye. Lene ke baad <a href="#settings">Settings</a> me connection test karo.</div>' : '';
const VIEW = {};

/* dashboard */
VIEW.home = async my => {
  const [p, runs, w] = await Promise.all([api('paper'), api('runs'), api('watch')]); if (my !== gen) return;
  $('#main').innerHTML = head('Aapka', 'Dashboard', 'Pehle strategy ka backtest karo, phir paper trading me aazmao. Asli paisa sabse aakhir me.') + srcNote() +
    `<div class="tiles">${tile('Paper portfolio', inr(p.total, 0), '', 'virtual')}${tile('Paper P&L', inr(p.pnl, 0), col(p.pnl), pc(p.pct))}${tile('Aaj ka badlav', inr(p.day, 0), col(p.day))}${tile('Closed trades', p.stats.closed, '', p.stats.win_rate == null ? '' : p.stats.win_rate + '% jeet')}${tile('Live trading', S.live.armed ? 'CHALU' : 'Band', S.live.armed ? 'down' : '', S.live.configured ? 'Groww keys lagi hain' : 'Groww keys nahi hain')}</div>
    <div class="g11"><div class="card"><div class="row" style="margin-bottom:10px"><h3>Watchlist</h3><div class="sp" style="width:200px" id="wadd">${symBox('ws', '')}</div></div><div id="wl"></div></div>
    <div class="card"><h3>Pichhle backtests</h3>${table(['Share', 'Strategy', 'Return', 'Buy & hold', 'Max girawat'], runs.slice(0, 8).map(r => `<tr><td><b>${esc(r.symbol)}</b></td><td>${esc(r.strategy)}</td><td class="${col(r.summary.ret)}">${pc(r.summary.ret)}</td><td>${pc(r.summary.bench)}</td><td>${pc(r.summary.dd)}</td></tr>`), 'Abhi koi backtest nahi kiya.')}<div class="row" style="margin-top:12px"><button class="btn pri" data-go="backtest">Naya backtest</button></div></div></div>
    ${p.equity.length > 1 ? '<div class="card"><h3>Paper portfolio ki value</h3><div class="ch s" id="eq"></div></div>' : ''}`;
  if (p.equity.length > 1) lines($('#eq'), [[p.equity.map(x => [x.day, x.value]), css('--up')]]);
  let list = w; const save = async l => { list = await api('watch', { symbols: l }); await draw(); };
  const draw = async () => { const q = list.length ? await api('quotes?symbols=' + encodeURIComponent(list.join(','))) : {}; if (my !== gen) return;
    $('#wl').innerHTML = table(['Share', 'Price', 'Badlav', ''], list.map(s => { const x = q[s] || {}, c = x.prev ? (x.ltp / x.prev - 1) * 100 : null; return `<tr class="pick" data-s="${esc(s)}"><td><b>${esc(s)}</b></td><td>${x.error ? '—' : num(x.ltp)}</td><td class="${col(c)}">${pc(c)}</td><td><button class="btn sm" data-x="${esc(s)}" aria-label="${esc(s)} hatao">×</button></td></tr>`; }), 'Upar se share jodo.'); };
  $('#wl').onclick = e => { const x = e.target.closest('[data-x]'), r = e.target.closest('[data-s]'); if (x) return busy(x, () => save(list.filter(s => s !== x.dataset.x))); if (r) { sym = r.dataset.s; location.hash = 'paper'; } };
  wireSym('ws', s => { $('#ws').value = ''; busy(null, () => save([...list, s])); });
  $('#wl').innerHTML = '<p class="empty">Prices aa rahe hain...</p>'; await draw(); every(my, 20000, draw);
};

/* backtest */
VIEW.backtest = async my => {
  const st = await api('strategies'); if (my !== gen) return; const t = new Date(), iso = d => d.toISOString().slice(0, 10), ago = new Date(t); ago.setFullYear(t.getFullYear() - 3);
  cfg = cfg || { symbol: sym, strategy: 'sma', params: {}, start: iso(ago), end: iso(t), capital: 100000, size: 100, stop: 0, target: 0, slip: .05 };
  const f = (id, l, v, a = '') => `<div class="f"><label for="${id}">${l}</label><input id="${id}" type="number" value="${v}" ${a}></div>`;
  $('#main').innerHTML = head('Strategy', 'Backtest', 'Purane asli daily prices par strategy chala kar dekho. Signal din ke close par banta hai aur order agle din ke open par lagta hai, charges kaat kar.') + srcNote() +
    `<div class="g2"><div class="stack" id="res"><div class="card"><p class="empty">Right side me share aur strategy chuno, phir "Backtest chalao" dabao.</p></div></div>
    <div class="card form">${symBox('bs', cfg.symbol)}<div class="f"><label for="bst">Strategy</label><select id="bst">${Object.entries(st).map(([k, s]) => `<option value="${k}" ${k === cfg.strategy ? 'selected' : ''}>${esc(s.name)}</option>`).join('')}</select></div><p class="sm mu" id="ab"></p><div class="fg" id="pr"></div>
    <div class="fg"><div class="f"><label for="ba">Kab se</label><input type="date" id="ba" value="${cfg.start}" min="2020-01-01"></div><div class="f"><label for="bb">Kab tak</label><input type="date" id="bb" value="${cfg.end}"></div></div>
    <div class="fg">${f('bc', 'Capital ₹', cfg.capital, 'min="1000"')}${f('bz', 'Har trade me %', cfg.size, 'min="1" max="100"')}</div><div class="fg">${f('bl', 'Stop-loss % (0 = nahi)', cfg.stop, 'min="0" step="0.5"')}${f('bt', 'Target % (0 = nahi)', cfg.target, 'min="0" step="0.5"')}</div>${f('bp', 'Slippage %', cfg.slip, 'min="0" step="0.01"')}
    <button class="btn pri wide" id="go">Backtest chalao</button></div></div>`;
  const params = () => { const k = $('#bst').value; $('#ab').textContent = st[k].about; $('#pr').innerHTML = st[k].params.map(p => f('p_' + p.k, p.label, (k === cfg.strategy ? cfg.params[p.k] : null) ?? p.d, `min="${p.lo}" max="${p.hi}" step="${p.step}" data-p="${p.k}"`)).join(''); };
  params(); $('#bst').onchange = params; wireSym('bs', s => sym = s);
  $('#go').onclick = e => busy(e.target, async () => {
    e.target.textContent = 'Chal raha hai...';
    try { cfg = { symbol: $('#bs').value, strategy: $('#bst').value, params: Object.fromEntries($$('[data-p]').map(i => [i.dataset.p, i.value])), start: $('#ba').value, end: $('#bb').value, capital: $('#bc').value, size: $('#bz').value, stop: $('#bl').value, target: $('#bt').value, slip: $('#bp').value }; const r = await api('backtest', cfg); if (my === gen) { lastRun = r; result(r); } }
    finally { e.target.textContent = 'Backtest chalao'; }
  });
  if (lastRun) result(lastRun);
};
function result(r) {
  charts.forEach(c => c.remove()); charts = []; const s = r.summary, b = r.bench, beat = s.ret > b.ret;
  $('#res').innerHTML = `<div class="tiles">${tile('Strategy return', pc(s.ret), col(s.ret), inr(s.final, 0) + ' bana')}${tile('Buy & hold return', pc(b.ret), col(b.ret), beat ? 'strategy aage rahi' : 'strategy peeche rahi')}${tile('Max girawat', pc(s.dd), 'down', 'buy & hold: ' + pc(b.dd))}${tile('Win rate', s.win_rate == null ? '—' : num(s.win_rate, 0) + '%', '', s.trades + ' trades')}${tile('Profit factor', num(s.profit_factor), '', '1 se upar = faayda')}${tile('Charges', inr(s.charges, 0), '', 'Sharpe ' + num(s.sharpe))}</div>
    ${r.warnings.length ? `<div class="note"><b>Dhyan do</b><ul>${r.warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div>` : ''}
    <div class="card"><div class="row" style="margin-bottom:8px"><h3>${esc(r.config.symbol)}: kahan kharida, kahan becha</h3><span class="sm mu sp">Data: ${esc(r.source)}</span></div><div class="ch" id="c1"></div></div>
    <div class="card"><div class="row" style="margin-bottom:8px"><h3>Paisa kaise badha</h3><div class="key sp"><span><i style="background:#7C4DFF"></i>Strategy</span><span><i style="background:#A9A6CC"></i>Buy & hold</span></div></div><div class="ch s" id="c2"></div></div>
    <div class="g11"><div class="card"><h3>Kya har samay chali?</h3>${table(['Period', 'Return', 'Max girawat', 'Sharpe'], [['Pehla 70%', r.parts[0]], ['Aakhri 30%', r.parts[1]]].map(([n, x]) => `<tr><td>${n}</td><td class="${col(x.ret)}">${pc(x.ret)}</td><td>${pc(x.dd)}</td><td>${num(x.sharpe)}</td></tr>`), '')}<p class="sm mu" style="margin-top:8px">Bantwara ${esc(r.cut_day)} par. Settings pehle hisse par chuno, aakhri hisse par parkho.</p></div>
    <div class="card"><h3>Baaki strategies, isi share par</h3>${table(['Strategy', 'Return', 'Girawat', 'Trades'], [...r.compare].sort((a, c) => c.ret - a.ret).map(x => `<tr class="${x.id === r.config.strategy ? 'sel' : ''}"><td>${esc(x.name)}</td><td class="${col(x.ret)}">${pc(x.ret)}</td><td>${pc(x.dd)}</td><td>${x.trades}</td></tr>`).concat(`<tr><td>Buy & hold</td><td class="${col(b.ret)}">${pc(b.ret)}</td><td>${pc(b.dd)}</td><td>1</td></tr>`), '')}<p class="sm mu" style="margin-top:8px">Sabse upar wali ko chun lena pichhle data par fit karna hai, aage chalne ki guarantee nahi.</p></div></div>
    <div class="card"><h3>Saare trades</h3>${r.open ? `<p class="sm mu" style="margin-bottom:8px">Ek trade abhi khula hai: ${r.open.qty} shares @ ${num(r.open.buy_px)}, P&L <b class="${col(r.open.pnl)}">${inr(r.open.pnl, 0)}</b></p>` : ''}${table(['Kharida', 'Price', 'Becha', 'Price', 'Qty', 'Din', 'P&L', 'Kyun nikle'], [...r.trades].reverse().map(t => `<tr><td>${t.buy}</td><td>${num(t.buy_px)}</td><td>${t.sell}</td><td>${num(t.sell_px)}</td><td>${t.qty}</td><td>${t.days}</td><td class="${col(t.pnl)}">${inr(t.pnl, 0)} (${pc(t.pct)})</td><td>${t.why}</td></tr>`), 'Is period me koi trade poora nahi hua.')}</div>`;
  const m = []; for (const t of r.trades) m.push({ time: t.buy, position: 'belowBar', shape: 'arrowUp', color: css('--up') }, { time: t.sell, position: 'aboveBar', shape: 'arrowDown', color: css('--down') });
  if (r.open) m.push({ time: r.open.buy, position: 'belowBar', shape: 'arrowUp', color: css('--up') }); m.sort((a, c) => a.time < c.time ? -1 : a.time > c.time ? 1 : 0);
  candles($('#c1'), r.candles, m); lines($('#c2'), [[r.bench_equity, '#A9A6CC', 1], [r.equity, '#7C4DFF', 2]]);
}

/* shared order ticket */
function ticket(live) {
  const types = live ? [['LIMIT', 'Limit'], ['SL', 'Stop-loss']] : [['MARKET', 'Market'], ['LIMIT', 'Limit'], ['SL', 'Stop-loss']];
  return `<div class="card form"><h3>${live ? 'Asli order' : 'Paper order'}</h3>${symBox('ts', sym)}<div class="row"><b id="tp" style="font-size:1.4rem">—</b><span id="tc"></span></div><div class="sm mu" id="tt"></div>
  <div class="seg" id="sd"><button class="b on" data-v="BUY">Buy</button><button class="s" data-v="SELL">Sell</button></div><div class="seg" id="ty">${types.map((t, i) => `<button class="${i ? '' : 'on'}" data-v="${t[0]}">${t[1]}</button>`).join('')}</div>
  <div class="fg"><div class="f"><label for="tq">Quantity</label><input id="tq" type="number" min="1" step="1" value="1"></div><div class="f" id="fg_t" hidden><label for="tr">Trigger price</label><input id="tr" type="number" step="0.05"></div><div class="f" id="fg_p" hidden><label for="tl">Limit price</label><input id="tl" type="number" step="0.05"></div></div>
  <p class="sm mu" id="th"></p><dl class="bill" id="tb"></dl>${live ? '' : '<div class="f"><label for="tw">Yeh trade kyun le rahe ho?</label><textarea id="tw" rows="2" maxlength="400"></textarea></div>'}<button class="btn wide buy" id="tg"></button></div>`;
}
function wireTicket(live, my, onChart) {
  const t = { side: 'BUY', type: live ? 'LIMIT' : 'MARKET', q: null }; let seq = 0;
  const bill = async () => { const px = +$('#tl').value && t.type !== 'MARKET' && !$('#fg_p').hidden ? +$('#tl').value : (t.type === 'SL' && +$('#tr').value) || t.q?.ltp, v = px * +$('#tq').value, n = ++seq; if (!(v > 0)) { $('#tb').innerHTML = ''; return; } const c = await api(`charges?side=${t.side}&value=${v}`); if (n !== seq || my !== gen) return;
    $('#tb').innerHTML = [['Order value', v], ['Brokerage', c.brokerage], ['STT', c.stt], ['Exchange + SEBI', c.exchange], ...(t.side === 'BUY' ? [['Stamp duty', c.stamp]] : [['DP charges', c.dp]]), ['GST', c.gst]].map(x => `<dt>${x[0]}</dt><dd>${inr(x[1])}</dd>`).join('') + `<dt class="t">${t.side === 'BUY' ? 'Kul lagega' : 'Haath me aayega'}</dt><dd class="t">${inr(t.side === 'BUY' ? v + c.total : v - c.total)}</dd>`; };
  const ui = () => { $$('#sd button').forEach(b => b.classList.toggle('on', b.dataset.v === t.side)); $$('#ty button').forEach(b => b.classList.toggle('on', b.dataset.v === t.type)); $('#fg_p').hidden = !(t.type === 'LIMIT' || (live && t.type === 'SL')); $('#fg_t').hidden = t.type !== 'SL';
    $('#th').textContent = t.type === 'MARKET' ? 'Abhi ke price par turant.' : t.type === 'LIMIT' ? 'Sirf aapke price ya usse behtar par.' : t.side === 'SELL' ? 'Price trigger tak gire to bech dega: nuksan rokne ke liye.' : 'Price trigger tak chadhe to kharidega.';
    $('#tg').className = 'btn wide ' + t.side.toLowerCase(); $('#tg').textContent = live ? 'Order check karo' : `Paper ${t.side === 'BUY' ? 'Buy' : 'Sell'} lagao`; bill().catch(() => {}); };
  const quote = async fresh => { const at = sym, q = await api('quote?symbol=' + encodeURIComponent(at)); if (my !== gen || at !== sym) return; t.q = q; const c = q.prev ? (q.ltp / q.prev - 1) * 100 : null; $('#tp').textContent = inr(q.ltp); $('#tc').className = col(c); $('#tc').textContent = pc(c); $('#tt').textContent = `${q.name} · ${q.source} · ${when(q.ts)}`; if (fresh) { $('#tl').value = q.ltp; $('#tl').step = $('#tr').step = q.tick; $('#tr').value = ''; } if (fresh || t.type === 'MARKET') bill().catch(() => {}); };
  const load = () => { $('#tp').textContent = '...'; $('#tc').textContent = $('#tt').textContent = ''; t.q = null; $('#tl').value = $('#tr').value = ''; $('#tb').innerHTML = ''; quote(true).catch(e => toast(e.message, true)); onChart && onChart(); };
  $('#sd').onclick = e => { if (e.target.dataset.v) { t.side = e.target.dataset.v; ui(); } }; $('#ty').onclick = e => { if (e.target.dataset.v) { t.type = e.target.dataset.v; ui(); } };
  ['tq', 'tl', 'tr'].forEach(i => $('#' + i).oninput = () => bill().catch(() => {})); wireSym('ts', s => { sym = s; load(); }); ui(); load();
  return { t, quote, load, body: () => ({ symbol: sym, side: t.side, type: t.type, qty: $('#tq').value, price: $('#tl').value, trigger: $('#tr').value, why: $('#tw')?.value }) };
}
async function drawChart(my) { const at = sym, el = $('#pc'); if (!el) return; try { const r = await api('candles?symbol=' + encodeURIComponent(at)); if (my !== gen || at !== sym) return; charts.forEach(c => c.remove()); charts = []; el.innerHTML = ''; $('#pt').textContent = at; if (r.candles.length) candles(el, r.candles); else el.innerHTML = '<p class="empty">Is share ka chart data nahi mila.</p>'; } catch (e) { if (my === gen && at === sym) { charts.forEach(c => c.remove()); charts = []; el.innerHTML = `<p class="empty">${esc(e.message)}</p>`; } } }

/* paper */
VIEW.paper = async my => {
  $('#main').innerHTML = head('Paper', 'Trading', 'Virtual ₹10,00,000, asli prices. Yahan ka koi order Groww par nahi jaata.') + srcNote() + `<div class="tiles" id="pti"></div><div class="g2"><div class="stack"><div class="card"><h3 id="pt">${esc(sym)}</h3><div class="ch" id="pc"></div></div><div class="card"><h3>Holdings</h3><div id="ph"></div></div><div class="card"><h3>Orders</h3><div id="po"></div></div></div>${ticket(false)}</div>`;
  const draw = async () => { const p = await api('paper'); if (my !== gen) return;
    $('#pti').innerHTML = tile('Kul value', inr(p.total, 0)) + tile('Cash', inr(p.cash, 0)) + tile('Shares me', inr(p.value, 0)) + tile('Kul P&L', inr(p.pnl, 0), col(p.pnl), pc(p.pct)) + tile('Aaj', inr(p.day, 0), col(p.day));
    $('#ph').innerHTML = (p.no_price.length ? `<p class="sm mu">In shares ka price nahi mila, kharid price dikhaya hai: ${p.no_price.map(esc).join(', ')}</p>` : '') + table(['Share', 'Qty', 'Avg (charges ke saath)', 'Price', 'Value', 'P&L'], p.holdings.map(h => `<tr class="pick" data-s="${esc(h.symbol)}"><td><b>${esc(h.symbol)}</b></td><td>${h.qty}</td><td>${num(h.avg)}</td><td>${num(h.ltp)}</td><td>${inr(h.value, 0)}</td><td class="${col(h.pnl)}">${inr(h.pnl, 0)} (${pc(h.pct)})</td></tr>`), 'Abhi koi paper holding nahi hai.');
    $('#po').innerHTML = table(['Share', 'Side', 'Qty', 'Type', 'Fill', 'Status', ''], p.orders.slice(0, 25).map(o => `<tr><td><b>${esc(o.symbol)}</b><br><span class="sm mu">${when(o.created)}</span></td><td>${tag(o.side)}</td><td>${o.qty}</td><td>${o.type}${o.price ? ' @ ' + num(o.price) : ''}${o.trigger ? ' trig ' + num(o.trigger) : ''}</td><td>${o.fill_price ? num(o.fill_price) : '—'}</td><td title="${esc(o.note)}">${tag(o.status)}</td><td>${o.status === 'PENDING' ? `<button class="btn sm" data-c="${o.id}">Cancel</button>` : ''}</td></tr>`), 'Abhi koi order nahi.'); };
  const k = wireTicket(false, my, () => drawChart(my));
  $('#ph').onclick = e => { const r = e.target.closest('[data-s]'); if (r) { sym = r.dataset.s; $('#ts').value = sym; k.load(); window.scrollTo(0, 0); } };
  $('#po').onclick = e => { const b = e.target.closest('[data-c]'); if (b) busy(b, async () => { await api('paper/cancel', { id: +b.dataset.c }); await draw(); }); };
  $('#tg').onclick = e => busy(e.target, async () => { const o = await api('paper/order', k.body()); if (o.status === 'FILLED') toast(`${o.qty} ${o.symbol} ${o.side === 'BUY' ? 'kharide' : 'beche'} @ ${num(o.fill_price)} (paper)`); else if (o.status === 'REJECTED') toast(o.note, true); else toast(S.live.market_open ? 'Paper order pending hai.' : 'Market band hai. Order agle trading din pending rahega.'); $('#tw').value = ''; await draw(); });
  await draw(); every(my, 5000, () => Promise.all([draw(), k.quote()]));
};

/* live */
VIEW.live = async my => {
  const L = S.live, title = head('Live', 'Trading', 'Yahan har order asli hai aur aapke Groww account se asli paise lagte hain.');
  if (!L.configured) { $('#main').innerHTML = title + `<div class="card"><h3>Pehle Groww connect karo</h3><p class="mu">Live trading ke liye Groww Trading API ki keys chahiye. Tab tak Backtest aur Paper Trading use karo.</p><div class="row" style="margin-top:14px"><button class="btn pri" data-go="settings">Setup ke steps</button><button class="btn" data-go="paper">Paper Trading</button></div></div>`; return; }
  $('#main').innerHTML = title + `<div class="realbar" id="rb"></div><div class="tiles" id="lt"></div><div class="g2"><div class="stack"><div class="card"><h3 id="pt">${esc(sym)}</h3><div class="ch" id="pc"></div></div><div class="card"><h3>Asli holdings</h3><div id="lh"><p class="empty">Groww se aa raha hai...</p></div></div><div class="card"><h3>Aaj ki positions</h3><div id="lp"></div></div><div class="card"><h3>Groww orders</h3><div id="lo"></div></div><div class="card"><h3>Is app ka record</h3><div id="ll"></div></div></div>${ticket(true)}</div>`;
  const bar = () => { const l = S.live; $('#rb').innerHTML = !l.enabled ? '<div><b>Sirf dekhne ka mode</b>Order bhejna band hai. Chalu karne ke liye .env me LIVE_TRADING=on karke app restart karo.</div>' : l.armed ? `<div><b>ASLI ORDERS CHALU HAIN</b>${Math.ceil(l.armed_left / 60)} minute me apne aap band honge.</div><button class="btn sp" id="off">Abhi band karo</button>` : '<div><b>Lock laga hai</b>Order bhejne se pehle chalu karna hoga.</div><button class="btn sell sp" id="on">Live trading chalu karo</button>';
    $('#tg').disabled = !l.armed; const u = l.used, m = l.limits; $('#lt').dataset.l = `${inr(u.value, 0)} / ${inr(m.day, 0)}|${u.count} / ${m.count} orders, ek order max ${inr(m.order, 0)}`; };
  const draw = async () => { const [a] = await Promise.all([api('live/account'), getStatus()]); if (my !== gen) return; bar(); const z = $('#lt').dataset.l.split('|'), v = a.holdings.reduce((x, h) => x + (h.value || 0), 0), g = a.holdings.reduce((x, h) => x + (h.pnl || 0), 0);
    $('#lt').innerHTML = tile('Delivery ke liye balance', inr(a.cnc, 0)) + tile('Holdings ki value', inr(v, 0), '', a.no_price.length ? a.no_price.length + ' ka price nahi mila' : '') + tile('Holdings P&L', inr(g, 0), col(g)) + tile('Aaj ki buy limit', z[0], '', z[1]);
    $('#lh').innerHTML = table(['Share', 'Qty', 'Avg', 'Price', 'Value', 'P&L'], a.holdings.map(h => `<tr class="pick" data-s="${esc(h.symbol)}"><td><b>${esc(h.symbol)}</b></td><td>${num(h.qty, 0)}</td><td>${num(h.avg)}</td><td>${num(h.ltp)}</td><td>${inr(h.value, 0)}</td><td class="${col(h.pnl)}">${inr(h.pnl, 0)}</td></tr>`), 'Koi holding nahi.');
    $('#lp').innerHTML = table(['Share', 'Product', 'Qty', 'Price', 'Realised P&L'], a.positions.map(p => `<tr><td><b>${esc(p.symbol)}</b></td><td>${esc(p.product)}</td><td>${num(p.qty, 0)}</td><td>${num(p.price)}</td><td class="${col(p.pnl)}">${inr(p.pnl)}</td></tr>`), 'Koi position nahi.');
    $('#lo').innerHTML = table(['Share', 'Side', 'Qty (bhara)', 'Price', 'Status', ''], a.orders.map(o => `<tr><td><b>${esc(o.trading_symbol)}</b><br><span class="sm mu">${esc(o.created_at)}</span></td><td>${tag(o.transaction_type)}</td><td>${o.quantity} (${o.filled_quantity ?? 0})</td><td>${num(o.price)}</td><td title="${esc(o.remark)}">${tag(o.order_status)}</td><td>${o.can_cancel && S.live.enabled ? `<button class="btn sm" data-c="${esc(o.groww_order_id)}">Cancel</button>` : ''}</td></tr>`), 'Aaj koi order nahi.');
    $('#ll').innerHTML = table(['Kab', 'Kya', 'Status'], a.log.map(l => `<tr><td>${when(l.created)}</td><td style="white-space:normal">${esc(l.action)} ${esc(l.side)} ${l.qty ?? ''} ${esc(l.symbol)} <span class="mu">${esc(l.detail)}</span></td><td>${tag(l.status)}</td></tr>`), 'Is app se koi asli order nahi bheja.'); };
  const k = wireTicket(true, my, () => drawChart(my)); bar();
  $('#rb').onclick = e => { if (e.target.id === 'off') busy(e.target, async () => { await api('live/disarm', {}); await getStatus(); bar(); }); if (e.target.id === 'on') armDlg(async () => { await getStatus(); bar(); }); };
  $('#lh').onclick = e => { const r = e.target.closest('[data-s]'); if (r) { sym = r.dataset.s; $('#ts').value = sym; k.load(); window.scrollTo(0, 0); } };
  $('#lo').onclick = e => { const b = e.target.closest('[data-c]'); if (b) busy(b, async () => { const r = await api('live/cancel', { id: b.dataset.c }); toast('Cancel: ' + r.status); await draw(); }); };
  $('#tg').onclick = async e => { await busy(e.target, async () => confirmDlg(await api('live/preview', k.body()), draw)); bar(); };
  draw().catch(e => { if (my === gen) $('#lh').innerHTML = `<div class="note bad">${esc(e.message)}</div>`; }); every(my, 12000, () => Promise.all([draw(), k.quote()]));
};
function armDlg(done) { const d = $('#dlg'); d.className = 'real'; d.innerHTML = `<h2>Asli paisa lagega</h2><p>Iske baad 15 minute tak is page se bheje orders asli honge. Chalu karne ke liye <code>${esc(S.live.phrase)}</code> likho.</p><form class="form" style="margin-top:14px"><input id="ph1" autocomplete="off" aria-label="Phrase"><div class="row"><button type="button" class="btn" id="no">Rehne do</button><button class="btn sell sp" id="ok">Chalu karo</button></div></form>`; d.showModal(); $('#ph1').focus(); $('#no').onclick = () => d.close(); $('form', d).onsubmit = e => { e.preventDefault(); busy($('#ok'), async () => { await api('live/arm', { phrase: $('#ph1').value }); d.close(); await done(); }); }; }
function confirmDlg(p, done) {
  const o = p.order, d = $('#dlg'), buy = o.side === 'BUY'; d.className = 'real';
  d.innerHTML = `<h2>${buy ? 'Kharidna' : 'Bechna'}: ${o.qty} × ${esc(o.symbol)}</h2><p class="mu">${esc(o.name)}</p><dl class="bill" style="margin:14px 0"><dt>Order</dt><dd>${o.type === 'SL' ? 'Stop-loss limit' : 'Limit'} · Delivery (CNC) · aaj ke liye</dd>${o.trigger ? `<dt>Trigger</dt><dd>${inr(o.trigger)}</dd>` : ''}<dt>Limit price</dt><dd>${inr(o.price)}</dd><dt>Abhi ka price</dt><dd>${inr(o.ltp)}</dd><dt>Order value</dt><dd>${inr(o.value)}</dd><dt>Charges (andaza)</dt><dd>${inr(o.charges.total)}</dd><dt class="t">${buy ? 'Aapke account se lagega' : 'Account me aayega'}</dt><dd class="t">${inr(buy ? o.value + o.charges.total : o.value - o.charges.total)}</dd></dl>${p.warnings.length ? `<div class="note"><ul style="margin:0">${p.warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div>` : ''}<div class="row" style="margin-top:16px"><button class="btn" id="no">Wapas</button><button class="btn sp ${buy ? 'buy' : 'sell'}" id="ok">Asli order bhejo</button></div>`;
  d.showModal(); $('#no').focus(); const t = setTimeout(() => { if (d.open && $('#ok')) { $('#ok').disabled = true; $('#ok').textContent = 'Time khatam, dobara check karo'; } }, p.seconds * 1000 - 2000);
  d.onclose = () => clearTimeout(t); $('#no').onclick = () => d.close();
  $('#ok').onclick = async () => { clearTimeout(t); $('#ok').disabled = $('#no').disabled = true; $('#ok').textContent = 'Bhej rahe hain...'; d.oncancel = e => e.preventDefault(); let h; try { const r = await api('live/place', { token: p.token }); const u = r.status === 'UNKNOWN'; h = `<h2>${u ? 'Pakka nahi pata' : 'Groww ka jawab: ' + esc(r.status)}</h2><p>${esc(r.remark || '')}</p><p class="sm mu">${r.id ? 'Order ID: ' + esc(r.id) : 'Reference: ' + esc(r.ref)}</p>`; } catch (e) { h = e.refused ? `<h2>Order nahi gaya</h2><p>${esc(e.message)}</p>` : '<h2>Pakka nahi pata</h2><p>Server se jawab nahi aaya, par order lag chuka ho sakta hai. Dobara order MAT lagao. Pehle Groww app me order list dekho.</p>'; }
    d.oncancel = null; if (!d.open) d.showModal();
    d.innerHTML = h + '<div class="row" style="margin-top:16px"><button class="btn pri sp" id="no">Theek hai</button></div>'; $('#no').onclick = () => d.close(); done().catch(() => {}); };
}

/* journal */
let J = { src: 'all', tab: 'trades', month: null, find: '' };
const SRC = { paper: 'Paper', live: 'Groww', manual: 'Haath se' }, today = () => new Date(Date.now() + 19800000).toISOString().slice(0, 10), dmy = s => s ? new Date(s.slice(0, 10) + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: '2-digit' }) : '—';
VIEW.journal = async my => {
  const d = await api('journal?source=' + J.src); if (my !== gen) return; const s = d.stats, reload = () => { if (my === gen) show(); };
  const seg = (id, o, v) => `<div class="seg" id="${id}">${o.map(x => `<button data-v="${x[0]}" class="${x[0] === v ? 'on' : ''}">${x[1]}</button>`).join('')}</div>`;
  $('#main').innerHTML = head('Trade', 'Journal', 'Har trade apne aap yahan aata hai. Aap wajah, plan, galti aur seekh likho.') +
    `<div class="row">${seg('js', [['all', 'Sab'], ['paper', 'Paper'], ['live', 'Groww'], ['manual', 'Haath se']], J.src)}<span class="sp"></span><button class="btn pri" id="ja">+ Trade likho</button>${S.configured ? '<button class="btn" id="jy">Groww se aaj ke trades laao</button>' : ''}<button class="btn" id="jc">CSV</button></div>
    <div class="tiles">${tile('Kul P&L', inr(s.pnl, 0), col(s.pnl), 'charges ' + inr(s.charges, 0))}${tile('Poore trades', s.closed, '', s.open + ' khule hain')}${tile('Win rate', s.win_rate == null ? '—' : s.win_rate + '%')}${tile('Avg jeet / haar', inr(s.avg_win, 0) + ' / ' + inr(s.avg_loss, 0))}${tile('Avg R', num(s.avg_r), '', 'risk ke mukable kamai')}${tile('Seekh likhni baaki', s.unwritten, s.unwritten ? 'down' : '')}</div>
    <div class="row">${seg('jt', [['trades', 'Trades'], ['calendar', 'Calendar'], ['review', 'Review']], J.tab)}${J.tab === 'trades' ? `<input id="jf" value="${esc(J.find)}" placeholder="Share, setup ya note dhoondho" aria-label="Dhoondho" style="max-width:260px">` : ''}</div><div id="jb"></div>`;
  const pickSeg = (id, k) => $('#' + id).onclick = e => { if (e.target.dataset.v) { J[k] = e.target.dataset.v; reload(); } }; pickSeg('js', 'src'); pickSeg('jt', 'tab');
  $('#ja').onclick = () => manualDlg(reload); $('#jc').onclick = () => csv(d.trips);
  if ($('#jy')) $('#jy').onclick = e => busy(e.target, async () => { const r = await api('journal/sync', {}); toast(r.count ? r.count + ' order mile.' : 'Aaj koi poora hua delivery order nahi mila.'); reload(); });
  const b = $('#jb');
  if (J.tab === 'trades') { const draw = () => { const q = J.find.toLowerCase(), T = d.trips.filter(t => !q || [t.symbol, t.setup, t.reason, t.learning, t.emotion, ...t.mistakes].join(' ').toLowerCase().includes(q));
      b.innerHTML = '<div class="card">' + table(['Trade', 'Kharid → Becha', 'Qty', 'P&L', 'R', 'Setup', 'Likha?'], T.map(t => `<tr class="pick" data-k="${esc(t.key)}" tabindex="0"><td><b>${esc(t.symbol)}</b> <span class="tag">${SRC[t.source]}</span><br><span class="sm mu">${dmy(t.opened)}${t.closed ? ' → ' + dmy(t.closed) : ' · khula hai'}</span></td><td>${num(t.entry)} → ${num(t.exit)}</td><td>${t.qty}</td><td class="${col(t.pnl)}">${t.orphan ? '<span class="mu">kharid record nahi</span>' : t.pnl == null ? '—' : inr(t.pnl, 0) + '<br><span class="sm">' + pc(t.pct) + '</span>'}</td><td>${num(t.r)}</td><td>${esc(t.setup) || '—'}${t.mistakes.length ? `<br><span class="sm down">${t.mistakes.length} galti</span>` : ''}</td><td>${t.learning ? '<span class="up">Haan</span>' : t.closed ? '<span class="tag PENDING">Seekh likho</span>' : '—'}</td></tr>`), d.trips.length ? 'Kuch nahi mila.' : 'Abhi koi trade nahi. Paper trade lo ya "+ Trade likho" dabao.') + '</div>'; }; draw(); $('#jf').oninput = e => { J.find = e.target.value; draw(); };
    const open = e => { const r = e.target.closest('[data-k]'), t = r && d.trips.find(x => x.key === r.dataset.k); if (t) tradeDlg(t, d.options, reload); }; b.onclick = open; b.onkeydown = e => { if (e.key === 'Enter') open(e); }; }
  if (J.tab === 'calendar') { J.month = J.month || today().slice(0, 7); const cal = () => { const [y, m] = J.month.split('-').map(Number), n = new Date(y, m, 0).getDate(), pad = (new Date(y, m - 1, 1).getDay() + 6) % 7, D = Object.entries(d.days).filter(x => x[0].startsWith(J.month)), sum = D.reduce((a, x) => a + x[1].pnl, 0), mv = k => { const x = new Date(y, m - 1 + k, 1); J.month = x.getFullYear() + '-' + String(x.getMonth() + 1).padStart(2, '0'); cal(); };
      b.innerHTML = `<div class="card"><div class="row" style="margin-bottom:12px"><button class="btn sm" id="cp" aria-label="Pichhla mahina">‹</button><h3>${new Date(y, m - 1, 1).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })}</h3><button class="btn sm" id="cx" aria-label="Agla mahina">›</button><b class="sp ${D.length ? col(sum) : ''}">${D.length ? inr(sum, 0) : 'Is mahine koi trade band nahi hua'}</b></div><div class="cal">${['Som', 'Mangal', 'Budh', 'Guru', 'Shukra', 'Shani', 'Ravi'].map(x => `<small>${x}</small>`).join('')}${'<span></span>'.repeat(pad)}${Array.from({ length: n }, (_, i) => { const x = d.days[`${J.month}-${String(i + 1).padStart(2, '0')}`]; return `<div class="${x ? (x.pnl > 0 ? 'w' : 'l') : ''}"><i>${i + 1}</i>${x ? `<b>${inr(x.pnl, 0)}</b><small>${x.n} trade</small>` : ''}</div>`; }).join('')}</div></div>`; $('#cp').onclick = () => mv(-1); $('#cx').onclick = () => mv(1); }; cal(); }
  if (J.tab === 'review') { const bt = (h, a, e) => `<div class="card"><h3>${h}</h3>${table(['', 'Trades', 'Win rate', 'P&L'], [...a].reverse().map(x => `<tr><td>${esc(x.name)}</td><td>${x.n}</td><td>${x.win_rate}%</td><td class="${col(x.pnl)}">${inr(x.pnl, 0)}</td></tr>`), e)}</div>`, C = d.trips.filter(t => t.closed && t.pnl != null).reverse(), by = {}; let run = 0; for (const t of C) { run += t.pnl; by[t.closed.slice(0, 10)] = run; } const L = Object.entries(by);
    b.innerHTML = `<div class="stack"><div class="card"><h3>Aapka pattern</h3>${d.insights.map(i => `<p style="padding:6px 0"><b class="${i.good == null ? 'mu' : i.good ? 'up' : 'down'}">${i.good == null ? '•' : i.good ? '✓' : '!'}</b> ${esc(i.text)}</p>`).join('')}</div>${L.length > 1 ? '<div class="card"><h3>Kul P&L ka safar</h3><div class="ch s" id="jl"></div></div>' : ''}<div class="g11">${bt('Setup ke hisaab se', d.by_setup, 'Trades me setup chuno.')}${bt('Galtiyon ka kharcha', d.by_mistake, 'Koi galti mark nahi ki.')}</div>${bt('Mood ke hisaab se', d.by_emotion, 'Trades me mood chuno.')}</div>`; if (L.length > 1) lines($('#jl'), [[L, '#7C4DFF']]); }
};
function dlg(html, cls = '') { const d = $('#dlg'); d.className = cls; d.onclose = null; d.innerHTML = html; d.showModal(); return d; }
function tradeDlg(t, o, done) {
  const sel = (id, l, a, v) => `<div class="f"><label for="${id}">${l}</label><select id="${id}"><option value="">Chuno</option>${a.map(x => `<option ${x === v ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select></div>`; let rate = t.rating;
  const d = dlg(`<h2>${esc(t.symbol)} <span class="tag">${SRC[t.source]}</span></h2><p class="sm mu">${dmy(t.opened)}${t.closed ? ' → ' + dmy(t.closed) : ' · khula hai'} · ${t.qty} shares · ${num(t.entry)} → ${num(t.exit)}${t.pnl == null ? '' : ` · <b class="${col(t.pnl)}">${inr(t.pnl, 0)}</b>`}${t.plan_rr ? ` · plan 1:${num(t.plan_rr, 1)}` : ''}</p>
  <form class="form" style="margin-top:14px"><div class="f"><label for="n1">Kyun kharida?</label><textarea id="n1" rows="2" maxlength="1000">${esc(t.reason)}</textarea></div><div class="fg">${sel('n2', 'Setup', o.setups, t.setup)}${sel('n3', 'Mood', o.emotions, t.emotion)}</div><div class="fg"><div class="f"><label for="n4">Plan: stop-loss</label><input id="n4" type="number" step="0.05" min="0" value="${t.stop ?? ''}"></div><div class="f"><label for="n5">Plan: target</label><input id="n5" type="number" step="0.05" min="0" value="${t.target ?? ''}"></div></div>
  <fieldset class="chk"><legend>Kya galti hui?</legend>${o.mistakes.map((m, i) => `<label><input type="checkbox" value="${esc(m)}" ${t.mistakes.includes(m) ? 'checked' : ''}> ${esc(m)}</label>`).join('')}</fieldset><div class="f"><label for="n6">Kya seekha? Agli baar kya alag karoge?</label><textarea id="n6" rows="3" maxlength="1000">${esc(t.learning)}</textarea></div>
  <div class="row"><span class="sm mu">Plan kitna follow kiya?</span><span class="stars" id="n7">${[1, 2, 3, 4, 5].map(i => `<button type="button" data-n="${i}" aria-label="${i} me se 5">★</button>`).join('')}</span></div>${t.source === 'manual' && !t.closed ? `<div class="fg"><div class="f"><label for="x1">Becha price</label><input id="x1" type="number" step="0.05"></div><div class="f"><label for="x2">Becha date</label><input id="x2" type="date" max="${today()}" value="${today()}"></div></div>` : ''}
  <div class="row"><button type="button" class="btn" id="no">Wapas</button>${t.source === 'manual' ? '<button type="button" class="btn" id="del">Trade hatao</button>' : ''}<button class="btn pri sp" id="ok">Save karo</button></div></form>`);
  const st = () => $$('#n7 button').forEach(b => b.classList.toggle('on', +b.dataset.n <= rate)); st(); $('#n7').onclick = e => { if (e.target.dataset.n) { rate = +e.target.dataset.n === rate ? 0 : +e.target.dataset.n; st(); } }; $('#no').onclick = () => d.close();
  let sure = false; if ($('#del')) $('#del').onclick = e => { if (!sure) { sure = true; e.target.textContent = 'Pakka hatao?'; return; } busy(e.target, async () => { await api('journal/delete', { key: t.key }); d.close(); done(); }); };
  $('form', d).onsubmit = e => { e.preventDefault(); busy($('#ok'), async () => { await api('journal/save', { key: t.key, reason: $('#n1').value, setup: $('#n2').value, emotion: $('#n3').value, stop: $('#n4').value, target: $('#n5').value, mistakes: $$('.chk input:checked').map(x => x.value), learning: $('#n6').value, rating: rate }); if ($('#x1')?.value) await api('journal/close', { key: t.key, price: $('#x1').value, date: $('#x2').value }); d.close(); toast('Journal save ho gaya'); done(); }); };
}
function manualDlg(done) {
  const d = dlg(`<h2>Trade likho</h2><p class="sm mu">Groww app ya kisi aur broker par kiya trade. Yeh sirf record hai, koi order nahi lagta.</p><form class="form" style="margin-top:14px">${symBox('ms', '')}<div class="f"><label for="mq">Quantity</label><input id="mq" type="number" min="1" step="1" required></div><div class="fg"><div class="f"><label for="m1">Kharid price</label><input id="m1" type="number" step="0.05" required></div><div class="f"><label for="m2">Kharid date</label><input id="m2" type="date" max="${today()}" value="${today()}" required></div></div><div class="fg"><div class="f"><label for="m3">Becha price (agar becha)</label><input id="m3" type="number" step="0.05"></div><div class="f"><label for="m4">Becha date</label><input id="m4" type="date" max="${today()}" value="${today()}"></div></div><div class="row"><button type="button" class="btn" id="no">Wapas</button><button class="btn pri sp" id="ok">Jodo</button></div></form>`);
  wireSym('ms', () => {}); $('#no').onclick = () => d.close();
  $('form', d).onsubmit = e => { e.preventDefault(); busy($('#ok'), async () => { await api('journal/add', { symbol: $('#ms').value, qty: $('#mq').value, buy_price: $('#m1').value, buy_date: $('#m2').value, sell_price: $('#m3').value, sell_date: $('#m4').value }); d.close(); toast('Trade jud gaya. Ab uspar click karke wajah likho.'); done(); }); };
}
function csv(T) {
  const c = v => { v = String(v ?? ''); if (/^[=+\-@\t]/.test(v) && isNaN(v)) v = "'" + v; return '"' + v.replace(/"/g, '""') + '"'; }, k = ['source', 'symbol', 'opened', 'closed', 'qty', 'entry', 'exit', 'pnl', 'pct', 'r', 'charges', 'days', 'setup', 'emotion', 'stop', 'target', 'rating', 'mistakes', 'reason', 'learning'];
  const u = URL.createObjectURL(new Blob(['\ufeff' + [k.join(','), ...T.map(t => k.map(x => c(Array.isArray(t[x]) ? t[x].join('; ') : t[x])).join(','))].join('\r\n')], { type: 'text/csv' })), a = document.createElement('a'); a.href = u; a.download = 'trade-journal-' + today() + '.csv'; a.click(); setTimeout(() => URL.revokeObjectURL(u), 1000);
}

/* settings */
VIEW.settings = async () => {
  const L = S.live;
  $('#main').innerHTML = head('Groww', 'Settings', 'Keys sirf us machine ki .env file me rehti hain jahan app chalta hai. Yeh page unhe na dikhata hai, na leta hai.') +
    `<div class="tiles">${tile('Price data', !S.configured ? '—' : S.data_blocked ? 'Ijazat nahi' : 'Groww', S.data_blocked ? 'down' : '')}${tile('Groww keys', L.configured ? 'Lagi hain' : 'Nahi hain')}${tile('Login', L.connected ? 'Ho gaya' : 'Nahi hua', L.connected ? 'up' : '')}${tile('Live trading', L.enabled ? 'On' : 'Off', '', 'ek order max ' + inr(L.limits.order, 0))}</div>${L.error ? `<div class="note bad">${esc(L.error)}</div>` : ''}
    <div class="card"><h3>Groww kaise jodein</h3><ol><li>Groww par Trading API subscription lo (paid hai): <a href="https://groww.in/trade-api" target="_blank" rel="noopener">groww.in/trade-api</a></li><li><a href="https://groww.in/trade-api/api-keys" target="_blank" rel="noopener">API Keys page</a> par "Generate TOTP token" dabao.</li><li>App ke folder me <code>.env.example</code> ko <code>.env</code> naam se copy karo aur token <code>GROWW_API_KEY</code> me, secret <code>GROWW_TOTP_SECRET</code> me daalo.</li><li>App band karke dobara chalao, phir neeche ka button dabao.</li></ol><button class="btn pri" id="cn" ${L.configured ? '' : 'disabled'}>Connection test karo</button></div>
    <div class="card"><h3>Live trading se pehle</h3><ol><li>Groww asli order sirf aapke registered <b>static IP</b> se leta hai. App Oracle server par hai to server ka public IP yahi kaam karta hai. Ghar ke computer par ho to internet provider se static IP lena padega. Use API Keys page par "Add static IP" se jodo.</li><li><code>.env</code> me <code>LIVE_TRADING=on</code> karo aur apni limits chuno.</li><li>Live page par lock kholo, phir har order ko alag se confirm karo.</li></ol><p class="sm mu">Yeh app khud se koi asli order nahi lagata. Backtest ya paper strategy live order me nahi badalti.</p></div>
    <div class="card"><h3>Paper account</h3><p class="sm mu" style="margin-bottom:12px">Reset se saare paper trades aur unke journal notes mit jayenge. Groww aur haath se likhe trades bane rahenge.</p><button class="btn" id="rs">Paper account reset karo</button></div>
    <p class="sm mu">Sirf seekhne aur apne upyog ke liye. Investment advice nahi. Purana result aage ke faayde ki guarantee nahi hai.</p>`;
  let sure = false; $('#rs').onclick = e => { if (!sure) { sure = true; e.target.textContent = 'Pakka? Dobara dabao'; setTimeout(() => { sure = false; e.target.textContent = 'Paper account reset karo'; }, 4000); return; } busy(e.target, async () => { await api('paper/reset', { confirm: 'RESET' }); toast('Paper account ₹10,00,000 se shuru.'); show(); }); };
  $('#cn').onclick = e => busy(e.target, async () => { try { const r = await api('connect', {}); toast(r.data_blocked ? 'Login OK, par Groww ne live prices ki ijazat nahi di.' : 'Groww login aur prices dono chal rahe hain.', r.data_blocked); } finally { show(); } });
};
window.addEventListener('hashchange', show); show();
