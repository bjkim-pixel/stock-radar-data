'use strict';
/* 전황 흐름: 09:30 선정(정배열 · 20일선 재돌파 · 외국인 잠정 순매수 30억↑ · 상승) → 시장가 매수(익절 없음 · 안전선 −30% 종가 마감)
   → 다음 날 15:15 현재가가 10일선 아래면 전량 매도, 위면 보유 */
const test = require('node:test');
const assert = require('node:assert/strict');
const ST = require('../auto-strategy');
const JH = require('../jh');
const { createAuto } = require('../auto');
const { fakeDb, boot } = require('./paper-harness');
const MIN = 60e3, DAY = 86400e3;

async function rig({ price = 10100, fq = 400000, chg = 3, prevClose = 9800, ma20 = 9900, post = false } = {}) {
  const db = fakeDb(); db.t.stocks.set('035420', { code: '035420', nxt_ok: false, security_type: 'STOCK' });
  const c = await boot(db, post ? {} : { clock: Date.parse('2026-12-29T10:00:00+09:00') });   // 기본: 2026-12-29(매도계획 K 통일 전 매수 → 기존 보유의 15:15 10일선 매도 검증) · post: 2027-01-13(통일 뒤 매수)
  const runs = {}, cfg = { main: { on: true, liveOn: true, perStockKrw: 1000000 } }, sent = [], qs = { price, chg };
  const kst = () => { const d = new Date(c.st.clock + 9 * 3600e3); return { date: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() }; };
  const v = ST.validate('intraday', { ...ST.defaults('intraday'), ...ST.BUILTIN.find(b => b.id === 'jh-default').preset }); assert.ok(v.val, JSON.stringify(v.errs));
  const I = { id: 'jh-default', name: '전황', version: 1, enabled: true, params: v.val, letter: 'A' };
  const C = { id: 'closing-default', version: 1, enabled: false, params: ST.defaults('closing') };
  I.T = ST.timesOf(I.params, C.params);
  const strategies = { pair: async () => ({ I, C, T: I.T }), actives: async () => ({ Is: [I], C }), list: async () => [I, C], byId: async id => (id === I.id ? I : null), isMissing: () => false };
  const date0 = kst().date, isWk = d => { const w = new Date(`${d}T00:00:00Z`).getUTCDay(); return w !== 0 && w !== 6; };
  const prevTD = d => { let x = Date.parse(d + 'T00:00:00Z') - DAY; while (!isWk(new Date(x).toISOString().slice(0, 10))) x -= DAY; return new Date(x).toISOString().slice(0, 10); };
  const closes = Array.from({ length: 30 }, (_, i) => ({ code: '035420', trade_date: `2000-01-${String(i + 1).padStart(2, '0')}`, close: 9800 }));
  const reads = [];
  const A = createAuto({
    strategies,
    sbGet: async p => {
      reads.push(p);
      if (p.startsWith('auto_config')) { const k = (p.match(/key=eq\.(\w+)/) || [])[1]; return cfg[k] ? [{ key: k, value: JSON.parse(JSON.stringify(cfg[k])) }] : []; }
      if (p.startsWith('auto_runs')) return runs.r ? [JSON.parse(JSON.stringify(runs.r))] : [];
      if (p.startsWith('v_screener?select=code,name,sector,close,ma20,ma60,ma120')) return p.includes('offset=0') ? [
        { code: '035420', name: 'NAVER', sector: 'IT', close: prevClose, ma20, ma60: 9300, ma120: 9000 },
        { code: '000660', name: '역배열', sector: 'IT', close: 8000, ma20: 8500, ma60: 8800, ma120: 9000 },
        { code: '005930', name: '이미20일선위', sector: 'IT', close: 9000, ma20: 8500, ma60: 8000, ma120: 7000 }] : [];
      if (p.startsWith('v_screener')) return p.includes('offset=0') ? [{ code: '035420', close: prevClose, ma60: 9300, ma120: 9000, sector: 'IT', rs20_pctl: 70 }] : [];
      if (p.startsWith('daily_price?select=trade_date')) return [{ trade_date: prevTD(kst().date) }];
      if (p.startsWith('daily_price?select=code,trade_date,close')) return p.includes('offset=0') ? closes : [];
      return [];
    },
    sbWrite: async (p, m, b) => { b.forEach(x => { if (p.startsWith('auto_runs')) runs.r = JSON.parse(JSON.stringify(x)); else if (x && x.key) cfg[x.key] = JSON.parse(JSON.stringify(x.value)); }); },
    sendTelegram: async t => sent.push(t), kstNow: kst, isTradingDay: () => true, now: () => c.st.clock, prevTradingDay: prevTD,
    paper: c.t.paper, getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: 100 }), loadChart: async () => Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_net: 0 })),
    pbQuotes: async codes => codes.map(code => ({ code, name: 'NAVER', price: qs.price, open: qs.price - 150, high: qs.price, low: 9700, changePct: qs.chg, vol: 4e5, amt: 2e10 })),
    livePool: async () => [], fetchFlow: async () => ({ fq, oq: 0 }), fetchPower: async () => ({ pgQty: 0 }), fetchCttr: async () => ({ cttr: 100 }), marketState: async () => null, marketIdx: async () => ({ 코스피: 0.2, 코스닥: 0.1 }),
  });
  const at = (hh, mm, dayOff = 0) => { c.st.clock = Date.parse(`${date0}T00:00:00+09:00`) + dayOff * DAY + (hh * 60 + mm) * MIN; };
  const quote = p => { const st = c.st; st.price = p; qs.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 100]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 100]); st.low = Math.min(st.low, p); st.high = Math.max(st.high, p); };
  return { c, A, runs, sent, at, quote, qs, reads };
}

