'use strict';
/* RS20 상위 추종(2026-12-30): 오늘의 종목 "RS20 상위" 표(상위 10)에 드는 종목을 15:10 시장가 매수(기본 매도계획 K · 손절 −5%),
   19:40 다시 보고 NXT 거래 종목만 추가 · 이미 보유한 종목은 겹쳐 사지 않음 · 기준가(rs20_base)를 못 읽거나 모자라면 사지 않음
   · 15:10 선정을 놓쳐 저녁에 처음 고른 새 전략도 19:40 자동 승인이 통과한다(승인 마감 roundDeadline = 그때부터 5분) */
const test = require('node:test');
const assert = require('node:assert/strict');
const ST = require('../auto-strategy');
const { createAuto } = require('../auto');
const { fakeDb, boot } = require('./paper-harness');
const MIN = 60e3, DAY = 86400e3;

async function rig({ baseFail = false, baseRows = null, quoteMax = null, stale = false } = {}) {
  const db = fakeDb();
  const codes = ['111111', '222222', '333333', '444444', '555555', '666666', '777777', '888888'];
  for (const c of codes) db.t.stocks.set(c, { code: c, nxt_ok: c !== '333333' && c !== '666666', security_type: 'STOCK' });
  const c = await boot(db, {});
  const runs = {}, cfg = { main: { on: true, liveOn: true, perStockKrw: 1000000 } }, sent = [];
  const kst = () => { const d = new Date(c.st.clock + 9 * 3600e3); return { date: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() }; };
  const mkI = id => { const b = ST.BUILTIN.find(x => x.id === id); const v = ST.validate('intraday', { ...ST.defaults('intraday'), ...b.preset }); assert.ok(v.val, JSON.stringify(v.errs)); return { id, name: b.name, kind: 'intraday', version: 1, enabled: true, params: v.val, letter: 'S' }; };
  const I = mkI('rs20-default');
  const C = { id: 'closing-default', version: 1, enabled: false, params: ST.defaults('closing') };
  I.T = ST.timesOf(I.params, C.params);
  const strategies = { pair: async () => ({ I, C, T: I.T }), actives: async () => ({ Is: I.enabled ? [I] : [], C }), list: async () => [I, C], byId: async id => (id === I.id ? I : null), isMissing: () => false };
  const date0 = kst().date, isWk = d => { const w = new Date(`${d}T00:00:00Z`).getUTCDay(); return w !== 0 && w !== 6; };
  const prevTD = d => { let x = Date.parse(d + 'T00:00:00Z') - DAY; while (!isWk(new Date(x).toISOString().slice(0, 10))) x -= DAY; return new Date(x).toISOString().slice(0, 10); };
  // 시세: [현재가, 오늘 누적 거래대금] — 20거래일 전 종가는 모두 10000
  const Q = {
    '111111': [12000, 50e9],   // ret20 +20%
    '222222': [11500, 20e9],   // +15%
    '333333': [11200, 20e9],   // +12% · NXT 불가(15:10 에는 사고, 저녁엔 이미 보유라 대상 아님)
    '444444': [10000, 5e8],    // +0% · 15:10 거래대금 5억(풀 탈락) → 저녁에 200억으로 늘면 새 후보(백분위 0) · NXT 가능
    '555555': [10800, 30e9],   // +8%
    '666666': [12500, 5e8],    // +25% · 15:10 거래대금 5억(탈락) → 저녁에 200억으로 늘면 표에 들지만 NXT 불가
    '777777': [10000, 30e9],   // 20거래일 전 종가 없음 → 유니버스에서 빠짐
    '888888': [10400, 30e9],   // +4%
  };
  const baseAll = codes.filter(x => x !== '777777').map(code => ({ code, base_date: '2026-12-01', close_20: 10000 }));
  const baseList = baseRows != null ? baseRows(baseAll) : baseAll;
  let qMax = quoteMax;
  const A = createAuto({
    strategies,
    sbGet: async p => {
      if (p.startsWith('auto_config')) { const k = (p.match(/key=eq\.(\w+)/) || [])[1]; return cfg[k] ? [{ key: k, value: JSON.parse(JSON.stringify(cfg[k])) }] : []; }
      if (p.startsWith('auto_runs')) return runs.r ? [JSON.parse(JSON.stringify(runs.r))] : [];
      if (p.startsWith('v_screener?select=code,name,sector,high_period')) return p.includes('offset=0') ? codes.map(code => ({ code, name: 'N' + code, sector: 'IT', high_period: 99999, market_cap: 2e11, ma60: 9000, ma120: 8000 })) : [];
      if (p.startsWith('rpc/rs20_base')) { if (baseFail) throw new Error('rpc/rs20_base 404 PGRST202'); return baseList; }
      if (p.startsWith('stocks?select=code,nxt_ok')) return [...db.t.stocks.values()].map(s => ({ code: s.code, nxt_ok: s.nxt_ok }));
      if (p.startsWith('daily_price?select=trade_date')) return [{ trade_date: stale ? '2026-12-23' : prevTD(kst().date) }];
      return [];
    },
    sbWrite: async (p, m, b) => { b.forEach(x => { if (p.startsWith('auto_runs')) runs.r = JSON.parse(JSON.stringify(x)); else if (x && x.key) cfg[x.key] = JSON.parse(JSON.stringify(x.value)); }); },
    sendTelegram: async t => sent.push(t), kstNow: kst, isTradingDay: () => true, now: () => c.st.clock, prevTradingDay: prevTD,
    paper: c.t.paper, getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: 50 }), loadChart: async () => Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_net: 0 })),
    pbQuotes: async list => { const L = qMax == null ? list : list.slice(0, qMax); return L.map(code => ({ code, name: 'N' + code, price: Q[code][0], open: Q[code][0] - 100, high: Q[code][0] + 100, low: Q[code][0] - 200, changePct: 1, vol: 1e5, amt: Q[code][1] })); },
    livePool: async () => [], fetchFlow: async () => ({ fq: -100, oq: -100 }), fetchPower: async () => ({ pgQty: -1 }), fetchCttr: async () => ({ cttr: 50 }), marketState: async () => null, marketIdx: async () => ({ 코스피: 0.2, 코스닥: 0.1 }),
  });
  const at = (hh, mm) => { c.st.clock = Date.parse(`${date0}T00:00:00+09:00`) + (hh * 60 + mm) * MIN; };
  const quote = p => { const st = c.st; st.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 100]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 100]); st.low = Math.min(st.low, p); st.high = Math.max(st.high, p); };
  return { c, A, runs, sent, at, quote, Q, I, setQMax: v => { qMax = v; } };
}

