'use strict';
/* 당일 주도주(wl.js): 15:10 무게/주식수 상위 · 시장 조건 · 겹침 제외 → 15:15 10일선 이탈·−10%·20거래일 매도 */
const test = require('node:test');
const assert = require('node:assert/strict');
const ST = require('../auto-strategy');
const WL = require('../wl');
const { createAuto } = require('../auto');
const { fakeDb, boot } = require('./paper-harness');
const MIN = 60e3, DAY = 86400e3;

test('순수 함수: 시장 조건 · 무게 순위 · 매도 판정', () => {
  const H = r => Array.from({ length: 30 }, () => ({ r }));
  assert.equal(WL.market(H(1), 1).on, true); assert.equal(WL.market(H(-1), -1).on, false); assert.equal(WL.market(H(1), -30).on, false);
  assert.equal(WL.market(H(1).slice(0, 10), 1).on, null, '자료 부족');
  const rows = ['A', 'B', 'C', 'D', 'E', 'F'].map(code => ({ code, name: code, close: 10000, market_cap: 1e12 })); rows[5].name = '삼성우';
  const q = (code, changePct, vol) => ({ code, price: 10000 * (1 + changePct / 100), changePct, vol, amt: vol * 10000 });
  const qm = new Map([q('A', 5, 1e6), q('B', 10, 1e6), q('C', 29, 9e6), q('D', -3, 9e6), q('E', 6, 9e6), q('F', 9, 9e6)].map(x => [x.code, x]));
  rows[4].market_cap = 5e12;
  assert.deepEqual(WL.rank(rows, qm, { ...WL.DEF, capMaxEok: 30000 }).map(x => x.code), ['B', 'A'], '상한가 근처·하락·시총 상한·우선주 제외, 무게 큰 순');
  const wl = ST.BUILTIN.find(x => x.id === 'wl-default').preset; assert.equal(wl.capMaxEok, 0, '시총 3조 상한 해제(2026-12-23)');
  assert.deepEqual(WL.rank(rows, qm, { ...WL.DEF, capMaxEok: wl.capMaxEok }).map(x => x.code).sort(), ['A', 'B', 'E'], '5조 종목도 대상');
  const c = Array.from({ length: 12 }, () => 100);
  assert.equal(WL.exitCheck({ closes: c, price: 101, avg: 100, held: 3 }).sell, false);
  assert.equal(WL.exitCheck({ closes: c, price: 99, avg: 98, held: 3 }).sell, true, '10일선 아래');
  assert.match(WL.exitCheck({ closes: c.map(() => 50), price: 89, avg: 100, held: 3 }).why, /손절/);
  assert.match(WL.exitCheck({ closes: c, price: 120, avg: 100, held: 20 }).why, /20거래일/);
  assert.equal(WL.exitCheck({ closes: [100], price: 120, avg: 100, held: 1 }).sell, null);
});

