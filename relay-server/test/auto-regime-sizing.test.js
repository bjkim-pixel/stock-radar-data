'use strict';
/* ③ 시장 국면 연동 비중 조절 (2026-12-30)
   · 공격(70+) 100% · 중립(45~69) 70% · 방어(<45) 40%
   · VKOSPI 50 이상 또는 전일 대비 +25% 급등 → 한 단계 축소 (12/29 42.02 같은 평온한 고변동 구간은 그대로)
   · 인버스·사이드카·종가베팅·외국인 매집 바스켓(FB) 제외, 조회 실패·결측 100% 폴백, AUTO_REGIME_SIZING=0 끔
   · 종목당 총 상한은 국면 축소 전 금액(base) 기준 — 축소로 상한이 쪼그라들지 않는다 */
const test = require('node:test');
const assert = require('node:assert/strict');
const REG = require('../auto-regime');
const X = require('../auto-exec');
const RISK = require('../auto-risk');
const { createBroker } = require('../broker');
const { fakeDb, boot } = require('./paper-harness');

/* ── ① 순수 함수: 단계 매핑 · VKOSPI 보정 ── */
test('국면 단계: 공격(70+) 100% · 중립(45~69) 70% · 방어(<45) 40% — 경계값 포함', () => {
  assert.equal(REG.tierOf(70), 'attack'); assert.equal(REG.tierOf(71), 'attack');
  assert.equal(REG.tierOf(69), 'neutral'); assert.equal(REG.tierOf(45), 'neutral');
  assert.equal(REG.tierOf(44), 'defense'); assert.equal(REG.tierOf(0), 'defense');
  assert.equal(REG.tierOf(null), null); assert.equal(REG.tierOf(''), null);
  const env = {};
  assert.equal(REG.sizingFor({ score: 71, env }).mult, 1);
  assert.equal(REG.sizingFor({ score: 70, env }).mult, 1);
  assert.equal(REG.sizingFor({ score: 69, env }).mult, 0.7);
  assert.equal(REG.sizingFor({ score: 45, env }).mult, 0.7);
  assert.equal(REG.sizingFor({ score: 44, env }).mult, 0.4);
  assert.equal(REG.sizingFor({ score: 12, env }).mult, 0.4);
  const z = REG.sizingFor({ score: 60, env });
  assert.equal(z.tier, 'neutral'); assert.equal(z.label, '중립'); assert.equal(z.pct, 70);
});

test('VKOSPI 보정: 12/29 실제 42.02 같은 구간은 과잉 축소 없음 · 50 이상 또는 전일 대비 +25% 급등만 한 단계 축소', () => {
  const env = {};
  // 2026-12-29 실제: VKOSPI 42.02 · 시장 점수 71(공격), 전일 대비 평범
  const real = REG.sizingFor({ score: 71, vkospi: { close: 42.02, prev: 40.5 }, env });
  assert.equal(real.tier, 'attack'); assert.equal(real.mult, 1); assert.equal(real.vkStep, 0);
  // 절대치 50 이상 → 한 단계 축소
  const hi = REG.sizingFor({ score: 71, vkospi: { close: 50.0, prev: 46 }, env });
  assert.equal(hi.tier, 'neutral'); assert.equal(hi.tier0, 'attack'); assert.equal(hi.mult, 0.7); assert.equal(hi.vkStep, 1);
  assert.match(hi.vkWhy, /VKOSPI 50\.00/);
  // 중립 + 급등 → 방어
  const n2 = REG.sizingFor({ score: 60, vkospi: { close: 52, prev: 51 }, env });
  assert.equal(n2.tier, 'defense'); assert.equal(n2.mult, 0.4);
  // 방어는 더 줄지 않음
  assert.equal(REG.sizingFor({ score: 30, vkospi: { close: 60, prev: 40 }, env }).mult, 0.4);
  // 전일 대비 +25% 이상 급등(50 미만이어도) → 한 단계 축소
  const jp = REG.sizingFor({ score: 71, vkospi: { close: 38, prev: 30 }, env });
  assert.equal(jp.vkStep, 1); assert.equal(jp.tier, 'neutral'); // +26.7%
  assert.equal(REG.sizingFor({ score: 71, vkospi: { close: 38, prev: 32 }, env }).vkStep, 0); // +18.8%
  // VKOSPI 없음 → 보정 없음
  assert.equal(REG.sizingFor({ score: 71, vkospi: null, env }).mult, 1);
  assert.equal(REG.sizingFor({ score: 71, vkospi: { close: 42.02, prev: null }, env }).vkStep, 0);
});

