'use strict';
/* 전략 간 포지션 병합 방지(SOLO) 전면 확대 · 종목당 총 상한 (2026-12-30)
   · 2026-12-29 아톤(158430): cuph2(I) 106주(손절 7,940) + pullback(D) 107주(손절 8,860) 병합 → 평단 9,360 · 손절 8,900 → 조기 손절
   · 이제 어느 전략이든 다른 전략이 보유 중이거나 다른 전략의 매수 주문이 대기 중인 종목은 병합하지 않고 건너뛴다(사유 기록)
   · 같은 전략의 추가매수(피라미딩)는 예전처럼 허용, 예전 SOLO 태그(JH·WL·LB·FB)는 같은 전략도 막는다
   · 종목당 총 상한: 전략 전체 합산(보유 원가 + 미체결 매수 + 새 매수)이 종목당 금액의 3배(기본)를 넘으면 차단 · env 로 조정 */
const test = require('node:test');
const assert = require('node:assert/strict');
const X = require('../auto-exec');
const RISK = require('../auto-risk');
const ST = require('../auto-strategy');
const { createAuto } = require('../auto');
const { createBroker } = require('../broker');
const { fakeDb, boot } = require('./paper-harness');
const MIN = 60e3, DAY = 86400e3;

/* ── ① SOLO 판정(순수 함수) ── */
test('SOLO 판정: 다른 전략 보유는 막고 같은 전략 추가매수는 허용 · 예전 SOLO 태그는 같은 전략도 막는다 · 타 전략 미체결 매수 주문도 막는다', () => {
  const P = (sid, tag) => ({ code: 'A', qty: 10, sid, plan: { sid, tag } });
  assert.match(X.soloBlock({ positions: [P('cuph2-default', 'CI')] }, 'A', 'pullback-default', '').why, /타 전략 보유 중 — SOLO 보호\(cuph2-default 보유 · 전략 간 병합 금지\)/);
  assert.equal(X.soloBlock({ positions: [P('cuph2-default', 'CI')] }, 'A', 'cuph2-default', 'CI'), null, '같은 전략의 추가매수(피라미딩)는 허용');
  assert.match(X.soloBlock({ positions: [P('jh-default', 'JH')] }, 'A', 'jh-default', 'JH').why, /이미 보유 중\(이 전략\)/, '예전 SOLO(JH) 같은 전략도 막음');
  assert.match(X.soloBlock({ positions: [P('jh-default', 'JH')] }, 'A', 'pullback-default', '').why, /타 전략 보유 중 — SOLO 보호\(태그 JH/);
  assert.match(X.soloBlock({ positions: [{ code: 'A', qty: 5, plan: { tag: '' } }] }, 'A', 'intraday-default', '').why, /보유 전략 확인 불가/, '소유자를 모르면 막는다');
  assert.match(X.soloBlock({ positions: [{ code: 'A', qty: 5, plan: { sid: 'pullback-default' } }] }, 'A', 'cuph2-default', 'CI').why, /타 전략 보유 중 — SOLO 보호\(pullback-default 보유/, 'plan.tag 없이 sid 다르면 막는다');
  // 다른 전략의 미체결 매수 주문
  const O = { code: 'B', side: 'buy', status: 'open', origin: 'auto:rsflip-default', qty: 10, filled: 0, price: 10000 };
  assert.match(X.soloBlock({ positions: [], orders: [O] }, 'B', 'rs20-default', 'RS').why, /타 전략 매수 주문 대기 중 — SOLO 보호\(rsflip-default · 전략 간 병합 금지\)/);
  assert.equal(X.soloBlock({ positions: [], orders: [O] }, 'B', 'rsflip-default', 'RF'), null, '같은 전략의 주문은 통과');
  const M = { code: 'B', side: 'buy', status: 'open', origin: null, sid: null, qty: 1, filled: 0, price: 10000 };
  assert.equal(X.soloBlock({ positions: [], orders: [M] }, 'B', 'rs20-default', 'RS'), null, '출처 없는 직접 매수 주문은 막지 않음(기존 가상 동작 유지)');
  assert.equal(X.soloBlock({ positions: [P('x', '')] }, 'OTHER', 'x', ''), null, '다른 종목은 상관없음');
  assert.equal(X.soloBlock(null, 'A', 'x', ''), null, '상태를 못 읽으면 기존처럼 진행');
});

/* ── ② 종목당 총 상한(순수 함수) ── */
test('종목당 총 상한: 기본 종목당 금액의 3배 · 환경변수로 절대 금액/배수 조정 · 보유 원가 + 미체결 매수 합산', () => {
  const old = { k: process.env.AUTO_SYMBOL_CAP_KRW, x: process.env.AUTO_SYMBOL_CAP_X };
  try {
    delete process.env.AUTO_SYMBOL_CAP_KRW; delete process.env.AUTO_SYMBOL_CAP_X;
    assert.equal(RISK.symbolCapOf(1000000), 3000000);
    assert.equal(RISK.symbolCapOf(300000), 900000);
    process.env.AUTO_SYMBOL_CAP_X = '5'; assert.equal(RISK.symbolCapOf(1000000), 5000000);
    process.env.AUTO_SYMBOL_CAP_X = '0'; assert.equal(RISK.symbolCapOf(1000000), 0);
    process.env.AUTO_SYMBOL_CAP_KRW = '2500000'; assert.equal(RISK.symbolCapOf(1000000), 2500000);
    process.env.AUTO_SYMBOL_CAP_KRW = '0'; assert.equal(RISK.symbolCapOf(1000000), 0);
  } finally {
    if (old.k == null) delete process.env.AUTO_SYMBOL_CAP_KRW; else process.env.AUTO_SYMBOL_CAP_KRW = old.k;
    if (old.x == null) delete process.env.AUTO_SYMBOL_CAP_X; else process.env.AUTO_SYMBOL_CAP_X = old.x;
  }
  const ps = { positions: [{ code: 'A', qty: 100, avg: 10000 }, { code: 'B', qty: 50, avg: 20000 }],
    orders: [{ code: 'A', side: 'buy', status: 'open', qty: 100, filled: 40, price: 10000 }, { code: 'A', side: 'sell', status: 'open', qty: 10, price: 11000 }, { code: 'A', side: 'buy', status: 'filled', qty: 100, filled: 100, price: 10000 }] };
  assert.deepEqual(RISK.symbolExposure(ps, 'A'), { cost: 1000000, qty: 100, pending: 600000, total: 1600000 });
  assert.equal(RISK.symbolCapCheck(0, ps, 'A', 1e7).ok, true, 'cap 0 = 끔');
  assert.equal(RISK.symbolCapCheck(2600000, ps, 'A', 1000000).ok, true, '합계 = 상한이면 허용');
  const c = RISK.symbolCapCheck(2600000, ps, 'A', 1000010);
  assert.equal(c.ok, false);
  assert.match(c.why, /종목당 총 상한 2,600,000원 초과\(보유·주문 1,600,000원 \+ 새 매수 1,000,010원 = 2,600,010원\)/);
});

/* ── ③ 실제 가상 엔진(paper.js)과 붙인 실행 경로 ── */
const ROWS = (() => { const r = Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_net: 0 })); r.push({ close: 10000, high: 10100, low: 9900, trade_amount: 5e10, individual_net: 1e9 }); return r; })();
/* execOpt(auto.js)가 일반 전략에 넘기는 K 기준 옵션과 같은 값 + 이 전략의 꼬리표 */
const kopt = tag => ({ stopPct: 5, rr: 3, noSupplyPct: 30, tpStyle: 'r', runnerPct: 20, ratchet: true, trail: 2, split: 5, minPct: 3, tp2Fixed: false, buyType: 'market', minRr: 0, noTape: true,
  recheckPct: 1.5, openRiseMax: 8, cttrMin: 100, fillWaitMs: 180e3, cancelWaitMs: 180e3, repriceTo: 'bid1', unfilledEnd: 'cancel', chaseAsk: false, ...(tag ? { tag } : {}) });