async function rig({ mkt = 1, others = [], secs = {}, secD = -1, post = false } = {}) {
  const db = fakeDb(), codes = ['111111', '222222', '333333', '444444', '555555'];
  const extra = ['가', '나', '다', '라', '마', 'IT'].flatMap((s, i) => Array.from({ length: 5 }, (_, k) => ({ code: `9${i}000${k}`, sector: s })));   // 업종 순위용(오늘 하락이라 매수 대상 아님)
  for (const c of codes) db.t.stocks.set(c, { code: c, nxt_ok: true, security_type: 'STOCK' });
  const c = await boot(db, post ? {} : { clock: Date.parse('2026-12-29T10:00:00+09:00') }), runs = {}, cfg = { main: { on: true, liveOn: true, perStockKrw: 1000000 } }, sent = [];   // 기본 2026-12-29(기존 보유의 15:15 10일선 매도 검증) · post 2027-01-13(통일 뒤 매수)
  const kst = () => { const d = new Date(c.st.clock + 9 * 3600e3); return { date: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() }; };
  const mkI = (id, letter) => { const b = ST.BUILTIN.find(x => x.id === id), v = ST.validate('intraday', { ...ST.defaults('intraday'), ...b.preset }); assert.ok(v.val, JSON.stringify(v.errs)); return { id, name: b.name, version: 1, enabled: true, params: v.val, letter }; };
  const offAll = { v: false };
  const C = { id: 'closing-default', version: 1, enabled: false, params: ST.defaults('closing') };
  const Is = [...others.map((id, i) => mkI(id, 'AB'[i])), mkI('wl-default', 'L')]; Is.forEach(I => { I.T = ST.timesOf(I.params, C.params); });
  const strategies = { pair: async () => ({ I: Is[0], C, T: Is[0].T }), actives: async () => ({ Is: offAll.v ? [] : Is, C }), list: async () => [...Is, C], byId: async id => { const I = Is.find(x => x.id === id); return I ? { kind: 'intraday', ...I } : null; }, isMissing: () => false };
  const date0 = kst().date, isWk = d => { const w = new Date(`${d}T00:00:00Z`).getUTCDay(); return w !== 0 && w !== 6; };
  const step = (d, s) => { let x = Date.parse(d + 'T00:00:00Z') + s * DAY; while (!isWk(new Date(x).toISOString().slice(0, 10))) x += s * DAY; return new Date(x).toISOString().slice(0, 10); };
  // 회전율 순서: 111111 > 222222 > 333333 > 444444(거래대금 미달) · 555555 하락
  const Q = { '111111': [5, 3e6], '222222': [5, 2e6], '333333': [5, 1e6], '444444': [5, 9e5], '555555': [-2, 9e6] }, px = { v: 10000 }, clos = { v: 9000 };
  const A = createAuto({
    strategies,
    sbGet: async p => {
      if (p.startsWith('auto_config')) { const k = (p.match(/key=eq\.(\w+)/) || [])[1]; return cfg[k] ? [{ key: k, value: JSON.parse(JSON.stringify(cfg[k])) }] : []; }
      if (p.startsWith('auto_runs')) return Object.values(runs).filter(r => !/strategy_id=eq/.test(p) || p.includes(r.strategy_id)).map(r => JSON.parse(JSON.stringify(r)));
      if (p.startsWith('v_screener?select=code,name,sector,high_period')) return p.includes('offset=0') ? codes.map(code => ({ code, name: 'N' + code, sector: secs[code] || 'IT', high_period: 99999, ma60: 9000, ma120: 8000, close: 10000, market_cap: 1e12 })).concat(extra.map(e => ({ ...e, name: 'N' + e.code, high_period: 99999, close: 10000, market_cap: 1e12 }))) : [];
      if (p.startsWith('rpc/wl_sec')) return ['IT', '가', '나', '다', '라', '마'].map((sector, i) => ({ sector, s: 0.5 - i * 0.1, days: 19, last_d: step(kst().date, secD) }));
      if (p.startsWith('rpc/tf_hist')) return codes.concat(extra.map(e => e.code)).map(code => ({ code, a250: 1e15, c250: 250, a20: code === '111111' ? 1e9 : 1e14, c20: 20 }));   // 111111 만 20일 최고 거래대금 돌파
      if (p.startsWith('rpc/wl_mkt')) { let d = kst().date; const L = []; for (let i = 0; i < 30; i++) { d = step(d, -1); L.unshift({ trade_date: d, r: mkt }); } return L; }
      if (p.startsWith('stocks?select=code,nxt_ok')) return [...db.t.stocks.values()].map(s => ({ code: s.code, nxt_ok: s.nxt_ok }));
      if (p.startsWith('daily_price?select=trade_date')) return [{ trade_date: step(kst().date, -1) }];
      if (p.startsWith('daily_price?select=code,trade_date,close')) return p.includes('offset=0') ? codes.filter(x => p.includes(x)).flatMap(code => Array.from({ length: 15 }, (_, i) => ({ code, trade_date: String(i), close: clos.v }))) : [];
      return [];
    },
    sbWrite: async (p, m, b) => { b.forEach(x => { if (p.startsWith('auto_runs')) runs[x.strategy_id] = JSON.parse(JSON.stringify(x)); else if (x && x.key) cfg[x.key] = JSON.parse(JSON.stringify(x.value)); }); },
    sendTelegram: async t => sent.push(t), kstNow: kst, isTradingDay: d => (d ? isWk(d) : true), now: () => c.st.clock, prevTradingDay: d => step(d, -1),
    paper: c.t.paper, getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: 50 }), loadChart: async () => Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_net: 0 })),
    pbQuotes: async L => L.map(code => Q[code] ? ({ code, name: 'N' + code, price: px.v, open: 9900, high: 10100, low: 9800, changePct: Q[code][0], vol: Q[code][1], amt: code === '444444' ? 1e9 : 2e10 }) : { code, name: 'N' + code, price: 9900, open: 9900, high: 10000, low: 9800, changePct: -0.1, vol: 1e5, amt: 1e9 }),
    livePool: async () => [], fetchFlow: async () => ({ fq: -100, oq: -100 }), fetchPower: async () => ({ pgQty: -1 }), fetchCttr: async () => ({ cttr: 50 }), marketState: async () => null, marketIdx: async () => ({ 코스피: 0.2, 코스닥: 0.1 }),
  });
  const at = (hh, mm, d = date0) => { c.st.clock = Date.parse(`${d}T00:00:00+09:00`) + (hh * 60 + mm) * MIN; };
  const quote = p => { const st = c.st; px.v = p; st.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 1000]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 1000]); st.low = Math.min(st.low || p, p); st.high = Math.max(st.high || p, p); };
  return { off: () => { offAll.v = true; }, cfg, c, A, runs, sent, at, quote, clos, date0, next: step, pos: async () => ((await c.t.paper.state()).positions || []).filter(p => p.qty > 0) };
}