test('제외 전략(인버스·사이드카·종가베팅·외국인 매집 바스켓 FB)은 방어 국면에서도 100% 유지', () => {
  assert.equal(REG.isExempt({ sid: 'inverse-regime', selector: 'inverse' }), true);
  assert.equal(REG.isExempt({ sid: 'inverse-flow', selector: 'inverse' }), true);
  assert.equal(REG.isExempt({ sid: 'sidecar-rebound', selector: 'inverse' }), true);
  assert.equal(REG.isExempt({ sid: 'closing-default', kind: 'closing' }), true);
  assert.equal(REG.isExempt({ sid: 'x', kind: 'intraday', closing: true }), true);
  assert.equal(REG.isExempt({ sid: 'fb-default', selector: 'fb' }), true);
  assert.equal(REG.isExempt({ sid: 'intraday-default', selector: 'cuph' }), false);
  assert.equal(REG.isExempt({ sid: 'rsflip-default', selector: 'rsflip' }), false);
  const z = REG.sizingFor({ score: 20, vkospi: { close: 60, prev: 40 }, exempt: true, env: {} });
  assert.equal(z.mult, 1); assert.equal(z.off, true); assert.equal(z.exempt, true);
  // AUTO_REGIME_SIZING=0 이면 즉시 끔
  assert.equal(REG.sizingFor({ score: 20, env: { AUTO_REGIME_SIZING: '0' } }).mult, 1);
  assert.equal(REG.sizingFor({ score: 20, env: { AUTO_REGIME_SIZING: '0' } }).off, true);
  assert.equal(REG.sizingFor({ score: 20, env: { AUTO_REGIME_SIZING: '1' } }).mult, 0.4);
});

test('조회 실패·점수 결측 → 100% 안전 폴백 · AUTO_REGIME_MULT 오버라이드', () => {
  const fb = REG.sizingFor({ score: null, env: {} });
  assert.equal(fb.mult, 1); assert.equal(fb.fallback, true);
  assert.equal(REG.sizingFor({ env: {} }).mult, 1);
  assert.equal(REG.sizingFor({ score: NaN, env: {} }).mult, 1);
  // 세 값(공격,중립,방어)
  const t = REG.sizingFor({ score: 60, env: { AUTO_REGIME_MULT: '1,0.5,0.2' } });
  assert.equal(t.mult, 0.5);
  assert.equal(REG.sizingFor({ score: 20, env: { AUTO_REGIME_MULT: '1,0.5,0.2' } }).mult, 0.2);
  // 단일 숫자 = 모든 단계 공통
  assert.equal(REG.sizingFor({ score: 71, env: { AUTO_REGIME_MULT: '0.8' } }).mult, 0.8);
  assert.equal(REG.sizingFor({ score: 20, env: { AUTO_REGIME_MULT: '0.8' } }).mult, 0.8);
  // 잘못된 값은 기본값 유지
  assert.equal(REG.sizingFor({ score: 60, env: { AUTO_REGIME_MULT: 'abc' } }).mult, 0.7);
});

test('금액 내림(1만 원 단위)과 로그 문구', () => {
  assert.equal(REG.roundPerStock(1000000, 0.7), 700000);
  assert.equal(REG.roundPerStock(1000000, 0.4), 400000);
  assert.equal(REG.roundPerStock(333333, 0.7), 230000);
  assert.equal(REG.roundPerStock(300000, 0.4), 120000);
  assert.equal(REG.roundPerStock(15000, 0.4), 10000);
  assert.equal(REG.roundPerStock(1000000, 1), 1000000);
  const line = REG.logLine({ tier: 'neutral', label: '중립', tier0: 'neutral', label0: '중립', score: 60, mult: 0.7, base: 1000000, krw: 700000 });
  assert.equal(line, '국면 비중 70% 적용 (점수 60점 중립 · 1,000,000→700,000원)');
  const vk = REG.logLine({ tier: 'neutral', label: '중립', tier0: 'attack', label0: '공격', score: 71, mult: 0.7, base: 1000000, krw: 700000, vkStep: 1, vkWhy: 'VKOSPI 52.00 (50 이상)' });
  assert.match(vk, /^국면 비중 70% 적용 \(점수 71점 중립 · 1,000,000→700,000원 · VKOSPI 52\.00 \(50 이상\) 보정 공격→중립\)$/);
});

/* ── ② auto-exec 실행 경로: 국면 배수 · 스킵 사유 · 로그 · 종목당 총 상한 기준 ── */
const ROWS = (() => { const r = Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_net: 0 })); r.push({ close: 10000, high: 10100, low: 9900, trade_amount: 5e10, individual_net: 1e9 }); return r; })();
const kopt = tag => ({ stopPct: 5, rr: 3, noSupplyPct: 30, tpStyle: 'r', runnerPct: 20, ratchet: true, trail: 2, split: 5, minPct: 3, tp2Fixed: false, buyType: 'market', minRr: 0, noTape: true,
  recheckPct: 1.5, openRiseMax: 8, cttrMin: 100, fillWaitMs: 180e3, cancelWaitMs: 180e3, repriceTo: 'bid1', unfilledEnd: 'cancel', chaseAsk: false, ...(tag ? { tag } : {}) });