test('순수 함수: 관찰 목록(정배열 · 전일 20일선 이하) · 오늘 이동평균 · 매도 판정', () => {
  const rows = [{ code: 'A', name: 'a', close: 100, ma20: 101, ma60: 95, ma120: 90 }, { code: 'B', name: 'b', close: 105, ma20: 101, ma60: 95, ma120: 90 },
    { code: 'C', name: 'c', close: 100, ma20: 101, ma60: 90, ma120: 95 }, { code: 'D', name: '삼성전자우', close: 100, ma20: 101, ma60: 95, ma120: 90 }];
  assert.deepEqual(JH.watchList(rows).map(w => w.code), ['A']);
  assert.deepEqual(JH.watchList(rows, { jhReclaim: false }).map(w => w.code).sort(), ['A', 'B']);
  assert.equal(JH.maToday([10, 10, 10, 10, 10, 10, 10, 10, 10], 20, 10), 11);
  assert.equal(JH.maToday([10, 10], 20, 10), null, '자료 부족');
  assert.equal(JH.exitCheck(Array(9).fill(100), 95).sell, true);
  assert.equal(JH.exitCheck(Array(9).fill(100), 101).sell, false);
  assert.equal(JH.maFilled([{ ma20: 0, ma60: 0, ma120: 0 }, { ma20: 0, ma60: 0, ma120: 0 }, { ma20: 1, ma60: 1, ma120: 1 }]), false, '이동평균이 비어 있는 날은 쓰지 않음');
});