const TAGS = { 'cuph2-default': 'CI', 'pullback-default': '', 'rsflip-default': 'RF', 'rs20-default': 'RS', 'intraday-default': '' };

async function soloRig() {
  const db = fakeDb(), c = await boot(db, {});
  const BR = createBroker({ paper: c.t.paper, modeOf: () => 'paper' });
  const S = { c, db, BR, runs: {}, optExtra: {}, dayN: 0 };
  S.setQuote = p => { const st = c.st; st.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 100]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 100]); st.low = Math.min(st.low || p, p); st.high = Math.max(st.high || p, p); };
  S.newRun = sid => { S.dayN++; S.runs[sid] = { trade_date: `2027-01-${String(12 + S.dayN).padStart(2, '0')}`, strategy_id: sid, status: 'approved', payload: { picks: [], orders: {}, log: [], rejected: [] } }; return S.runs[sid]; };
  S.exec = sid => X.createExec({
    broker: BR.of(sid), getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: 120 }), loadChart: async () => ROWS, sendTelegram: async () => {}, now: () => c.st.clock,
    mutateRun: async (d, fn) => { fn(S.runs[sid]); }, readRun: async () => S.runs[sid],
    perStock: async () => 1000000, opt: async () => ({ ...kopt(TAGS[sid] || ''), sid, ...S.optExtra }),
  });
  S.buy = async (sid, code, name) => { const run = S.runs[sid]; run.payload.picks = [{ code, name: name || code, price: c.st.price }]; run.payload.approved = [code]; return S.exec(sid).approve(run.trade_date, run.payload); };
  S.pos = async code => (await c.t.paper.state()).positions.find(p => p.code === code && p.qty > 0) || null;
  return S;
}