async function rig() {
  const db = fakeDb(), c = await boot(db, {});
  const BR = createBroker({ paper: c.t.paper, modeOf: () => 'paper' });
  const S = { c, db, BR, runs: {}, dayN: 0, perStock: 1000000, regimeSize: null, optExtra: {} };
  S.setQuote = p => { const st = c.st; st.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 100]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 100]); st.low = Math.min(st.low || p, p); st.high = Math.max(st.high || p, p); };
  S.newRun = sid => { S.dayN++; S.runs[sid] = { trade_date: `2027-01-${String(12 + S.dayN).padStart(2, '0')}`, strategy_id: sid, status: 'approved', payload: { picks: [], orders: {}, log: [], rejected: [] } }; return S.runs[sid]; };
  S.exec = sid => X.createExec({
    broker: BR.of(sid), getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: 120 }), loadChart: async () => ROWS, sendTelegram: async () => {}, now: () => c.st.clock,
    mutateRun: async (d, fn) => { fn(S.runs[sid]); }, readRun: async () => S.runs[sid],
    perStock: async () => S.perStock, opt: async () => ({ ...kopt(''), sid, ...S.optExtra }),
    regimeSize: async (base, opt) => (S.regimeSize ? S.regimeSize(base, opt) : null),
  });
  S.buy = async (sid, code, name) => { const run = S.runs[sid]; run.payload.picks = [{ code, name: name || code, price: c.st.price }]; run.payload.approved = [code]; return S.exec(sid).approve(run.trade_date, run.payload); };
  S.pos = async code => (await c.t.paper.state()).positions.find(p => p.code === code && p.qty > 0) || null;
  return S;
}
const hookFrom = (score, vk) => async (base, opt) => {
  if (opt && opt.closing) return null;
  const z = REG.sizingFor({ score, vkospi: vk, env: {} });
  if (z.off || z.fallback || !(z.mult < 1)) return null;
  const krw = REG.roundPerStock(base, z.mult);
  if (!(krw < base)) return null;
  return { base, krw, mult: z.mult, tier: z.tier, label: z.label, score: z.score, vkStep: z.vkStep, note: REG.logLine({ ...z, base, krw }) };
};

test('중립(60점) 국면: 100만 원 → 70만 원으로 주문(99주→69주) · auto_runs 에 국면 비중 70% 로그', async () => {
  const S = await rig();
  try {
    S.regimeSize = hookFrom(60, { close: 42.02, prev: 40.5 });
    S.newRun('intraday-default');
    const msg = await S.buy('intraday-default', '005930', '삼성전자');
    assert.match(msg, /체결 69주 평균 10,010원/, msg);
    const p = await S.pos('005930'); assert.equal(p.qty, 69, '700,000 ÷ 10,010 = 69주');
    const P = S.runs['intraday-default'].payload;
    const lg = P.log.find(l => l.k === 'regime');
    assert.ok(lg, JSON.stringify(P.log)); assert.equal(lg.text, '국면 비중 70% 적용 (점수 60점 중립 · 1,000,000→700,000원)');
  } finally { await S.c.close(); }
});

test('방어(30점) 국면: 100만 원 → 40만 원 · 1주도 못 사면 스킵 사유 "시장 국면 비중 축소 후 1주 미만"', async () => {
  const S = await rig();
  try {
    S.regimeSize = hookFrom(30, { close: 42.02, prev: 41 });
    S.newRun('intraday-default');
    await S.buy('intraday-default', '005930', '삼성전자');
    assert.equal((await S.pos('005930')).qty, 39, '400,000 ÷ 10,010 = 39주');
    assert.equal(S.runs['intraday-default'].payload.log.find(l => l.k === 'regime').text, '국면 비중 40% 적용 (점수 30점 방어 · 1,000,000→400,000원)');
    // 주가 80만 원: 원래 100만 원이면 1주를 살 수 있지만 40만 원으로 줄면 0주 → 스킵
    const S2 = await rig();
    try {
      S2.regimeSize = hookFrom(30, null);
      S2.setQuote(800000);
      S2.newRun('intraday-default');
      const msg = await S2.buy('intraday-default', '005930', '삼성전자');
      assert.match(msg, /시장 국면 비중 축소 후 1주 미만 — 국면 비중 40% 적용 \(점수 30점 방어 · 1,000,000→400,000원\) · 금액 400,000원으로 1주도 못 삼\(800,010원\)/);
      const o = S2.runs['intraday-default'].payload.orders['005930'];
      assert.equal(o.st, 'skipped'); assert.match(o.why, /시장 국면 비중 축소 후 1주 미만/);
      assert.equal(await S2.pos('005930'), null);
    } finally { await S2.c.close(); }
  } finally { await S.c.close(); }
});

