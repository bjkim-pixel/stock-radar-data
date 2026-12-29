'use strict';
/* 주도주 상황판 전략(lead-board.js): 15:10 화면과 같은 후보 매수 → 15:15 10일선 이탈·−8%·20거래일 매도 */
const test = require('node:test');
const assert = require('node:assert/strict');
const ST = require('../auto-strategy');
const { createAuto } = require('../auto');
const { fakeDb, boot } = require('./paper-harness');
const MIN = 60e3, DAY = 86400e3, G = ['가', '나', '다', '라'];

async function rig({ mkt = 1, others = [] } = {}) {
  const db = fakeDb(), codes = G.flatMap((g, i) => [0, 1, 2, 3, 4].map(j => `${i + 1}${i + 1}${i + 1}${i + 1}${i + 1}${j}`));
  for (const c of codes) db.t.stocks.set(c, { code: c, nxt_ok: true, security_type: 'STOCK' });
  const c = await boot(db, { clock: Date.parse('2026-12-29T10:00:00+09:00') }), runs = {}, cfg = { main: { on: true, liveOn: true, perStockKrw: 1000000 } }, sent = [];   // 2026-12-29: 매도계획 K 통일 전 매수(기존 보유)의 15:15 10일선 매도 검증
  const kst = () => { const d = new Date(c.st.clock + 9 * 3600e3); return { date: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() }; };
  const mkI = (id, letter) => { const b = ST.BUILTIN.find(x => x.id === id), v = ST.validate('intraday', { ...ST.defaults('intraday'), ...b.preset }); assert.ok(v.val, JSON.stringify(v.errs)); return { id, name: b.name, version: 1, enabled: true, params: v.val, letter }; };
  const C = { id: 'closing-default', version: 1, enabled: false, params: ST.defaults('closing') };
  const Is = [...others.map((id, i) => mkI(id, 'AB'[i])), mkI('lb-default', 'M')]; Is.forEach(I => { I.T = ST.timesOf(I.params, C.params); });
  const strategies = { pair: async () => ({ I: Is[0], C, T: Is[0].T }), actives: async () => ({ Is, C }), list: async () => [...Is, C], byId: async id => Is.find(I => I.id === id) || null, isMissing: () => false };
  const date0 = kst().date, isWk = d => { const w = new Date(`${d}T00:00:00Z`).getUTCDay(); return w !== 0 && w !== 6; };
  const step = (d, s) => { let x = Date.parse(d + 'T00:00:00Z') + s * DAY; while (!isWk(new Date(x).toISOString().slice(0, 10))) x += s * DAY; return new Date(x).toISOString().slice(0, 10); };
  // 가 > 나 > 다 > 라 업종 순으로 강함, 업종 안에서는 0 > 1 > 2 …
  const px = { v: 10000 }, clos = { v: 9000 }, B = { v: null, themes: [] };
  const mkB = (d, up = 1) => { const days = [], st = {}; let x = d; for (let i = 0; i < 60; i++) { days.unshift(x); x = step(x, -1); } codes.forEach(code => { const g = +code[0] - 1, j = +code[5], k = up * ([0.012, 0.01, 0.008, -0.002][g] - j * 0.0004); st[code] = ['N' + code, G[g], days.map((_, i) => 10000 / Math.pow(1 + k, 59 - i)), code === '111111' ? 50 : 500, 1, 0, 0, 0, 0, 1000, 500]; }); return { d, days, st, themes: [] }; };
  const A = createAuto({
    strategies,
    sbGet: async p => {
      if (p.startsWith('auto_config')) { const k = (p.match(/key=eq\.(\w+)/) || [])[1]; return cfg[k] ? [{ key: k, value: JSON.parse(JSON.stringify(cfg[k])) }] : []; }
      if (p.startsWith('auto_runs')) return Object.values(runs).filter(r => !/strategy_id=eq/.test(p) || p.includes(r.strategy_id)).map(r => JSON.parse(JSON.stringify(r)));
      if (p.startsWith('v_screener?select=code,name,sector,high_period')) return p.includes('offset=0') ? codes.map(code => ({ code, name: 'N' + code, sector: 'IT', high_period: 99999, ma60: 9000, ma120: 8000, close: 10000, market_cap: 1e12 })) : [];
      if (p.startsWith('rpc/tf_hist')) return codes.map(code => ({ code, a250: 1e15, c250: 250, a20: code === '111111' ? 1e9 : 1e14, c20: 20 }));   // 111111 만 20일 최고 거래대금 돌파
      if (p.startsWith('lead_board')) { const d = B.d || step(kst().date, -1); return [{ d, payload: mkB(d, mkt) }]; }
      if (p.startsWith('my_themes')) return B.themes === null ? null : [{ payload: { themes: B.themes } }];
      if (p.startsWith('rpc/wl_mkt')) { let d = kst().date; const L = []; for (let i = 0; i < 30; i++) { d = step(d, -1); L.unshift({ trade_date: d, r: mkt }); } return L; }
      if (p.startsWith('stocks?select=code,nxt_ok')) return [...db.t.stocks.values()].map(s => ({ code: s.code, nxt_ok: s.nxt_ok }));
      if (p.startsWith('daily_price?select=trade_date')) return [{ trade_date: step(kst().date, -1) }];
      if (p.startsWith('daily_price?select=code,trade_date,close')) return p.includes('offset=0') ? codes.filter(x => p.includes(x)).flatMap(code => Array.from({ length: 15 }, (_, i) => ({ code, trade_date: String(i), close: clos.v }))) : [];
      return [];
    },
    sbWrite: async (p, m, b) => { b.forEach(x => { if (p.startsWith('auto_runs')) runs[x.strategy_id] = JSON.parse(JSON.stringify(x)); else if (x && x.key) cfg[x.key] = JSON.parse(JSON.stringify(x.value)); }); },
    sendTelegram: async t => sent.push(t), kstNow: kst, isTradingDay: d => (d ? isWk(d) : true), now: () => c.st.clock, prevTradingDay: d => step(d, -1),
    paper: c.t.paper, getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: 50 }), loadChart: async () => Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_net: 0 })),
    pbQuotes: async L => L.map(code => ({ code, name: 'N' + code, price: px.v, open: 9900, high: 10100, low: 9800, changePct: 0.5, vol: 1e6, amt: 2e10 })),
    livePool: async () => [], fetchFlow: async () => ({ fq: -100, oq: -100 }), fetchPower: async () => ({ pgQty: -1 }), fetchCttr: async () => ({ cttr: 50 }), marketState: async () => null, marketIdx: async () => ({ 코스피: 0.2, 코스닥: 0.1 }),
  });
  const at = (hh, mm, d = date0) => { c.st.clock = Date.parse(`${d}T00:00:00+09:00`) + (hh * 60 + mm) * MIN; };
  const quote = p => { const st = c.st; px.v = p; st.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 1000]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 1000]); st.low = Math.min(st.low || p, p); st.high = Math.max(st.high || p, p); };
  return { B, c, A, runs, sent, at, quote, clos, date0, next: step, pos: async () => ((await c.t.paper.state()).positions || []).filter(p => p.qty > 0) };
}