test('cuph2(I) 가 산 종목을 pullback(D) 이 노리면 병합하지 않고 건너뛰며 첫 전략의 손절선·계획·수량을 그대로 둔다(아톤 158430 재발 방지)', async () => {
  const S = await soloRig();
  try {
    S.newRun('cuph2-default'); S.newRun('pullback-default');
    const m1 = await S.buy('cuph2-default', '005930', '삼성전자');
    assert.match(m1, /체결 99주 평균 10,010원/, m1);
    const p1 = await S.pos('005930');
    assert.ok(p1 && p1.sid === 'cuph2-default' && p1.plan.tag === 'CI');
    assert.equal(p1.plan.stop, 9500, '매수가 10,010 × 0.95 → 9,500');
    assert.equal(p1.qty, 99);
    const snap = { qty: p1.qty, avg: p1.avg, stop: p1.stop, steps: JSON.parse(JSON.stringify(p1.plan.steps)) };
    // pullback(D) 이 같은 종목을 노린다 → 병합 금지
    const m2 = await S.buy('pullback-default', '005930', '삼성전자');
    assert.match(m2, /타 전략 보유 중 — SOLO 보호\(cuph2-default 보유 · 전략 간 병합 금지\)/);
    const p2 = await S.pos('005930');
    assert.equal(p2.qty, snap.qty, '수량 그대로(한 주도 안 늘음)');
    assert.equal(p2.avg, snap.avg, '평단 그대로');
    assert.equal(p2.stop, snap.stop, '손절선 9,500 그대로 — 8,900 같은 덮어쓰기 없음');
    assert.deepEqual(p2.plan.steps, snap.steps, '익절 단계 그대로');
    assert.equal(p2.plan.tag, 'CI'); assert.equal(p2.sid, 'cuph2-default');
    const st = await S.c.t.paper.state();
    assert.equal(st.orders.filter(o => o.code === '005930' && o.side === 'buy').length, 1, '두 번째 매수 주문 없음');
    const P = S.runs['pullback-default'].payload;
    assert.equal(P.orders['005930'].st, 'skipped'); assert.equal(P.orders['005930'].kind, 'solo');
    assert.match(P.orders['005930'].why, /타 전략 보유 중 — SOLO 보호/);
    const sk = P.log.find(l => l.k === 'skip');
    assert.ok(sk && /^삼성전자: 매수 안 함 — 타 전략 보유 중 — SOLO 보호/.test(sk.text), JSON.stringify(P.log));
    assert.ok((P.rejected || []).some(x => x.code === '005930' && x.fails.some(f => /SOLO 보호/.test(f))), JSON.stringify(P.rejected));
  } finally { await S.c.close(); }
});