test('09:30 재돌파 + 외국인 40억 → 시장가 매수(K 매도계획: −5% · +1R/중간/목표 · 러너 20% · 손절 올리기) · 기존 보유(2026-12-30 전 매수)는 다음 날 15:15 10일선 아래면 전량 매도', async () => {
  const { c, A, runs, at, quote, sent } = await rig();
  try {
    at(9, 30); quote(10100);
    await A.tick();
    const P = runs.r && runs.r.payload;
    assert.ok(P, '오늘 기록');
    assert.deepEqual(P.picks.map(p => p.code), ['035420'], JSON.stringify(P.stat || P));
    assert.equal(P.stat.base, 1, '관찰 목록: 정배열 · 전일 20일선 이하 1종목');
    assert.ok(P.picks[0].reasons.some(r => /20일선 재돌파/.test(r)), P.picks[0].reasons.join('|'));
    const o = P.orders && P.orders['035420'];
    assert.ok(o && o.plan, JSON.stringify({ o: P.orders, d: P.decision, log: (P.log || []).map(x => x.text) }).slice(0, 1500));
    assert.equal(o.plan.tag, 'JH'); assert.equal(o.plan.closeStop, undefined, '종가 마감 손절 아님(K 기준)'); assert.equal(o.plan.stopPct, 5); assert.equal(o.plan.stop, 9600, '매수가 10,110 × 0.95 → 호가 내림');
    assert.equal(o.plan.trail, 2); assert.ok(o.plan.ratchet && o.plan.ratchet.floorPct === 0.35, '손절 올리기');
    assert.equal(o.plan.steps.length, 4, 'K 기준 익절 단계: ' + JSON.stringify(o.plan.steps)); assert.ok(o.plan.steps[3].runner, '러너 20%');
    assert.equal(o.plan.steps[0].p, 10620, '1단계 +1R(+5%)');
    let pos = (await c.t.paper.state()).positions.find(p => p.code === '035420');
    assert.ok(pos && pos.qty > 0);
    // 매수 당일 15:16 — 10일선 아래여도 팔지 않음(다음 날부터)
    at(15, 16); quote(9500); await A.tick();
    pos = (await c.t.paper.state()).positions.find(p => p.code === '035420');
    assert.ok(pos && pos.qty > 0, '매수 당일은 10일선 매도 안 함');
    // 다음 날 15:16 — 현재가 9,000 < 10일선 (9×9,800+9,000)/10 = 9,720 → 전량 매도
    at(15, 16, 1); quote(9000); await A.tick();
    pos = (await c.t.paper.state()).positions.find(p => p.code === '035420');
    assert.ok(!pos || pos.qty === 0, '10일선 이탈 → 전량 매도');
    assert.ok(sent.some(t => /10일선 이탈 전량 매도/.test(t)), sent.join('\n---\n'));
  } finally { await c.close(); }
});

test('다음 날 현재가가 10일선 위면 계속 보유', async () => {
  const { c, A, at, quote } = await rig();
  try {
    at(9, 30); quote(10100); await A.tick();
    at(15, 16, 1); quote(9900); await A.tick();   // 10일선 (9×9,800+9,900)/10 = 9,810 → 위
    const pos = (await c.t.paper.state()).positions.find(p => p.code === '035420');
    assert.ok(pos && pos.qty > 0, '10일선 위 → 보유');
  } finally { await c.close(); }
});

test('2026-12-30 이후 매수는 10일선 매도 없이 K 매도계획으로만 — 다음 날 15:15 10일선 아래여도 손절선 위면 보유, 손절선 아래면 손절', async () => {
  const { c, A, sent, at, quote } = await rig({ post: true });
  try {
    at(9, 30); quote(10100); await A.tick();
    let pos = (await c.t.paper.state()).positions.find(p => p.code === '035420');
    assert.ok(pos && pos.qty > 0 && pos.plan.stop === 9600 && pos.plan.stopPct === 5, 'K 손절 −5%');
    // 다음 날 15:16 — 현재가 9,700 < 10일선(9×9,800+9,700)/10=9,790 이지만 K 손절선 9,600 위
    at(15, 16, 1); quote(9700); await A.tick();
    pos = (await c.t.paper.state()).positions.find(p => p.code === '035420');
    assert.ok(pos && pos.qty > 0, '10일선 아래여도 K 계획만 따른다 — 보유');
    assert.ok(!sent.some(t => /10일선 이탈 전량 매도/.test(t)), '10일선 매도 없음');
    // 장중 손절선(9,600) 아래로 내려가면 즉시 손절
    at(15, 18, 1); quote(9500); await c.t.paper.tick();
    assert.ok(!(await c.t.paper.state()).positions.some(p => p.code === '035420' && p.qty > 0), 'K 손절 −5%');
  } finally { await c.close(); }
});

test('외국인 순매수 30억 미만 · 하락 중 · 20일선 아래면 사지 않고 이유를 남김', async () => {
  for (const [o, why] of [[{ fq: 100000 }, /외국인 10\.1억/], [{ chg: -1 }, /하락·보합/], [{ price: 9790 }, /20일선/]]) {
    const { c, A, runs, at, quote } = await rig(o);
    try {
      at(9, 30); quote(o.price || 10100); await A.tick();
      const P = runs.r && runs.r.payload;
      assert.ok(!(P && P.picks && P.picks.length), JSON.stringify(o));
      if (o.chg == null) assert.match(JSON.stringify(P), why, JSON.stringify(P && P.stat));
    } finally { await c.close(); }
  }
});
