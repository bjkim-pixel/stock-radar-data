'use strict';
/* 주도주 추세(전략 F) 흐름: 09:30 선정(관찰 → 시세 판정 → 체결강도) → 시장가 매수 · 손절 −5% · +15/+30% 2분할 · 시장 필터 */
const test = require('node:test');
const assert = require('node:assert/strict');
const ST = require('../auto-strategy');
const { createAuto } = require('../auto');
const { fakeDb, boot } = require('./paper-harness');
const MIN = 60e3, DAY = 86400e3;

async function rig({ mktUp = true, price = 10100, cttr = 120, flow = { fq: 100, oq: 100 }, amt = 2e10 } = {}) {
  const db = fakeDb(); db.t.stocks.set('035420', { code: '035420', nxt_ok: false, security_type: 'STOCK' });
  const c = await boot(db, {});
  const runs = {}, cfg = { main: { on: true, liveOn: true, perStockKrw: 1000000 } }, sent = [];
  const kst = () => { const d = new Date(c.st.clock + 9 * 3600e3); return { date: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() }; };
  const v = ST.validate('intraday', { ...ST.defaults('intraday'), ...ST.BUILTIN.find(b => b.id === 'leader-default').preset, cttrMin: 80 }); assert.ok(v.val, JSON.stringify(v.errs));
  const I = { id: 'leader-default', name: '주도주 추세', version: 1, enabled: true, params: v.val, letter: 'A' };
  const C = { id: 'closing-default', version: 1, enabled: false, params: ST.defaults('closing') };
  I.T = ST.timesOf(I.params, C.params);
  const strategies = { pair: async () => ({ I, C, T: I.T }), actives: async () => ({ Is: [I], C }), list: async () => [I, C], byId: async id => (id === I.id ? I : null), isMissing: () => false };
  const date0 = kst().date, isWk = d => { const w = new Date(`${d}T00:00:00Z`).getUTCDay(); return w !== 0 && w !== 6; };
  const prevTD = d => { let x = Date.parse(d + 'T00:00:00Z') - DAY; while (!isWk(new Date(x).toISOString().slice(0, 10))) x -= DAY; return new Date(x).toISOString().slice(0, 10); };
  const prevD = prevTD(date0);
  const mk = Array.from({ length: 25 }, (_, i) => ({ trade_date: `d${i}`, index_close: i === 0 ? (mktUp ? 105 : 95) : 100 }));   // 최신순
  const A = createAuto({
    strategies,
    sbGet: async p => {
      if (p.startsWith('auto_config')) { const k = (p.match(/key=eq\.(\w+)/) || [])[1]; return cfg[k] ? [{ key: k, value: JSON.parse(JSON.stringify(cfg[k])) }] : []; }
      if (p.startsWith('auto_runs')) return runs.r ? [JSON.parse(JSON.stringify(runs.r))] : [];
      if (p.startsWith('market_daily')) return mk;
      if (p.startsWith('v_screener?select=code,name,sector,close,ma20')) return p.includes('offset=0') ? [
        { code: '035420', name: 'NAVER', sector: 'IT', close: 9800, ma20: 9500, ma60: 9000, pct_from_high: -2, trade_amount: 50e9, change_pct: 2, weight_per_share: 5, is_new_high: false },
        { code: '000660', name: '신고가종목', sector: 'IT', close: 8000, ma20: 8500, ma60: 9000, pct_from_high: 0, trade_amount: 60e9, change_pct: 1, weight_per_share: 1, is_new_high: true }] : [];
      if (p.startsWith('v_screener?select=trade_date')) return [{ trade_date: '2027-01-12' }];
      if (p.startsWith('v_screener')) return p.includes('offset=0') ? [{ code: '035420', close: 9800, ma60: 9310, ma120: 8820, sector: 'IT', rs20_pctl: 70 }] : [];
      if (p.startsWith('daily_price?select=trade_date')) return [{ trade_date: prevD }];
      return [];
    },
    sbWrite: async (p, m, b) => { b.forEach(x => { if (p.startsWith('auto_runs')) runs.r = JSON.parse(JSON.stringify(x)); else if (x && x.key) cfg[x.key] = JSON.parse(JSON.stringify(x.value)); }); },
    sendTelegram: async t => sent.push(t), kstNow: kst, isTradingDay: () => true, now: () => c.st.clock, prevTradingDay: prevTD,
    paper: c.t.paper, getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: cttr }), loadChart: async () => Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_net: 0, trade_date: new Date(Date.parse(date0 + 'T00:00:00Z') - (30 - i) * DAY).toISOString().slice(0, 10) })),
    pbQuotes: async codes => codes.map(code => ({ code, name: 'NAVER', price, open: price - 150, high: price, low: 9800, changePct: 3, vol: 4e5, amt })),
    livePool: async () => [], fetchFlow: async () => flow, fetchPower: async () => ({ pgQty: 100 }), fetchCttr: async () => ({ cttr }), marketState: async () => null, marketIdx: async () => ({ 코스피: 0.2, 코스닥: 0.1 }),
  });
  const at = (hh, mm) => { c.st.clock = Date.parse(`${date0}T00:00:00+09:00`) + (hh * 60 + mm) * MIN; };
  const quote = p => { const st = c.st; st.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 100]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 100]); st.low = Math.min(st.low, p); st.high = Math.max(st.high, p); };
  return { c, A, runs, sent, at, quote };
}

