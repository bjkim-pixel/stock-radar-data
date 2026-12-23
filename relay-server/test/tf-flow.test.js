'use strict';
/* 오늘의 종목 표 추종(F 52주 신고가 · 거래대금 신기록): 15:10 표에 든 종목을 시장가 매수(기본 매도계획 · 손절 −5%),
   19:40 다시 보고 NXT 거래 종목만 지정가, 이미 보유한 종목은 겹쳐 사지 않음 */
const test = require('node:test');
const assert = require('node:assert/strict');
const ST = require('../auto-strategy');
const TF = require('../tf');
const { createAuto } = require('../auto');
const { fakeDb, boot } = require('./paper-harness');
const MIN = 60e3, DAY = 86400e3;

test('순수 함수: 표 계산(신고가 · 52주/20일 최고거래대금 · 거래대금 큰 순 상위 N)', () => {
  const rows = Array.from({ length: 20 }, (_, i) => ({ code: String(i).padStart(6, '0'), name: 'S' + i, sector: 'IT', high_period: 1000 }));
  const qm = new Map(rows.map((r, i) => [r.code, { price: i < 12 ? 1000 + i : 900, amt: (i + 1) * 1e9 }]));
  const hist = new Map(rows.map((r, i) => [r.code, { a250: i % 2 ? 5e9 : 1e12, c250: 200, a20: 3e9, c20: i === 19 ? 19 : 20 }]));
  const T = TF.tables(rows, qm, hist);
  assert.equal(T.nh.length, 10, '신고가 12종목 중 거래대금 상위 10');
  assert.equal(T.nh[0].code, '000011');
  assert.ok(T.a52.every(x => +x.code % 2 === 1 && x.amt > 5e9));
  assert.ok(!T.a20.some(x => x.code === '000019'), '20일 이력이 모자라면 제외');
  assert.equal(T.a20.length, 15);
  const P = TF.picksOf(T, 'amt');
  assert.ok(P.find(x => x.code === '000017').tags.length === 2, '두 표에 모두 든 종목은 한 줄 · 태그 2개');
  assert.equal(TF.histOk(new Map(), rows), false);
});