test('15:10 RS20 상위 표에 든 종목만 시장가 매수 · K 매도계획(태그 RS · 손절 −5% · 분할) → 19:40 NXT 종목만 추가', async () => {
  const { c, A, runs, sent, at, quote, Q } = await rig();
  try {
    at(15, 10); quote(12000);
    await A.tick();
    let P = runs.r && runs.r.payload;
    assert.ok(P, '오늘 기록');
    assert.deepEqual(P.picks.map(p => p.code), ['111111', '222222', '333333', '555555', '888888'], JSON.stringify(P.stat));
    assert.equal(P.stat.rs20, true); assert.equal(P.stat.pool, 8); assert.equal(P.stat.base, 5); assert.equal(P.stat.hist, 7); assert.equal(P.stat.mktN, 7); assert.equal(P.stat.mkt, 12);
    const p1 = P.picks[0];
    assert.equal(p1.rs.rs20Pctl, 83.3); assert.equal(p1.rs.rs20VsMkt, 8);   // 20 − 평균 12(666666 +25% 가 가장 강하지만 15:10 풀 탈락)
    assert.ok(p1.reasons[0].includes('RS20 상위 16.7%'), p1.reasons.join('|'));
    assert.ok(p1.reasons[0].includes('시장 대비 +8.00%p'), p1.reasons.join('|'));
    assert.equal(p1.rs.close20, 10000); assert.equal(p1.rs.baseDate, '2026-12-01');
    const o = P.orders && P.orders['111111'];
    assert.ok(o && o.plan, JSON.stringify({ o: P.orders, log: (P.log || []).map(x => x.text) }).slice(0, 1500));
    assert.equal(o.plan.tag, 'RS');
    assert.equal(o.plan.stopPct, 5);
    assert.ok(o.plan.steps.length >= 1, 'K 매도계획(새 방식) 단계 매도: ' + JSON.stringify(o.plan)); assert.ok(o.plan.target > 0, JSON.stringify(o.plan));
    assert.ok(sent.some(t => /RS20 상위 33\.3% \(시장 대비 \+3\.00%p/.test(t)), sent.join('\n').slice(0, 800));
    assert.ok(runs.r.payload.noticeSent, '알림 전송');
    // 저녁: 444444 · 666666 이 거래대금 200억으로 늘어 표에 새로 든다 → 666666 은 NXT 불가, 444444 만 삼
    Q['444444'][1] = 20e9; Q['666666'][1] = 20e9;
    at(19, 41); quote(12000);
    await A.tick();
    P = runs.r.payload;
    assert.ok(P.orders['444444'], JSON.stringify({ picks: P.picks.map(p => p.code), log: (P.log || []).map(x => x.text) }));
    assert.ok(!P.orders['666666'], 'NXT 불가 종목은 저녁에 사지 않음');
    const e = P.picks.find(p => p.code === '444444');
    assert.ok(e && e.rs.eve, '저녁 후보 표시');
    assert.ok(!P.picks.some(p => p.code === '111111' && !p.closed), '이미 보유한 종목은 다시 후보에 없음');
  } finally { await c.close(); }
});

test('rs20_base(20거래일 전 종가)를 읽지 못하면 아무것도 사지 않고 이유를 남긴다', async () => {
  const { c, A, runs, at, quote } = await rig({ baseFail: true });
  try {
    at(15, 10); quote(12000);
    await A.tick();
    const P = runs.r && runs.r.payload;
    assert.ok(P, '기록은 남음');
    assert.deepEqual(P.picks, []);
    assert.match(P.stat.scanErr || '', /rs20_base/);
    assert.ok(!Object.keys(P.orders || {}).length, '주문 없음');
  } finally { await c.close(); }
});

test('기준가를 절반 넘게 못 읽거나(rs20_base) 시세를 절반 넘게 못 읽으면 사지 않는다', async () => {
  const r1 = await rig({ baseRows: all => all.slice(0, 2) });   // 8종목 중 2종목만
  try {
    r1.at(15, 10); r1.quote(13000); await r1.A.tick();
    const P = r1.runs.r && r1.runs.r.payload;
    assert.deepEqual(P.picks, []);
    assert.match(P.stat.scanErr || '', /절반 넘게 못 읽어/);
    assert.ok(!Object.keys(P.orders || {}).length);
  } finally { await r1.c.close(); }
  const r2 = await rig({ quoteMax: 3 });   // 8종목 중 3종목만 시세
  try {
    r2.at(15, 10); r2.quote(13000); await r2.A.tick();
    const P = r2.runs.r && r2.runs.r.payload;
    assert.deepEqual(P.picks, []);
    assert.match(P.stat.scanErr || '', /시세를 절반 넘게 못 읽어/);
    assert.ok(!Object.keys(P.orders || {}).length);
  } finally { await r2.c.close(); }
});

test('일봉이 밀렸으면(어제 자료 없음) 사지 않고 이유를 남긴다', async () => {
  const { c, A, runs, at, quote } = await rig({ stale: true });
  try {
    at(15, 10); quote(12000);
    await A.tick();
    const P = runs.r && runs.r.payload;
    assert.deepEqual(P.picks, []);
    assert.match(P.stat.scanErr || '', /일봉이 .*까지만/);
    assert.ok(!Object.keys(P.orders || {}).length);
  } finally { await c.close(); }
});

test('15:10 선정을 놓친 새 전략이 19:40 에 처음 돌아도 자동 승인이 통과한다(승인 마감 = 19:40 + 5분)', async () => {
  const { c, A, runs, sent, at, quote, Q } = await rig();
  try {
    // 15:10 회차를 건너뛰고 저녁에 처음 돌린다: 444444 · 666666 은 거래대금이 이미 커서 표에 들고, 666666 은 NXT 불가
    Q['444444'][1] = 20e9; Q['666666'][1] = 20e9;
    at(19, 41); quote(12000);
    await A.tick();
    const P = runs.r && runs.r.payload;
    assert.ok(P, '오늘 기록');
    assert.deepEqual(P.picks.map(p => p.code), ['111111', '222222', '555555', '888888', '444444'], JSON.stringify(P.picks.map(p => p.code)));
    assert.equal(P.roundDeadline, 19 * 60 + 41 + 5, '저녁 첫 선정의 승인 마감은 그때부터 5분(19:46)');
    assert.equal(runs.r.status, 'approved', '자동 승인이 15:15 마감에 막히지 않고 통과: ' + JSON.stringify(runs.r.status));
    assert.ok(Object.keys(P.orders || {}).length >= 5, JSON.stringify(Object.keys(P.orders || {})));
    assert.ok((P.log || []).some(l => /승인 마감 19:46/.test(l.text || '')), JSON.stringify((P.log || []).map(l => l.text)));
    assert.ok(sent.some(t => /1\. N111111/.test(t)), sent.join('\n').slice(0, 600));
  } finally { await c.close(); }
});