test('같은 전략의 추가매수(피라미딩)는 그대로 허용 — 평단·수량이 늘고 손절도 새 평단 기준으로 다시 계산', async () => {
  const S = await soloRig();
  try {
    S.newRun('intraday-default');
    await S.buy('intraday-default', '005930', '삼성전자');
    const a = await S.pos('005930');
    S.newRun('intraday-default');   // 다음 날 같은 전략이 같은 종목을 다시
    const msg = await S.buy('intraday-default', '005930', '삼성전자');
    assert.doesNotMatch(msg, /SOLO 보호|매수 안 함/);
    const b = await S.pos('005930');
    assert.equal(b.qty, a.qty * 2, '수량 2배');
    assert.equal(b.avg, a.avg, '같은 가격이라 평단 동일');
    assert.equal(b.sid, 'intraday-default');
    assert.ok((b.plan.hist || []).some(h => /추가매수/.test(h.why)), '피라미딩 이력');
  } finally { await S.c.close(); }
});

test('rsflip(R)·rs20(S) 충돌 방지: 먼저 산 전략의 종목은 두 번째 전략이 병합하지 않고 건너뛴다 · 다른 전략의 미체결 매수 주문이 대기 중이어도 막는다', async () => {
  const S = await soloRig();
  try {
    S.setQuote(12000);
    S.newRun('rsflip-default'); S.newRun('rs20-default');
    await S.buy('rsflip-default', '000660', 'SK하이닉스');
    const p = await S.pos('000660');
    assert.equal(p.sid, 'rsflip-default'); assert.equal(p.plan.tag, 'RF'); assert.equal(p.plan.stop, 11400);
    const msg = await S.buy('rs20-default', '000660', 'SK하이닉스');
    assert.match(msg, /타 전략 보유 중 — SOLO 보호\(rsflip-default 보유/);
    const p2 = await S.pos('000660');
    assert.equal(p2.qty, p.qty); assert.equal(p2.stop, p.plan.stop); assert.equal(p2.plan.tag, 'RF'); assert.equal(p2.sid, 'rsflip-default');
    // 미체결 매수 주문: R 이 지정가(매수 1호가)로 대기 중 → S 가 같은 종목을 사려 하면 막힌다
    S.setQuote(10000);
    S.newRun('rsflip-default'); S.newRun('rs20-default');
    S.optExtra = { buyType: 'limit', buyPick: 'q1' };
    const mR = await S.buy('rsflip-default', '005930', '삼성전자');
    assert.match(mR, /지정가 대기/);
    assert.equal((await S.pos('005930')), null, '아직 체결 전(포지션 없음)');
    S.optExtra = {};
    const mS = await S.buy('rs20-default', '005930', '삼성전자');
    assert.match(mS, /타 전략 매수 주문 대기 중 — SOLO 보호\(rsflip-default · 전략 간 병합 금지\)/);
    const st = await S.c.t.paper.state();
    assert.equal(st.orders.filter(o => o.code === '005930' && o.side === 'buy').length, 1, 'S 의 두 번째 매수 주문 없음');
    assert.equal(S.runs['rs20-default'].payload.orders['005930'].kind, 'solo');
  } finally { await S.c.close(); }
});

test('종목당 총 상한: 같은 전략이 계속 추가매수해도 합산 금액(보유 원가 + 새 매수)이 종목당 금액의 3배를 넘으면 차단하고 로그·탈락 사유를 남긴다', async () => {
  const S = await soloRig();
  try {
    for (let k = 0; k < 3; k++) { S.newRun('intraday-default'); const m = await S.buy('intraday-default', '005930', '삼성전자'); assert.doesNotMatch(m, /매수 안 함/); }
    const p3 = await S.pos('005930');
    assert.equal(p3.qty, 297, '99주 × 3회 = 2,972,970원');
    assert.equal(Math.round(p3.qty * p3.avg), 2972970);
    S.newRun('intraday-default');
    const msg = await S.buy('intraday-default', '005930', '삼성전자');
    assert.match(msg, /매수 안 함 — 종목당 총 상한 3,000,000원 초과\(보유·주문 2,972,970원 \+ 새 매수 990,990원 = 3,963,960원\)/);
    const p4 = await S.pos('005930');
    assert.equal(p4.qty, 297, '한 주도 더 안 삼');
    const P = S.runs['intraday-default'].payload;
    assert.equal(P.orders['005930'].st, 'skipped'); assert.equal(P.orders['005930'].kind, 'cap');
    assert.match(P.orders['005930'].why, /종목당 총 상한 3,000,000원 초과/);
    assert.ok(P.log.some(l => l.k === 'skip' && /삼성전자: 매수 안 함 — 종목당 총 상한/.test(l.text)), JSON.stringify(P.log));
    assert.ok(P.rejected.some(x => x.code === '005930' && x.fails.some(f => /종목당 총 상한/.test(f))), JSON.stringify(P.rejected));
    // 같은 사유로 다시 시도하지 않도록 retryable = false
    assert.equal(X.retryable(P.orders['005930'], 3), false);
  } finally { await S.c.close(); }
});

test('종목당 총 상한은 환경변수 AUTO_SYMBOL_CAP_KRW 로 절대 금액 조정 — 150만 원이면 2회째(약 198만 원)부터 차단', async () => {
  const prev = process.env.AUTO_SYMBOL_CAP_KRW; process.env.AUTO_SYMBOL_CAP_KRW = '1500000';
  const S = await soloRig();
  try {
    S.newRun('intraday-default'); await S.buy('intraday-default', '005930', '삼성전자');
    S.newRun('intraday-default');
    const msg = await S.buy('intraday-default', '005930', '삼성전자');
    assert.match(msg, /종목당 총 상한 1,500,000원 초과\(보유·주문 990,990원 \+ 새 매수 990,990원 = 1,981,980원\)/);
    assert.equal((await S.pos('005930')).qty, 99);
  } finally { await S.c.close(); if (prev == null) delete process.env.AUTO_SYMBOL_CAP_KRW; else process.env.AUTO_SYMBOL_CAP_KRW = prev; }
});

/* ── ④ 오늘 19:40 NXT 저녁 회차: rsflip(R) · rs20(S) 두 전략이 같은 가상 장부를 쓸 때 ── */
async function comboRig() {
  const db = fakeDb();
  const codes = ['111111', '222222', '333333', '444444', '555555', '666666', '777777', '888888'];
  for (const c of codes) db.t.stocks.set(c, { code: c, nxt_ok: c !== '333333' && c !== '666666', security_type: 'STOCK' });
  const c = await boot(db, {});
  const runs = {}, cfg = { main: { on: true, liveOn: true, perStockKrw: 1000000 } }, sent = [];
  const kst = () => { const d = new Date(c.st.clock + 9 * 3600e3); return { date: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() }; };
  const mkI = (id, letter) => { const b = ST.BUILTIN.find(x => x.id === id); const v = ST.validate('intraday', { ...ST.defaults('intraday'), ...b.preset }); assert.ok(v.val, JSON.stringify(v.errs)); return { id, name: b.name, kind: 'intraday', version: 1, enabled: true, params: v.val, letter }; };
  const R = mkI('rsflip-default', 'R'), S = mkI('rs20-default', 'S');
  const C = { id: 'closing-default', version: 1, enabled: false, params: ST.defaults('closing') };
  [R, S].forEach(I => { I.T = ST.timesOf(I.params, C.params); });
  const Is = [R, S];
  const strategies = { pair: async () => ({ I: R, C, T: R.T }), actives: async () => ({ Is, C }), list: async () => [...Is, C], byId: async id => Is.find(I => I.id === id) || null, isMissing: () => false };
  const date0 = kst().date, isWk = d => { const w = new Date(`${d}T00:00:00Z`).getUTCDay(); return w !== 0 && w !== 6; };
  const prevTD = d => { let x = Date.parse(d + 'T00:00:00Z') - DAY; while (!isWk(new Date(x).toISOString().slice(0, 10))) x -= DAY; return new Date(x).toISOString().slice(0, 10); };
  // 시세: [현재가, 오늘 누적 거래대금] — 모두 12,000원 ±1.5% 안(재확인 '알림 후 변동' 통과), 순위는 20거래일 전 종가(rs20_base)로 만든다
  const Q = { '111111': [12000, 50e9], '222222': [11950, 20e9], '333333': [11900, 20e9], '444444': [11900, 5e8], '555555': [11950, 30e9], '666666': [12100, 5e8], '777777': [12000, 30e9], '888888': [11950, 30e9] };
  // R/S Flip: 저항선 L=11,400 · 돌파 뒤 최저 저가 11,600(0.97L~1.03L 안) → 오늘 현재가 ≥ L 이면 flip (444444·666666 은 15:10 거래대금 5억이라 풀 탈락)
  const hist = ['111111', '222222', '333333', '444444', '555555', '666666', '888888'].map(code => ({ code, bdate: '2026-12-15', brn: 3, flip_lvl: 11400, mlow: 11600, nlow: 2 }));
  // 20거래일 수익률: 666666 +25% · 111111 +20% · 222222 +15% · 333333 +12% · 555555 +8% · 888888 +4% · 444444 0%
  const C20 = { '111111': 10000, '222222': 11950 / 1.15, '333333': 10625, '444444': 11900, '555555': 11950 / 1.08, '666666': 9680, '888888': 11950 / 1.04 };
  const baseAll = codes.filter(x => x !== '777777').map(code => ({ code, base_date: '2026-12-01', close_20: C20[code] }));
  const A = createAuto({
    strategies,
    sbGet: async p => {
      if (p.startsWith('auto_config')) { const k = (p.match(/key=eq\.(\w+)/) || [])[1]; return cfg[k] ? [{ key: k, value: JSON.parse(JSON.stringify(cfg[k])) }] : []; }
      if (p.startsWith('auto_runs')) { const m = /strategy_id=eq\.([\w-]+)/.exec(p); const all = Object.values(runs).filter(r => r && r.trade_date === date0); return JSON.parse(JSON.stringify(m ? all.filter(r => r.strategy_id === m[1]) : all)); }
      if (p.startsWith('v_screener?select=code,name,sector,high_period')) return p.includes('offset=0') ? codes.map(code => ({ code, name: 'N' + code, sector: 'IT', high_period: 99999, market_cap: 2e11, ma60: 9000, ma120: 8000 })) : [];
      if (p.startsWith('rpc/rsflip_hist')) return hist;
      if (p.startsWith('rpc/rs20_base')) return baseAll;
      if (p.startsWith('stocks?select=code,nxt_ok')) return [...db.t.stocks.values()].map(s => ({ code: s.code, nxt_ok: s.nxt_ok }));
      if (p.startsWith('daily_price?select=trade_date')) return [{ trade_date: prevTD(kst().date) }];
      return [];
    },
    sbWrite: async (p, m, b) => { b.forEach(x => { if (p.startsWith('auto_runs')) runs[x.strategy_id] = JSON.parse(JSON.stringify(x)); else if (x && x.key) cfg[x.key] = JSON.parse(JSON.stringify(x.value)); }); },
    sendTelegram: async t => sent.push(t), kstNow: kst, isTradingDay: () => true, now: () => c.st.clock, prevTradingDay: prevTD,
    paper: c.t.paper, getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: 50 }), loadChart: async () => Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_net: 0 })),
    pbQuotes: async list => list.map(code => ({ code, name: 'N' + code, price: Q[code][0], open: Q[code][0] - 100, high: Q[code][0] + 100, low: Q[code][0] - 200, changePct: 1, vol: 1e5, amt: Q[code][1] })),
    livePool: async () => [], fetchFlow: async () => ({ fq: -100, oq: -100 }), fetchPower: async () => ({ pgQty: -1 }), fetchCttr: async () => ({ cttr: 50 }), marketState: async () => null, marketIdx: async () => ({ 코스피: 0.2, 코스닥: 0.1 }),
  });
  const at = (hh, mm) => { c.st.clock = Date.parse(`${date0}T00:00:00+09:00`) + (hh * 60 + mm) * MIN; };
  const quote = p => { const st = c.st; st.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 100]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 100]); st.low = Math.min(st.low, p); st.high = Math.max(st.high, p); };
  return { c, A, runs, sent, at, quote, Q };
}