async function rig({ hold = false, ma = {}, chg = {} } = {}) {
  const db = fakeDb();
  for (const c of ['111111', '222222', '333333']) db.t.stocks.set(c, { code: c, nxt_ok: c !== '333333', security_type: 'STOCK' });
  const c = await boot(db, {});
  const runs = {}, cfg = { main: { on: true, liveOn: true, perStockKrw: 1000000 } }, sent = [];
  const kst = () => { const d = new Date(c.st.clock + 9 * 3600e3); return { date: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() }; };
  const mkI = id => { const b = ST.BUILTIN.find(x => x.id === id); const v = ST.validate('intraday', { ...ST.defaults('intraday'), ...b.preset }); assert.ok(v.val, JSON.stringify(v.errs)); return { id, name: b.name, version: 1, enabled: true, params: v.val, letter: 'A' }; };
  const I = mkI('tfamt-default');
  const C = { id: 'closing-default', version: 1, enabled: false, params: ST.defaults('closing') };
  I.T = ST.timesOf(I.params, C.params);
  const strategies = { pair: async () => ({ I, C, T: I.T }), actives: async () => ({ Is: I.enabled ? [I] : [], C }), list: async () => [I, C], byId: async id => (id === I.id ? I : null), isMissing: () => false };
  const date0 = kst().date, isWk = d => { const w = new Date(`${d}T00:00:00Z`).getUTCDay(); return w !== 0 && w !== 6; };
  const prevTD = d => { let x = Date.parse(d + 'T00:00:00Z') - DAY; while (!isWk(new Date(x).toISOString().slice(0, 10))) x -= DAY; return new Date(x).toISOString().slice(0, 10); };
  // 111111: 20일 최고 거래대금 돌파 · 222222: 지금은 못 넘고 저녁엔 넘음(NXT 가능) · 333333: 저녁에 넘지만 NXT 불가 · 444444: 해당 없음
  const amt = { '111111': 50e9, '222222': 5e9, '333333': 5e9, '444444': 1e9 };
  const A = createAuto({
    strategies,
    sbGet: async p => {
      if (p.startsWith('auto_config')) { const k = (p.match(/key=eq\.(\w+)/) || [])[1]; return cfg[k] ? [{ key: k, value: JSON.parse(JSON.stringify(cfg[k])) }] : []; }
      if (p.startsWith('auto_runs')) return runs.r ? [JSON.parse(JSON.stringify(runs.r))] : [];
      if (p.startsWith('v_screener?select=code,name,sector,high_period')) return p.includes('offset=0') ? Object.keys(amt).map(code => ({ code, name: 'N' + code, sector: 'IT', high_period: 99999, ma60: ma[code] ? ma[code][0] : 9000, ma120: ma[code] ? ma[code][1] : 8000 })) : [];
      if (p.startsWith('rpc/tf_hist')) return Object.keys(amt).map(code => ({ code, a250: 1e12, c250: 250, a20: 10e9, c20: 20 }));
      if (p.startsWith('stocks?select=code,nxt_ok')) return [...db.t.stocks.values()].map(s => ({ code: s.code, nxt_ok: s.nxt_ok }));
      if (p.startsWith('daily_price?select=trade_date')) return [{ trade_date: prevTD(kst().date) }];
      return [];
    },
    sbWrite: async (p, m, b) => { b.forEach(x => { if (p.startsWith('auto_runs')) runs.r = JSON.parse(JSON.stringify(x)); else if (x && x.key) cfg[x.key] = JSON.parse(JSON.stringify(x.value)); }); },
    sendTelegram: async t => sent.push(t), kstNow: kst, isTradingDay: () => true, now: () => c.st.clock, prevTradingDay: prevTD,
    paper: c.t.paper, getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: 50 }), loadChart: async () => Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_net: 0 })),
    pbQuotes: async codes => codes.map(code => ({ code, name: 'N' + code, price: 10000, open: 9900, high: 10100, low: 9800, changePct: chg[code] == null ? 1 : chg[code], vol: 1e5, amt: amt[code] })),
    livePool: async () => [], fetchFlow: async () => ({ fq: -100, oq: -100 }), fetchPower: async () => ({ pgQty: -1 }), fetchCttr: async () => ({ cttr: 50 }), marketState: async () => null, marketIdx: async () => ({ 코스피: 0.2, 코스닥: 0.1 }),
  });
  const at = (hh, mm) => { c.st.clock = Date.parse(`${date0}T00:00:00+09:00`) + (hh * 60 + mm) * MIN; };
  const quote = p => { const st = c.st; st.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 100]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 100]); st.low = Math.min(st.low, p); st.high = Math.max(st.high, p); };
  return { c, A, runs, sent, at, quote, amt, I };
}

test('15:10 표에 든 종목을 수급·체결강도와 상관없이 시장가 매수 · 기본 매도계획 · 손절 −5% → 19:40 NXT 종목만 추가', async () => {
  const { c, A, runs, at, quote, amt } = await rig();
  try {
    at(15, 10); quote(10000);
    await A.tick();
    let P = runs.r && runs.r.payload;
    assert.ok(P, '오늘 기록');
    assert.deepEqual(P.picks.map(p => p.code), ['111111'], JSON.stringify(P.stat));
    assert.ok(P.picks[0].reasons[0].includes('20영업일 최고거래대금 돌파 1위'), P.picks[0].reasons.join('|'));
    const o = P.orders && P.orders['111111'];
    assert.ok(o && o.plan, JSON.stringify({ o: P.orders, log: (P.log || []).map(x => x.text) }).slice(0, 1500));
    assert.equal(o.plan.tag, 'TF');
    assert.ok(o.plan.stopPct === 5, JSON.stringify(o.plan));
    assert.ok(o.plan.steps.length >= 2, '기본 매도계획(새 방식) 분할 익절');
    // 저녁: 222222·333333 도 표에 들어오지만 333333 은 NXT 불가
    amt['222222'] = 20e9; amt['333333'] = 20e9;
    at(19, 41); quote(10000);
    await A.tick();
    P = runs.r.payload;
    assert.ok(P.orders['222222'], JSON.stringify({ picks: P.picks.map(p => p.code), log: (P.log || []).map(x => x.text) }));
    assert.ok(!P.orders['333333'], 'NXT 불가 종목은 저녁에 사지 않음');
    assert.ok(P.picks.find(p => p.code === '222222').tf.eve);
  } finally { await c.close(); }
});