test('시장이 20일선 위면 무게 큰 순으로 100만원씩 매수 · 거래대금 미달·하락 제외 → 다음 날 10일선 이탈이면 전량 매도', async () => {
  const g = await rig();
  try {
    g.at(15, 10); g.quote(10000); await g.A.tick();
    const P = g.runs['wl-default'].payload;
    assert.deepEqual(P.picks.map(p => p.code), ['111111', '222222', '333333'], JSON.stringify(P.stat));
    let ps = await g.pos(); assert.equal(ps.length, 3, JSON.stringify(P.orders).slice(0, 800));
    assert.ok(ps.every(p => p.plan.tag === 'WL' && p.plan.sid === 'wl-default' && p.plan.closeStop === undefined && p.plan.stopPct === 5 && p.plan.steps.length === 4 && p.plan.steps.some(s => s.runner) && p.plan.ratchet && p.qty >= 95 && p.qty <= 100), JSON.stringify(ps[0]));
    g.at(15, 16); g.quote(8900); g.clos.v = 9900; await g.A.tick();
    assert.equal((await g.pos()).length, 3, '매수 당일은 팔지 않음');
    const d1 = g.next(g.date0, 1);
    g.at(15, 16, d1); g.quote(10000); g.clos.v = 9900; await g.A.tick(); assert.equal((await g.pos()).length, 3, '10일선 위면 보유');
    const d2 = g.next(d1, 1);
    g.at(15, 16, d2); g.quote(9800); g.clos.v = 9900; await g.A.tick();
    assert.equal((await g.pos()).length, 0, '10일선 아래면 전량 매도'); assert.ok(g.sent.some(t => /15:15 매도/.test(t)));
  } finally { await g.c.close(); }
});

test('2026-12-30 이후 매수는 K 매도계획으로만 — 15:15 10일선·−10%· 20거래일 규칙을 쓰지 않고 손절선 위면 보유', async () => {
  const g = await rig({ post: true });
  try {
    g.at(15, 10); g.quote(10000); await g.A.tick();
    assert.equal((await g.pos()).length, 3);
    const d1 = g.next(g.date0, 1);
    // 다음 날 15:16 — 현재가 9,700 < 10일선(9×9,900+9,700)/10=9,880 이지만 K 손절선(9,500) 위
    g.at(15, 16, d1); g.quote(9700); g.clos.v = 9900; await g.A.tick();
    assert.equal((await g.pos()).length, 3, '10일선 아래여도 K 손절선 위 → 보유');
    assert.ok(!g.sent.some(t => /15:15 매도/.test(t)), '15:15 매도 없음');
    const d25 = g.next(d1, 24);   // 20거래일이 지나도 K 계획 전에는 보유, −10%(9,500) 아래면 손절
    g.at(15, 16, d25); g.quote(9700); g.clos.v = 9900; await g.A.tick();
    assert.equal((await g.pos()).length, 3, '20거래일이 지나도 K 계획 전에는 보유');
    g.at(15, 18, d25); g.quote(9400); await g.c.t.paper.tick();
    assert.equal((await g.pos()).length, 0, 'K 손절 −5% 아래 → 전량 손절');
  } finally { await g.c.close(); }
});

