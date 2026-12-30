'use strict';
/* 주도주 컵앤핸들(전략 H) 흐름: 15:10 선정(일봉 관찰 → 시세 판정) → 시장가 매수 · 손절 = 가짜하락 저점 −2% · +10% 뒤 트레일 10% · 시장 점수 휴식 */
const test = require('node:test');
const assert = require('node:assert/strict');
const ST = require('../auto-strategy');
const { createAuto } = require('../auto');
const { fakeDb, boot } = require('./paper-harness');
const MIN = 60e3, DAY = 86400e3;

async function rig({ score = 70, price = 10100, vol = 1.2e6, amt = 5e10 } = {}) {   // 70점(공격) = 국면 비중 100% — 여기선 매도계획 구조만 검증(2026-12-30 ③ 국면 비중: 중립 60점이면 70%로 줄어 수량이 달라진다)
  const db = fakeDb(); db.t.stocks.set('035420', { code: '035420', nxt_ok: false, security_type: 'STOCK' });
  const c = await boot(db, {});
  const runs = {}, cfg = { main: { on: true, liveOn: true, perStockKrw: 1000000 } }, sent = [];
  const kst = () => { const d = new Date(c.st.clock + 9 * 3600e3); return { date: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() }; };
  const v = ST.validate('intraday', { ...ST.defaults('intraday'), ...ST.BUILTIN.find(b => b.id === 'cuph-default').preset }); assert.ok(v.val, JSON.stringify(v.errs));
  const I = { id: 'cuph-default', name: '주도주 컵앤핸들', version: 1, enabled: true, params: v.val, letter: 'A' };
  const C = { id: 'closing-default', version: 1, enabled: false, params: ST.defaults('closing') };
  I.T = ST.timesOf(I.params, C.params);
  const strategies = { pair: async () => ({ I, C, T: I.T }), actives: async () => ({ Is: [I], C }), list: async () => [I, C], byId: async id => (id === I.id ? I : null), isMissing: () => false };
  const date0 = kst().date, isWk = d => { const w = new Date(`${d}T00:00:00Z`).getUTCDay(); return w !== 0 && w !== 6; };
  const prevTD = d => { let x = Date.parse(d + 'T00:00:00Z') - DAY; while (!isWk(new Date(x).toISOString().slice(0, 10))) x -= DAY; return new Date(x).toISOString().slice(0, 10); };
  const prevD = prevTD(date0);
  // 어제까지 일봉: 평범한 22일 → 기준봉(종가 10,000 · 무게 5 · 3,000억) → 가짜하락(저가 8,800) → 회복 근처(9,600)
  const days = []; { let x = Date.parse(prevD + 'T00:00:00Z'); while (days.length < 30) { const d = new Date(x).toISOString().slice(0, 10); if (isWk(d)) days.unshift(d); x -= DAY; } }
  const rows = days.map((d, i) => {
    if (i < 22) return { o: 8000, h: 8100, l: 7900, c: 8000, a: 2e10, w: 0.05 };
    if (i === 22) return { o: 8800, h: 10100, l: 8700, c: 10000, a: 3e11, w: 5 };
    if (i === 23) return { o: 9900, h: 9950, l: 9400, c: 9500, a: 1e11, w: -1 };
    if (i === 24) return { o: 9400, h: 9450, l: 8800, c: 8900, a: 6e10, w: -0.8 };
    return { o: 9300, h: 9650, l: 9200, c: 9600, a: 4e10, w: 0.1 };
  }).map((r, i) => ({ code: '035420', trade_date: days[i], open: r.o, high: r.h, low: r.l, close: r.c, volume: 1e6, trade_amount: r.a, weight_per_share: r.w, market_cap: r.c * 1e7 }));
  const A = createAuto({
    strategies,
    sbGet: async p => {
      if (p.startsWith('auto_config')) { const k = (p.match(/key=eq\.(\w+)/) || [])[1]; return cfg[k] ? [{ key: k, value: JSON.parse(JSON.stringify(cfg[k])) }] : []; }
      if (p.startsWith('auto_runs')) return runs.r ? [JSON.parse(JSON.stringify(runs.r))] : [];
      if (p.startsWith('market_regime')) return [{ trade_date: prevD, score, stage: score >= 50 ? 'normal' : 'caution', parts: {} }];
      if (p.startsWith('daily_price?select=trade_date')) return [{ trade_date: prevD }];
      if (p.startsWith('daily_price?select=code&weight_per_share')) return p.includes('offset=0') ? [{ code: '035420' }] : [];
      if (p.startsWith('daily_price?select=code,trade_date')) return p.includes('offset=0') ? rows : [];
      if (p.startsWith('stocks?select=code,name,security_type')) return [{ code: '035420', name: 'NAVER', security_type: 'STOCK' }];
      if (p.startsWith('v_screener?select=trade_date')) return [{ trade_date: prevD }];
      if (p.startsWith('v_screener')) return p.includes('offset=0') ? [{ code: '035420', close: 9600, ma60: 9120, ma120: 8640, sector: 'IT', rs20_pctl: 70 }] : [];
      return [];
    },
    sbWrite: async (p, m, b) => { b.forEach(x => { if (p.startsWith('auto_runs')) runs.r = JSON.parse(JSON.stringify(x)); else if (x && x.key) cfg[x.key] = JSON.parse(JSON.stringify(x.value)); }); },
    sendTelegram: async t => sent.push(t), kstNow: kst, isTradingDay: () => true, now: () => c.st.clock, prevTradingDay: prevTD,
    paper: c.t.paper, getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: 120 }),
    loadChart: async () => Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_cum: 0 })),
    pbQuotes: async codes => codes.map(code => ({ code, name: 'NAVER', price, open: 9650, high: price, low: 9600, changePct: 5.2, vol, amt })),
    livePool: async () => [], fetchFlow: async () => ({ err: 'x' }), fetchPower: async () => ({}), fetchCttr: async () => ({ cttr: 120 }), marketState: async () => null, marketIdx: async () => ({ 코스피: 0.2, 코스닥: 0.1 }),
  });
  const at = (hh, mm) => { c.st.clock = Date.parse(`${date0}T00:00:00+09:00`) + (hh * 60 + mm) * MIN; };
  const quote = p => { const st = c.st; st.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 100]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 100]); st.low = Math.min(st.low, p); st.high = Math.max(st.high, p); };
  return { c, A, runs, sent, at, quote };
}