test('F(52주 신고가 돌파)는 오늘의 종목 52주 신고가 표 추종으로 바뀌었음', () => {
  const b = ST.BUILTIN.find(x => x.id === 'newhigh-default'), v = ST.validate('intraday', { ...ST.defaults('intraday'), ...b.preset }).val;
  assert.equal(v.selector, 'tf'); assert.equal(v.tfLists, 'nh'); assert.equal(v.selectAt, '15:10'); assert.equal(v.stopPct, 5); assert.equal(v.tpStyle, 'r');
  assert.equal(ST.timesOf(v, ST.defaults('closing')).eve, 19 * 60 + 40);
});

test('거래대금 신기록(K): 정배열(현재가>60일선>120일선) · 당일 상승만 산다, F 는 조건 없음 (2026-12-23)', async () => {
  const p = id => ST.validate('intraday', { ...ST.defaults('intraday'), ...ST.BUILTIN.find(x => x.id === id).preset }).val, K = p('tfamt-default'), F = p('newhigh-default');
  assert.equal(K.maTrend, true); assert.equal(K.tfUpOnly, true); assert.equal(F.maTrend, false); assert.equal(F.tfUpOnly, false);
  const x = { price: 100, ma60: 90, ma120: 80, chg: 1, amt: 100e8 };
  assert.equal(K.amtMinEok, 100); assert.equal(F.amtMinEok, 0); assert.match(TF.gate({ ...x, amt: 99e8 }, K), /거래대금 99억/);
  assert.equal(TF.gate(x, K), null);
  assert.match(TF.gate({ ...x, chg: 0 }, K), /당일 상승 아님/); assert.match(TF.gate({ ...x, chg: -5.5 }, K), /-5\.5%/); assert.match(TF.gate({ ...x, chg: null }, K), /읽지 못함/);
  assert.match(TF.gate({ ...x, ma120: 95 }, K), /정배열 아님/); assert.match(TF.gate({ ...x, price: 85 }, K), /정배열 아님/); assert.match(TF.gate({ ...x, ma120: null }, K), /확인 불가/);
  assert.equal(TF.gate({ price: 100, ma60: null, ma120: null, chg: -3 }, F), null);
  const { c, A, runs, at, quote, amt } = await rig({ ma: { '222222': [9000, 9500] }, chg: { '333333': -2 } });
  try {
    amt['222222'] = 40e9; amt['333333'] = 30e9;
    at(15, 10); quote(10000);
    await A.tick();
    assert.deepEqual(runs.r.payload.picks.map(z => z.code), ['111111'], '역배열·하락 종목은 빠짐');
    amt['444444'] = 20e9;
    at(19, 41); quote(10000);
    await A.tick();
    assert.ok(!runs.r.payload.orders['222222'] && !runs.r.payload.orders['333333'], '저녁 매수에도 같은 조건');
  } finally { await c.close(); }
});

test('전략을 꺼도 이미 산 종목은 보유 목록에 남고 손절이 그대로 걸린다 · 새로 사지 않는다 (2026-12-23)', async () => {
  const { c, A, runs, at, quote, amt, I } = await rig();
  I.kind = 'intraday';
  try {
    at(15, 10); quote(10000); await A.tick();
    assert.ok(runs.r.payload.orders['111111']);
    I.enabled = false; delete runs.r; amt['222222'] = 40e9;
    c.st.clock += DAY - 6 * 3600e3; quote(10000); await A.tick();   // 다음 날 오전
    assert.ok(!runs.r || !Object.keys(runs.r.payload.orders || {}).length, '새 매수 없음');
    const v = await A.uiState(null, 'paper'), p = (v.positions || []).find(x => x.code === '111111');
    assert.ok(p, '끈 전략의 보유 종목이 목록에 남음'); assert.equal(p.sid, 'tfamt-default'); assert.equal(p.strategy, '거래대금 신기록');
    quote(9900);
    const st = await c.t.paper.state(); const q = (st.positions || []).find(x => x.code === '111111');
    assert.ok(q && q.plan.stop > 0 && q.plan.stopPct === 5, '손절 계획 유지');
  } finally { await c.close(); }
});