test('R/S Flip(R) · RS20(S) 같은 가상 장부에서 15:10·19:40 회차: 먼저 산 R 만 사고 S 는 겹치는 종목을 SOLO 로 건너뛴다 — 손절선·태그 덮어쓰기 없음', async () => {
  const { c, A, runs, at, quote, Q } = await comboRig();
  try {
    at(15, 10); quote(12000);
    await A.tick();
    const R1 = runs['rsflip-default'] && runs['rsflip-default'].payload, S1 = runs['rs20-default'] && runs['rs20-default'].payload;
    assert.ok(R1 && S1, '두 전략 모두 기록');
    assert.deepEqual(R1.picks.map(p => p.code), ['111111', '222222', '555555', '888888', '333333'], JSON.stringify(R1.stat));
    assert.deepEqual(S1.picks.map(p => p.code), ['111111', '222222', '333333', '555555', '888888'], JSON.stringify(S1.stat));
    for (const code of ['111111', '222222', '333333', '555555', '888888']) {
      assert.ok(R1.orders[code] && ['open', 'filled'].includes(R1.orders[code].st), `R ${code}: ${JSON.stringify(R1.orders[code])}`);
      assert.equal(R1.orders[code].plan.tag, 'RF');
      assert.equal(S1.orders[code].st, 'skipped', `S ${code}: ${JSON.stringify(S1.orders[code])}`);
      assert.match(S1.orders[code].why, /타 전략 보유 중 — SOLO 보호\(rsflip-default 보유 · 전략 간 병합 금지\)/);
      assert.equal(S1.orders[code].kind, 'solo');
    }
    let st = await c.t.paper.state();
    assert.equal(st.positions.filter(p => p.qty > 0).length, 5, 'R 의 5종목만');
    assert.ok(st.positions.every(p => p.sid === 'rsflip-default' && p.plan.tag === 'RF' && p.plan.stop === Math.floor(p.avg * 0.95 / 10) * 10), JSON.stringify(st.positions.map(p => [p.code, p.sid, p.plan.tag, p.plan.stop, p.avg])));
    assert.ok(S1.log.some(l => l.k === 'skip' && /SOLO 보호/.test(l.text)));
    assert.ok(S1.rejected.some(x => /SOLO 보호/.test(x.fails[0] || '')));
    // 19:40 저녁 회차(NXT): 444444·666666 거래대금이 200억으로 늘어 표에 새로 드는데 666666 은 NXT 불가 → R 이 444444 를 먼저 사고, S 는 SOLO 로 건너뛴다
    Q['444444'][1] = 20e9; Q['666666'][1] = 20e9;
    at(19, 41); quote(12000);
    await A.tick();
    const R2 = runs['rsflip-default'].payload, S2 = runs['rs20-default'].payload;
    assert.ok(R2.orders['444444'] && ['open', 'filled'].includes(R2.orders['444444'].st), JSON.stringify(R2.orders['444444']));
    assert.ok(R2.orders['444444'].plan && R2.orders['444444'].plan.tag === 'RF');
    assert.equal(S2.orders['444444'] && S2.orders['444444'].st, 'skipped', JSON.stringify(S2.orders['444444']));
    assert.match(S2.orders['444444'].why, /SOLO 보호\(rsflip-default/);
    st = await c.t.paper.state();
    const p444 = st.positions.find(p => p.code === '444444' && p.qty > 0);
    assert.ok(p444 && p444.sid === 'rsflip-default' && p444.plan.tag === 'RF', '444444 는 R 포지션 하나뿐');
    assert.ok(!st.positions.some(p => p.plan && p.plan.tag === 'RS'), 'S 는 산 종목이 없다');
    assert.ok(S2.log.some(l => l.k === 'skip' && /SOLO 보호/.test(l.text)), JSON.stringify(S2.log.map(l => l.text)));
    assert.ok(R2.log.some(l => /R\/S Flip|저녁|승인/.test(l.text || '')), 'R 저녁 회차 진행');
  } finally { await c.close(); }
});