test('강한 업종 순으로 묶음당 2 · 모두 5종목 매수(거래대금 미달은 다음 순위) → 자리가 차면 더 사지 않음 → 10일선 이탈·−8% 매도', async () => {
  const g = await rig();
  try {
    g.at(15, 10); g.quote(10000); await g.A.tick();
    const P = g.runs['lb-default'].payload; let ps = await g.pos();
    assert.deepEqual(ps.map(p => p.code).sort(), ['111110', '111112', '222220', '222221', '333330'], JSON.stringify([P.stat, P.orders]).slice(0, 900));
    assert.ok(ps.every(p => p.plan.tag === 'LB' && p.plan.sid === 'lb-default' && p.plan.closeStop === undefined && p.plan.stopPct === 5 && p.plan.steps.length === 4 && p.plan.steps.some(s => s.runner) && p.plan.ratchet && p.qty >= 95 && p.qty <= 100), JSON.stringify(ps[0]));
    assert.ok(ps.every(p => p.plan.stop === 9500), 'K 기준 손절 −5% (10010 × 0.95 → 호가 내림)');
    g.at(15, 16); g.quote(8900); g.clos.v = 9900; await g.A.tick(); assert.equal((await g.pos()).length, 5, '매수 당일은 팔지 않음');
    const d1 = g.next(g.date0, 1);
    delete g.runs['lb-default']; g.at(15, 10, d1); g.quote(10000); g.clos.v = 9900; await g.A.tick(); g.at(15, 16, d1); await g.A.tick();
    assert.equal((await g.pos()).length, 5, '10일선 위면 보유 · 5종목이 차면 새로 사지 않음'); assert.match(JSON.stringify(g.runs['lb-default'].payload.stat), /이미 5종목/);
    const d2 = g.next(d1, 1);
    g.at(15, 16, d2); g.quote(9150); g.clos.v = 8000; await g.A.tick();
    assert.equal((await g.pos()).length, 0, '10일선 위여도 −8% 이하면 전량 매도');
  } finally { await g.c.close(); }
});
test('쉬는 장 · 바탕 자료가 어제 것이 아님 · 내 테마를 못 읽음 → 사지 않고 이유를 남김', async () => {
  for (const [o, f, re] of [[{ mkt: -1 }, () => {}, /20일선보다/], [{}, g => { g.B.d = g.next(g.date0, -3); }, /바탕 자료가/], [{}, g => { g.B.themes = null; }, /내 테마를 읽지 못해/]]) {
    const g = await rig(o);
    try { f(g); g.at(15, 10); g.quote(10000); await g.A.tick(); assert.equal((await g.pos()).length, 0); assert.match(JSON.stringify(g.runs['lb-default'] || {}), re); } finally { await g.c.close(); }
  }
});
test('내 테마를 우선해 묶고, 다른 전략이 산 종목은 건너뛰며 합치지 않음', async () => {
  const g = await rig({ others: ['tfamt-default'] });
  try {
    g.B.themes = [{ name: '내것', codes: ['111110', '111112', '111113', '222220', '222221'] }];
    g.at(15, 10); g.quote(10000); await g.A.tick();
    const by = Object.fromEntries((await g.pos()).map(p => [p.code, p.plan.tag]));
    assert.equal(by['111111'], 'TF'); const L = Object.keys(by).filter(c => by[c] === 'LB').sort(); assert.ok(L.includes('111110') && L.includes('111112') && !L.includes('111113'), JSON.stringify(by));
  } finally { await g.c.close(); }
});