test('09:30 주도주(거래대금 상위) → 시장가 매수 · K 매도계획(−5% · +1R/중간/목표 · 러너 20%) · 신고가 종목은 관찰 제외', async () => {
  const { c, A, runs, at, quote } = await rig();
  try {
    at(9, 30); quote(10100);
    await A.tick();
    const P = runs.r && runs.r.payload;
    assert.ok(P, '오늘 기록');
    assert.deepEqual(P.picks.map(p => p.code), ['035420'], JSON.stringify(P.stat || P));
    assert.equal(P.stat.base, 1, '관찰 목록: 신고가 제외 1종목');
    assert.ok(P.picks[0].reasons.some(r => /주도주: 거래대금 1위/.test(r)), P.picks[0].reasons.join('|'));
    const o = P.orders && P.orders['035420'];
    if (process.env.DBG) console.log('P', JSON.stringify({ k: Object.keys(P), d: P.decision, o: P.orders, notice: P.notice, st: P.stat }).slice(0, 1800));
    assert.ok(o && o.plan, JSON.stringify(P.decision || P.stat));
    assert.equal(o.plan.tag, 'LD'); assert.equal(o.plan.stopPct, 5); assert.equal(o.plan.stop, 9600, '매수가 10,110 × 0.95 → 호가 내림(K 기준 −5%)');
    assert.equal(o.plan.steps.length, 4, JSON.stringify(o.plan.steps)); assert.deepEqual(o.plan.steps.map(s => s.p), [10620, 11120, 13000, 13000], 'K 기준: +1R 10,620 · 중간 11,120 · 목표 13,000 + 러너 13,000');
    assert.ok(o.plan.steps[3].runner, '러너 20%'); assert.ok(o.plan.ratchet && o.plan.ratchet.floorPct === 0.35, '손절 올리기'); assert.equal(o.plan.trail, 2);
    const pos = (await c.t.paper.state()).positions.find(p => p.code === '035420');
    assert.ok(pos && pos.qty > 0 && pos.sid === 'leader-default');
  } finally { await c.close(); }
});
test('체결강도가 기준(110) 미달이면 사지 않고 이유를 남김', async () => {
  const { c, A, runs, at, quote } = await rig({ cttr: 90 });
  try {
    at(9, 30); quote(10100); await A.tick();
    const P = runs.r && runs.r.payload;
    assert.deepEqual((P.picks || []).map(p => p.code), []);
    assert.ok(JSON.stringify(P).includes('체결강도 90%'), JSON.stringify(P.stat));
  } finally { await c.close(); }
});
test('시장 필터: 전일 코스피가 20일 평균 아래면 쉼', async () => {
  const r3 = await rig({ mktUp: false });
  try { r3.at(9, 30); r3.quote(10100); await r3.A.tick(); const P = r3.runs.r.payload; assert.deepEqual((P.picks || []).map(p => p.code), []); assert.match(P.stat.scanErr || '', /시장 필터/); } finally { await r3.c.close(); }
});

test('외국인·기관 순매도 또는 거래대금 100억 미만이면 사지 않고 이유를 남김', async () => {
  for (const o of [{ flow: { fq: 100, oq: -5 } }, { amt: 5e9 }]) {
    const { c, A, runs, at, quote } = await rig(o);
    try {
      at(10, 0); quote(10100);
      await A.tick();
      const P = runs.r && runs.r.payload;
      assert.ok(!(P && P.picks && P.picks.length), JSON.stringify(o));
    } finally { await c.close(); }
  }
});
