'use strict';
/* 외국인 매집 바스켓(fb.js): 5거래일마다 15:10 상위 15 매수 → 15:15 빠진 종목 매도 · 코스피200 60일선 아래면 인버스를 바스켓과 같은 금액으로 */
const test = require('node:test');
const assert = require('node:assert/strict');
const ST = require('../auto-strategy');
const { createAuto } = require('../auto');
const { fakeDb, boot } = require('./paper-harness');
const MIN = 60e3, DAY = 86400e3, G = ['가', '나', '다', '라'];

async function rig({ others = [] } = {}) {
  const db = fakeDb(), codes = G.flatMap((g, i) => [0, 1, 2, 3, 4].map(j => `${i + 1}${i + 1}${i + 1}${i + 1}${i + 1}${j}`));
  for (const c of codes) db.t.stocks.set(c, { code: c, nxt_ok: true, security_type: 'STOCK' });
  const c = await boot(db, { clock: Date.parse('2026-12-21T10:00:00+09:00') }), runs = {}, hist = {}, cfg = { main: { on: true, liveOn: true, perStockKrw: 1000000 } }, sent = [];   // 2026-12-21: 매도계획 K 통일(매수 2026-12-30 전) 기존 보유의 5거래일 편출 검증 — 5거래일 뒤 교체일(12-28)까지 이전 날짜로 시작
  const kst = () => { const d = new Date(c.st.clock + 9 * 3600e3); return { date: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() }; };
  const mkI = (id, letter) => { const b = ST.BUILTIN.find(x => x.id === id), v = ST.validate('intraday', { ...ST.defaults('intraday'), ...b.preset }); assert.ok(v.val, JSON.stringify(v.errs)); return { id, name: b.name, kind: 'intraday', version: 1, enabled: true, params: v.val, letter }; };
  const C = { id: 'closing-default', version: 1, enabled: false, params: ST.defaults('closing') };
  const Is = [...others.map((id, i) => mkI(id, 'AB'[i])), mkI('fb-default', 'P')]; Is.forEach(I => { I.T = ST.timesOf(I.params, C.params); });
  const offs = [], strategies = { pair: async () => ({ I: Is[0], C, T: Is[0].T }), actives: async () => ({ Is, C }), list: async () => [...Is, C], byId: async id => Is.concat(offs).find(I => I.id === id) || null, isMissing: () => false };
  const date0 = kst().date, isWk = d => { const w = new Date(`${d}T00:00:00Z`).getUTCDay(); return w !== 0 && w !== 6; };
  const step = (d, s) => { let x = Date.parse(d + 'T00:00:00Z') + s * DAY; while (!isWk(new Date(x).toISOString().slice(0, 10))) x += s * DAY; return new Date(x).toISOString().slice(0, 10); };
  // 가 > 나 > 다 > 라 업종 순으로 강함, 업종 안에서는 0 > 1 > 2 …
  const px = { v: 10000 }, clos = { v: 9000 }, B = { list: null, d: null, k200: 90, chg: {} };
  const L0 = Array.from({ length: 25 }, (_, i) => ({ c: `2${String(i).padStart(4, '0')}0`, n: 'F' + i, s: 'S' + (i % 4), fo: 5 - i * 0.1, cap: 5000 }));
  for (const x of L0) db.t.stocks.set(x.c, { code: x.c, nxt_ok: true, security_type: 'STOCK' }); db.t.stocks.set('114800', { code: '114800', nxt_ok: false, security_type: 'ETF' });
  const A = createAuto({
    strategies,
    sbGet: async p => {
      if (p.startsWith('auto_config')) { const k = (p.match(/key=eq\.(\w+)/) || [])[1]; return cfg[k] ? [{ key: k, value: JSON.parse(JSON.stringify(cfg[k])) }] : []; }
      if (p.startsWith('auto_runs')) return (/rebal=eq\.true/.test(p) ? Object.values(hist).filter(r => r.trade_date < (p.match(/trade_date=lt\.([\d-]+)/) || [])[1]).sort((x, y) => (x.trade_date < y.trade_date ? 1 : -1)) : Object.values(runs).filter(r => (!/strategy_id=eq/.test(p) || p.includes(r.strategy_id)) && (!/trade_date=eq/.test(p) || p.includes(r.trade_date)))).map(r => JSON.parse(JSON.stringify(r)));
      if (p.startsWith('sw_basket')) return [{ d: B.d || step(kst().date, -1), payload: { list: B.list || L0, pool: 200 } }];
      if (p.startsWith('etf_daily')) return Array.from({ length: 65 }, () => ({ close: 100 }));
      if (p.startsWith('stocks?select=code,nxt_ok')) return [...db.t.stocks.values()].map(s => ({ code: s.code, nxt_ok: s.nxt_ok }));
      if (p.startsWith('daily_price?select=trade_date')) return [{ trade_date: step(kst().date, -1) }];
      if (p.startsWith('daily_price?select=code,trade_date,close')) return p.includes('offset=0') ? codes.filter(x => p.includes(x)).flatMap(code => Array.from({ length: 15 }, (_, i) => ({ code, trade_date: String(i), close: clos.v }))) : [];
      return [];
    },
    sbWrite: async (p, m, b) => { b.forEach(x => { if (p.startsWith('auto_runs')) { runs[x.strategy_id] = JSON.parse(JSON.stringify(x)); if (x.strategy_id === 'fb-default' && x.payload.stat && x.payload.stat.rebal) hist[x.trade_date] = JSON.parse(JSON.stringify({ trade_date: x.trade_date, rebal: true, keep: x.payload.stat.keep, buy: x.payload.stat.buy, orders: x.payload.orders })); } else if (x && x.key) cfg[x.key] = JSON.parse(JSON.stringify(x.value)); }); },
    sendTelegram: async t => sent.push(t), kstNow: kst, isTradingDay: d => (d ? isWk(d) : true), now: () => c.st.clock, prevTradingDay: d => step(d, -1),
    paper: c.t.paper, getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: 50, ...(B.halt === code ? { warnings: ['거래정지'] } : {}) }), loadChart: async () => Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_net: 0 })),
    pbQuotes: async L => L.map(code => ({ code, name: 'N' + code, price: code === '069500' ? B.k200 : px.v, open: 9900, high: 10100, low: 9800, changePct: B.chg[code] ?? 0.5, vol: 1e6, amt: 2e10 })),
    livePool: async () => [], fetchFlow: async () => ({ fq: -100, oq: -100 }), fetchPower: async () => ({ pgQty: -1 }), fetchCttr: async () => ({ cttr: 50 }), marketState: async () => null, marketIdx: async () => ({ 코스피: 0.2, 코스닥: 0.1 }),
  });
  const at = (hh, mm, d = date0) => { c.st.clock = Date.parse(`${d}T00:00:00+09:00`) + (hh * 60 + mm) * MIN; };
  const quote = p => { const st = c.st; px.v = p; st.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 1000]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 1000]); st.low = Math.min(st.low || p, p); st.high = Math.max(st.high || p, p); };
  return { mkI, off: I => offs.push(I), B, L0, hist, Is, c, A, runs, sent, at, quote, clos, date0, next: step, pos: async () => ((await c.t.paper.state()).positions || []).filter(p => p.qty > 0) };
}