test('시장이 20일선 아래면 쉬고 이유를 남김', async () => {
  const g = await rig({ mkt: -1 });
  try {
    // 오늘 평균은 +이지만 지수는 20일선 아래
    g.at(15, 10); g.quote(10000); await g.A.tick();
    const P = g.runs['wl-default'] && g.runs['wl-default'].payload;
    assert.equal(((P && P.picks) || []).length, 0); assert.equal((await g.pos()).length, 0);
    assert.match(JSON.stringify(P || {}), /20일선보다/);
  } finally { await g.c.close(); }
});

test('오늘의 종목 추종 전략이 사는 종목은 건너뛰고, 서로의 포지션을 합치지 않음', async () => {
  const g = await rig({ others: ['tfamt-default'] });
  try {
    g.at(15, 10); g.quote(10000); await g.A.tick();
    const by = Object.fromEntries((await g.pos()).map(p => [p.code, p.plan]));
    assert.deepEqual(Object.keys(by).sort(), ['111111', '222222', '333333'], JSON.stringify(Object.values(g.runs).map(r => [r.strategy_id, r.payload.orders])).slice(0, 1200));
    assert.equal(by['111111'].tag, 'TF'); assert.equal(by['222222'].tag, 'WL'); assert.equal(by['333333'].tag, 'WL');
    assert.ok(!g.runs['wl-default'].payload.picks.some(p => p.code === '111111'));
  } finally { await g.c.close(); }
});

test('전략을 꺼도 들고 있는 종목은 10일선 이탈 때 판다 · 새로 사지는 않음 · 보유 기록은 날이 바뀌어도 이어짐', async () => {
  const g = await rig();
  try {
    g.at(15, 10); g.quote(10000); await g.A.tick(); assert.equal((await g.pos()).length, 3);
    g.off();
    const d1 = g.next(g.date0, 1), d2 = g.next(d1, 1);
    g.at(10, 0, d1); g.quote(10300); await g.A.tick();
    g.at(15, 16, d1); g.quote(10000); g.clos.v = 9900; await g.A.tick(); assert.equal((await g.pos()).length, 3, '10일선 위면 보유');
    assert.equal(g.runs['wl-default'].payload.picks.length, 3, '새 선정 없음');
    g.at(15, 16, d2); g.quote(9800); g.clos.v = 9900; await g.A.tick();
    assert.equal((await g.pos()).length, 0, '꺼져 있어도 매도');
    g.at(15, 20, d2); await g.A.tick();
    const E = g.cfg.excursion, all = E.done.concat(Object.values(E.pos)); assert.equal(all.length, 3, JSON.stringify(E)); assert.ok(all.every(x => x.since === g.date0), JSON.stringify(all));
  } finally { await g.c.close(); }
});

test('업종 조건(2026-12-23): 20일 업종 1~5위 종목만 사고, 순위 자료가 오래되면 사지 않음', async () => {
  const mk = (sector, k, c) => Array.from({ length: k }, (_, i) => ({ code: sector + i, name: 'n', sector, c }));
  const rows = [...mk('A', 5, 0), ...mk('B', 5, 10), ...mk('C', 4, 20)], qm = new Map(rows.map(r => [r.code, { price: 100, changePct: r.c }]));
  const R = WL.sectorRank(rows, qm, [{ sector: 'A', s: 0.05, days: 19 }, { sector: 'B', s: 0, days: 19 }, { sector: 'C', s: 1, days: 19 }]);
  assert.deepEqual([...R], [['B', 1], ['A', 2]], '오늘 등락을 더해 순위 · 5종목 미만 업종 제외');
  const g = await rig({ secs: { '222222': '마' } });
  try {
    g.at(15, 10); g.quote(10000); await g.A.tick(); const P = g.runs['wl-default'].payload;
    assert.equal(P.stat.secs.length, 5, JSON.stringify(P.stat)); assert.ok(!P.picks.some(p => p.code === '222222')); assert.match(JSON.stringify(P), /업종 마 6위/);
  } finally { await g.c.close(); }
  const h = await rig({ secD: -2 });
  try { h.at(15, 10); h.quote(10000); await h.A.tick(); assert.equal((await h.pos()).length, 0); assert.match(JSON.stringify(h.runs['wl-default'].payload), /업종 순위 자료/); } finally { await h.c.close(); }
});