test('공격(71점 · VKOSPI 42.02) 국면: 배수 1 → 조정 없음(100만 원·99주 그대로), 로그 없음', async () => {
  const S = await rig();
  try {
    S.regimeSize = hookFrom(71, { close: 42.02, prev: 40.5 });
    S.newRun('intraday-default');
    await S.buy('intraday-default', '005930', '삼성전자');
    assert.equal((await S.pos('005930')).qty, 99);
    assert.ok(!S.runs['intraday-default'].payload.log.some(l => l.k === 'regime'));
  } finally { await S.c.close(); }
});

test('종목당 총 상한은 축소 전 금액(100만 원×3=300만 원) 기준 — 국면 축소(70만 원)로 210만 원으로 쪼그라들지 않는다', async () => {
  const S = await rig();
  try {
    S.regimeSize = hookFrom(60, null);
    for (let k = 0; k < 4; k++) { S.newRun('intraday-default'); const m = await S.buy('intraday-default', '005930', '삼성전자'); assert.doesNotMatch(m, /매수 안 함/, `${k + 1}회차: ${m}`); }
    const p4 = await S.pos('005930');
    assert.equal(p4.qty, 276, '69주 × 4회 = 2,762,760원 (축소 기준 210만 원이면 여기서 막혔어야 함)');
    S.newRun('intraday-default');
    const msg = await S.buy('intraday-default', '005930', '삼성전자');
    assert.match(msg, /종목당 총 상한 3,000,000원 초과\(보유·주문 2,762,760원 \+ 새 매수 690,690원 = 3,453,450원\)/);
    const o = S.runs['intraday-default'].payload.orders['005930'];
    assert.equal(o.st, 'skipped'); assert.equal(o.kind, 'cap');
  } finally { await S.c.close(); }
});

test('제외 전략(opt.closing 종가베팅)·regimeSize 없음(인버스·FB 등)은 방어 국면에서도 100만 원 그대로', async () => {
  const S = await rig();
  try {
    // opt.closing: auto.js 훅이 null 을 돌려주는 것과 같은 동작 — 여기서는 훅이 closing 을 보고 null
    S.regimeSize = hookFrom(20, { close: 60, prev: 40 });
    S.optExtra = { closing: true };
    S.newRun('intraday-default');
    await S.buy('intraday-default', '005930', '삼성전자');
    const oc = S.runs['intraday-default'].payload.orders['005930'];
    assert.equal(oc.qty, 100, '종가베팅은 방어 국면에서도 100% (지정가 10,000원 × 100주 대기)');
    assert.notEqual(oc.st, 'skipped');
    assert.ok(!S.runs['intraday-default'].payload.log.some(l => l.k === 'regime'));
    // regimeSize 자체가 없음(인버스·FB: auto.js 가 REG.isExempt 로 null) → 100%
    const S2 = await rig();
    try {
      S2.regimeSize = null; S2.newRun('inverse-regime');
      await S2.buy('inverse-regime', '005930', '삼성전자');
      assert.equal((await S2.pos('005930')).qty, 99);
      assert.ok(!S2.runs['inverse-regime'].payload.log.some(l => l.k === 'regime'));
    } finally { await S2.c.close(); }
  } finally { await S.c.close(); }
});

test('auto-risk.symbolCapOf 는 국면 배수를 모른다 — 순수 함수 그대로 3배', () => {
  const old = { k: process.env.AUTO_SYMBOL_CAP_KRW, x: process.env.AUTO_SYMBOL_CAP_X };
  try {
    delete process.env.AUTO_SYMBOL_CAP_KRW; delete process.env.AUTO_SYMBOL_CAP_X;
    assert.equal(RISK.symbolCapOf(1000000), 3000000);
    assert.equal(RISK.symbolCapOf(REG.roundPerStock(1000000, 0.7)), 2100000, '축소 금액을 넘기면 210만 원 — 그래서 auto-exec 은 축소 전 금액으로 계산한다');
  } finally {
    if (old.k == null) delete process.env.AUTO_SYMBOL_CAP_KRW; else process.env.AUTO_SYMBOL_CAP_KRW = old.k;
    if (old.x == null) delete process.env.AUTO_SYMBOL_CAP_X; else process.env.AUTO_SYMBOL_CAP_X = old.x;
  }
});