test('15:10 회복+무게 돌파 → 시장가 매수 · 2026-12-29 매도계획 K 통일(−5% · +1R/중간/목표 + 러너 20% · 손절 올리기 · 트레일 2%)', async () => {
  const { c, A, runs, at, quote } = await rig();
  try {
    at(15, 10); quote(10100);
    const tk = await A.tick(); if (process.env.DBG) console.log('TICK', JSON.stringify(tk).slice(0, 2500));
    const P = runs.r && runs.r.payload;
    assert.ok(P, '오늘 기록');
    assert.deepEqual((P.picks || []).map(p => p.code), ['035420'], JSON.stringify(P.stat || P).slice(0, 600));
    assert.ok(P.picks[0].reasons.some(r => /가짜하락/.test(r)));
    const o = P.orders && P.orders['035420'];
    assert.ok(o && o.plan, JSON.stringify({ d: P.decision, o: P.orders, n: P.notice && Object.keys(P.notice), log: (P.log || []).slice(-6) }).slice(0, 1500));
    assert.equal(o.plan.tag, 'CH');
    assert.equal(o.plan.stopPct, 5);
    assert.equal(o.plan.stop, 9600, '매수가 10,110 × 0.95 = 9,604.5 → 호가 내림(K 기준 −5%)');
    assert.equal(o.plan.trail, 2);
    assert.ok(o.plan.ratchet && o.plan.ratchet.floorPct === 0.35, '손절 올리기 켜짐');
    assert.equal(o.plan.closeStop, undefined, '장중 손절선 터치 즉시');
    assert.equal(o.plan.steps.length, 4, JSON.stringify(o.plan.steps));
    assert.equal(o.plan.steps[0].p, 10620, '1단계 +1R(+5%)');
    assert.ok(o.plan.steps[3].runner && o.plan.steps[3].q === 19, '러너 20%');
    const pos = (await c.t.paper.state()).positions.find(p => p.code === '035420');
    assert.ok(pos && pos.qty > 0 && pos.sid === 'cuph-default');
  } finally { await c.close(); }
});

test('시장 상태 점수 40점 미만이면 쉬고 · 오늘 무게가 모자라면 이유를 남김', async () => {
  { const { c, A, runs, at, quote } = await rig({ score: 30 });
    try { at(15, 10); quote(10100); await A.tick(); const P = runs.r && runs.r.payload;
      assert.deepEqual((P.picks || []).map(p => p.code), []); assert.match(JSON.stringify(P.stat), /시장 상태 점수 30/); } finally { await c.close(); } }
  { const { c, A, runs, at, quote } = await rig({ vol: 3e5 });
    try { at(15, 10); quote(10100); await A.tick(); const P = runs.r && runs.r.payload;
      assert.deepEqual((P.picks || []).map(p => p.code), []); assert.ok(JSON.stringify(P).includes('무게/주식수'), JSON.stringify(P.stat)); } finally { await c.close(); } }
});