const top = (L, n) => L.slice(0, n).map(x => x.c).sort();
test('첫날 상위 15 + 인버스(바스켓과 같은 금액) → 5거래일 안에는 안 바꿈 → 교체일에 빠진 종목만 매도·새 종목 매수', async () => {
  const g = await rig();
  try {
    g.B.chg['200010'] = 29;   // 2위가 상한가 근처 → 16위로 채움
    g.at(15, 10); g.quote(10000); await g.A.tick();
    let ps = await g.pos(); const st = g.runs['fb-default'].payload.stat, bk = ps.filter(p => p.code !== '114800');
    assert.equal(st.rebal, true); assert.equal(bk.length, 15, JSON.stringify([st, g.runs['fb-default'].payload.orders]).slice(0, 1500));
    assert.ok(!bk.some(p => p.code === '200010') && bk.some(p => p.code === '200150'));
    const h = ps.find(p => p.code === '114800'); assert.ok(h && h.qty >= 14 * bk[0].qty && h.qty * 10000 <= 4800000, `인버스 수량 ${h && h.qty}`);
    assert.ok(ps.every(p => p.plan.tag === 'FB' && p.plan.sid === 'fb-default' && p.plan.closeStop === undefined && p.plan.stopPct === 5 && p.plan.steps.length === 4 && p.plan.steps.some(s => s.runner) && p.plan.ratchet), JSON.stringify(ps[0].plan));
    g.at(15, 16); await g.A.tick(); assert.equal((await g.pos()).length, 16, '첫날은 팔 것 없음');
    let d = g.date0; g.B.chg = {}; g.B.list = g.L0.slice(3, 23);
    for (let i = 1; i <= 4; i++) { d = g.next(d, 1); g.at(15, 10, d); g.quote(10000); await g.A.tick(); g.at(15, 16, d); await g.A.tick(); assert.equal((await g.pos()).length, 16, `${i}일째는 그대로`); assert.match(g.runs['fb-default'].payload.stat.scanErr, /교체일이 아닙니다/); }
    d = g.next(d, 1); g.at(15, 10, d); g.quote(10000); await g.A.tick(); assert.equal(g.runs['fb-default'].payload.stat.rebal, true);
    g.at(15, 16, d); await g.A.tick(); ps = (await g.pos()).filter(p => p.code !== '114800');
    assert.deepEqual(ps.map(p => p.code).sort(), top(g.B.list, 15)); assert.equal((await g.pos()).length, 16);
  } finally { await g.c.close(); }
});
test('60일선 위면 인버스 없음 · 내려가면 다음 날 사고 올라오면 15:15 에 정리', async () => {
  const g = await rig();
  try {
    g.B.k200 = 110; g.at(15, 10); g.quote(10000); await g.A.tick(); assert.equal((await g.pos()).length, 15);
    let d = g.next(g.date0, 1); g.B.k200 = 90; g.at(15, 10, d); g.quote(10000); await g.A.tick(); assert.ok((await g.pos()).some(p => p.code === '114800'), JSON.stringify(g.runs['fb-default'].payload.stat));
    d = g.next(d, 1); g.at(15, 16, d); await g.A.tick(); assert.ok((await g.pos()).some(p => p.code === '114800'), '아직 하락 구간');
    d = g.next(d, 1); g.B.k200 = 110; g.at(15, 16, d); await g.A.tick(); const ps = await g.pos(); assert.ok(!ps.some(p => p.code === '114800') && ps.length === 15);
  } finally { await g.c.close(); }
});
test('순위 자료가 어제 것이 아니면 바꾸지 않고 다음 날 다시 · 전략을 끄면 교체일에 전부 정리', async () => {
  const g = await rig();
  try {
    g.B.d = '2020-01-01'; g.at(15, 10); g.quote(10000); await g.A.tick(); assert.equal((await g.pos()).length, 0); assert.match(g.runs['fb-default'].payload.stat.scanErr, /순위가 2020-01-01까지/);
    let d = g.next(g.date0, 1); g.B.d = null; g.at(15, 10, d); g.quote(10000); await g.A.tick(); assert.equal((await g.pos()).length, 16);
    const I = g.Is.splice(0, 1, g.mkI('wl-default', 'L'))[0]; I.enabled = false; g.Is[0].T = I.T;
    d = g.next(d, 1); g.off(I); g.at(15, 16, d); await g.A.tick(); assert.equal((await g.pos()).length, 16, '교체일 전에는 그대로');
    for (let i = 0; i < 4; i++) d = g.next(d, 1);
    g.at(15, 16, d); await g.A.tick(); assert.equal((await g.pos()).length, 0);
  } finally { await g.c.close(); }
});
test('교체일 · 고르기 계산', () => {
  const FB = require('../fb'), bt = (a, b) => b - a;
  assert.deepEqual([FB.due({ last: null, date: 5, held: 3, between: bt }).due, FB.due({ last: 1, date: 5, held: 3, between: bt }), FB.due({ last: 1, date: 6, held: 3, between: bt }).due, FB.due({ last: 4, date: 5, held: 0, between: bt }).due], [true, { due: false, left: 1 }, true, true]);
  const r = FB.choose({ list: ['a', 'b', 'c', 'd', 'e'].map(c => ({ c })), mine: new Set(['c']), other: new Set(['a']), chg: c => (c === 'b' ? null : 1), n: 2 });
  assert.deepEqual(FB.choose({ list: [{ c: 'a' }, { c: 'b' }], mine: new Set(), other: new Set(), chg: () => 1, price: c => (c === 'a' ? 5e5 : 1e4), perStock: 3e5, n: 1 }).buy.map(x => x.c), ['b']);
  assert.deepEqual([r.keep, r.buy.map(x => x.c), r.out.length], [['c'], ['d'], 2]);
});
test('꺼진 인버스 A 가 남긴 KODEX 인버스는 09:05 에 한 번 전량 매도 · 새로 산 물량은 그대로', async () => {
  const g = await rig();
  try {
    const buy = async sid => g.c.t.paper.place({ code: '114800', name: 'KODEX 인버스', side: 'buy', type: 'market', qty: 100, plan: { stopPct: 7, stop: 7000, tag: 'A', steps: [], sid }, origin: `auto:${sid}`, cid: `test_buy_${Math.random().toString(36).slice(2, 10)}` });
    g.at(10, 0, '2026-12-23'); g.quote(10000); const r = await buy('inverse-regime'); assert.ok(r.ok, JSON.stringify(r));
    assert.equal((await g.pos()).length, 1);
    g.at(9, 4, '2026-12-24'); g.quote(10000); await g.A.tick(); assert.equal((await g.pos()).length, 1, '09:05 전');
    g.at(9, 5, '2026-12-24'); const o = await g.A.tick(); assert.equal((await g.pos()).length, 0, JSON.stringify(o)); assert.ok(g.sent.some(t => /인버스 A/.test(t)));
    g.at(9, 30, '2026-12-28'); g.quote(10000); await buy('inverse-regime'); await g.A.tick(); g.at(9, 40, '2026-12-28'); await g.A.tick(); assert.equal((await g.pos()).length, 1, '새로 산 물량은 그대로');
  } finally { await g.c.close(); }
});
test('못 산 종목의 빈자리는 다음 날 채우고, 직접 판 종목은 되사지 않고 다음 순위로 채움 · 교체 주기는 그대로', async () => {
  const g = await rig(), bk = async () => (await g.pos()).filter(p => p.code !== '114800').map(p => p.code).sort();
  try {
    g.B.halt = '200030'; g.at(15, 10); g.quote(10000); await g.A.tick();
    assert.equal((await bk()).length, 14); assert.ok(!(await bk()).includes('200030'), JSON.stringify(g.runs['fb-default'].payload.orders['200030']).slice(0, 200));
    let d = g.next(g.date0, 1); g.B.halt = null; g.at(15, 10, d); g.quote(10000); await g.A.tick();
    let st = g.runs['fb-default'].payload.stat; assert.equal(st.refill, 1); assert.equal(st.rebal, false); assert.match(st.scanErr, /빈자리 1개 중 1개/);
    assert.deepEqual(await bk(), top(g.L0, 15), '못 샀던 종목을 다시 삼');
    const p = (await g.pos()).find(x => x.code === '200050'); await g.c.t.paper.place({ code: p.code, name: p.name, side: 'sell', type: 'market', qty: p.qty, cid: 'manual_sell_01' }); assert.equal((await bk()).length, 14);
    g.at(15, 16, d); await g.A.tick(); assert.equal((await bk()).length, 14, '빈자리 날에는 팔지 않음');
    d = g.next(d, 1); g.at(15, 10, d); g.quote(10000); await g.A.tick();
    const now = await bk(); assert.equal(now.length, 15); assert.ok(!now.includes('200050') && now.includes('200150'), now.join());
    d = g.next(d, 1); g.at(15, 10, d); g.quote(10000); await g.A.tick(); st = g.runs['fb-default'].payload.stat; assert.equal(st.refill, undefined); assert.equal(st.left, 2, '교체 주기는 첫날부터 셈');
  } finally { await g.c.close(); }
});
