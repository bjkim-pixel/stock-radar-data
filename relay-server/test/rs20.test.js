'use strict';
/* RS20 상위 추종(2026-12-30): 웹 오늘의 종목 "RS20 상위" 표(#tdTopBody13)와 같은 계산 · 유동성 풀 · 상위 10 · K 매도계획 · 글자 S */
const test = require('node:test');
const assert = require('node:assert/strict');
const ST = require('../auto-strategy');
const RS = require('../rs20');

test('순수 함수: pgRound — Postgres round(numeric) 처럼 0에서 먼 쪽으로 반올림(음수 포함)', () => {
  assert.equal(RS.pgRound(12.345, 2), 12.35);
  assert.equal(RS.pgRound(-12.345, 2), -12.35);
  assert.equal(RS.pgRound(0.125, 2), 0.13);
  assert.equal(RS.pgRound(-0.125, 2), -0.13);
  assert.equal(RS.pgRound(47.25, 1), 47.3);
  assert.equal(RS.pgRound(-47.25, 1), -47.3);
  assert.equal(RS.pgRound(100, 1), 100);
});

test('순수 함수: poolOk — 웹 todayLiqOk 와 같음(시총 1,000억 이상 & 오늘 거래대금 10억 이상)', () => {
  assert.equal(RS.LIQ_CAP, 1e11); assert.equal(RS.LIQ_AMT, 1e9); assert.equal(RS.TOP, 10);
  assert.equal(RS.poolOk({ market_cap: 1e11 }, { amt: 1e9 }), true);
  assert.equal(RS.poolOk({ market_cap: 1e11 - 1 }, { amt: 1e9 }), false);
  assert.equal(RS.poolOk({ market_cap: 1e11 }, { amt: 1e9 - 1 }), false);
  assert.equal(RS.poolOk({}, { amt: 1e9 }), false);
  assert.equal(RS.poolOk({ market_cap: 1e11 }, {}), false);
});

test('순수 함수: scores — ret20 = 현재가/20거래일 전 종가 − 1 · 유니버스 평균 차감(round 2) · percent_rank 백분위(round 1)', () => {
  const rows = ['A', 'B', 'C', 'D', 'E', 'F', 'G'].map(c => ({ code: c }));
  const base = new Map(rows.map(r => [r.code, { close_20: 100, base_date: '2026-11-30' }]));
  const qm = new Map([
    ['A', { price: 110 }], ['B', { price: 105 }], ['C', { price: 100 }], ['D', { price: 95 }], ['E', { price: 90 }],   // ret20 +10,+5,0,−5,−10 → 평균 0
    ['F', { price: 0 }],        // 현재가 0 → 유니버스에서 빠짐
    // G 는 시세 없음 → 빠짐
  ]);
  const s = RS.scores(rows, qm, base);
  assert.equal(s.n, 5); assert.ok(Math.abs(s.mkt) < 1e-9, String(s.mkt));
  assert.equal(s.map.get('A').vs, 10); assert.equal(s.map.get('A').pctl, 100);
  assert.equal(s.map.get('B').vs, 5); assert.equal(s.map.get('B').pctl, 75);
  assert.equal(s.map.get('C').vs, 0); assert.equal(s.map.get('C').pctl, 50);
  assert.equal(s.map.get('D').vs, -5); assert.equal(s.map.get('D').pctl, 25);
  assert.equal(s.map.get('E').vs, -10); assert.equal(s.map.get('E').pctl, 0);
  assert.ok(!s.map.has('F') && !s.map.has('G'));
  // close_20 없음 / 0 → 빠짐 · 동점은 같은 순위
  const base2 = new Map([['A', { close_20: 100 }], ['B', { close_20: 100 }], ['C', { close_20: null }]]);
  const qm2 = new Map([['A', { price: 110 }], ['B', { price: 110 }], ['C', { price: 200 }]]);
  const s2 = RS.scores([{ code: 'A' }, { code: 'B' }, { code: 'C' }], qm2, base2);
  assert.equal(s2.n, 2);
  assert.equal(s2.map.get('A').vs, 0); assert.equal(s2.map.get('B').vs, 0);
  assert.equal(s2.map.get('A').pctl, 0); assert.equal(s2.map.get('B').pctl, 0, '동점은 같은 백분위(rank 1)');
  assert.equal(RS.scores([], new Map(), new Map()).n, 0);
  assert.equal(RS.scores([], new Map(), new Map()).mkt, null);
});

test('순수 함수: table — 유동성 풀 통과 & rs20_pctl 내림차순 → 동점 rs20_vs_mkt 내림차순 → 코드 순 상위 10', () => {
  const codes = Array.from({ length: 13 }, (_, i) => String(i + 1).padStart(6, '0'));
  const rows = codes.map((code, i) => ({ code, name: 'N' + i, sector: 'IT', market_cap: 2e11, ma60: 9000, ma120: 8000 }));
  rows[11].market_cap = 5e10;                                    // 000012 시총 탈락
  const qm = new Map(codes.map((code, i) => [code, { price: 100 + i, amt: 5e9, changePct: 1, name: 'N' + i }]));
  qm.set('000010', { price: 109, amt: 5e8, changePct: 1, name: 'N9' });   // 000010 거래대금 5억 → 풀에서 빠짐
  const base = new Map(codes.map(code => [code, { close_20: 100, base_date: '2026-11-30' }]));
  const T = RS.table(rows, qm, base);
  assert.equal(T.length, 10, '표시 개수 상위 10');
  assert.ok(!T.some(x => x.code === '000012' || x.code === '000010'), '유동성 탈락 없음');
  for (let i = 1; i < T.length; i++) assert.ok(T[i - 1].rs20_pctl >= T[i].rs20_pctl, 'pctl 내림차순');
  assert.equal(T[0].code, '000013', '가장 강한 000013(price 112) 이 1위');
  assert.equal(T[0].rs20_pctl, 100); assert.ok(T[0].rs20_vs_mkt > 0); assert.equal(T[0].close_20, 100); assert.equal(T[0].base_date, '2026-11-30');
  assert.deepEqual(T.map(x => x.code), ['000013', '000011', '000009', '000008', '000007', '000006', '000005', '000004', '000003', '000002']);
  // 동점: 모두 같은 vs → 코드 순
  const flatQ = new Map(codes.map(code => [code, { price: 100, amt: 5e9, name: code }]));
  const T2 = RS.table(rows, flatQ, base);
  assert.deepEqual(T2.map(x => x.code), ['000001', '000002', '000003', '000004', '000005', '000006', '000007', '000008', '000009', '000010']);
  assert.ok(T2.every(x => x.rs20_pctl === 0 && x.rs20_vs_mkt === 0));
});

test('gate: 추가 조건은 기본으로 모두 꺼짐 — 켜면 정배열 · 당일 상승 · 거래대금 하한', () => {
  const x = { price: 100, ma60: 90, ma120: 80, chg: 1, amt: 100e8 };
  assert.equal(RS.gate(x, {}), null);
  assert.match(RS.gate({ ...x, chg: 0 }, { tfUpOnly: true }), /당일 상승 아님/);
  assert.match(RS.gate({ ...x, chg: null }, { tfUpOnly: true }), /읽지 못함/);
  assert.match(RS.gate({ ...x, amt: 99e8 }, { amtMinEok: 100 }), /거래대금 99억/);
  assert.match(RS.gate({ ...x, ma120: 95 }, { maTrend: true }), /정배열 아님/);
  assert.equal(RS.gate(x, { tfUpOnly: true, amtMinEok: 100, maTrend: true }), null);
});

test('기본 전략 rs20-default: 켜진 채 들어 있고 · 글자 S · 15:10 선정 + 19:40 저녁 · 종목당 100만원 × 10종목 · K 매도계획', () => {
  const b = ST.BUILTIN.find(x => x.id === 'rs20-default');
  assert.ok(b && b.kind === 'intraday' && b.builtin === true && !b.off, '기본 켜짐');
  assert.equal(b.name, 'RS20 상위 추종');
  assert.ok(ST.ENUM.selector.rs20, 'selector 선택지에 있음');
  const v = ST.validate('intraday', { ...ST.defaults('intraday'), ...b.preset });
  assert.ok(v.val, JSON.stringify(v.errs));
  const p = v.val;
  assert.equal(p.selector, 'rs20'); assert.equal(p.selectAt, '15:10'); assert.equal(p.execMode, 'paper');
  assert.equal(p.perStockKrw, 1000000); assert.equal(p.maxBuys, 10); assert.equal(p.poolTop, 10); assert.equal(p.notifyTop, 10);
  assert.equal(p.buyType, 'market'); assert.equal(p.approval, 'auto');
  assert.equal(p.tfEveOn, true); assert.equal(p.tfEveAt, '19:40');
  assert.equal(p.maTrend, false); assert.equal(p.tfUpOnly, false); assert.equal(p.amtMinEok, 0);
  assert.equal(p.retryUnfilled, false);
  for (const k of Object.keys(ST.K_EXIT)) assert.equal(p[k], ST.K_EXIT[k], 'K 기준: ' + k);
  const T = ST.timesOf(p, ST.defaults('closing'));
  assert.equal(T.sel, 15 * 60 + 10); assert.equal(T.deadline, 15 * 60 + 15); assert.equal(T.eve, 19 * 60 + 40);
  const L = ST.lettersOf([{ id: 'rs20-default', kind: 'intraday', enabled: true }, { id: 'rsflip-default', kind: 'intraday', enabled: true }, { id: 'x-new', kind: 'intraday', enabled: true }]);
  assert.equal(L['rs20-default'], 'S'); assert.equal(L['rsflip-default'], 'R');
  assert.equal(L['x-new'], 'B', '새 전략은 S 를 쓰지 않음');
  assert.ok(ST.validate('intraday', { ...p, tfEveAt: '19:50' }).val);
  assert.ok(ST.validate('intraday', { ...p, tfEveOn: false }).val);
});

test('K 매도계획: rs20 전략은 isGeneral 이라 저장·불러오기 모두 K 기준으로 고정', async () => {
  assert.equal(ST.isGeneral('intraday', { selector: 'rs20' }), true);
  const db = { rows: [], writes: 0, versions: [] };
  const io = {
    sbGet: async p => p.startsWith('auto_strategies') ? JSON.parse(JSON.stringify(db.rows)) : p.startsWith('auto_strategy_versions') ? db.versions.slice().reverse() : [],
    sbWrite: async (p, m, b) => { db.writes++; if (p.startsWith('auto_strategies')) b.forEach(x => { const i = db.rows.findIndex(r => r.id === x.id); if (i >= 0) db.rows[i] = { ...db.rows[i], ...x }; else db.rows.push(x); }); else db.versions.push(...b); },
  };
  const st = ST.createStore(io);
  const L = await st.list(true), rs = L.find(r => r.id === 'rs20-default');
  assert.ok(rs && rs.enabled === true, '기본 전략으로 켜진 채 추가됨');
  assert.equal(rs.params.selector, 'rs20'); assert.equal(rs.params.maxBuys, 10);
  for (const k of Object.keys(ST.K_EXIT)) assert.equal(rs.params[k], ST.K_EXIT[k], '불러온 기본 전략 K: ' + k);
  const s = await st.save('rs20-default', { params: { stopPct: 9, tpStyle: 'fixed', runnerPct: 0, trail: 10 } }, 'site');
  assert.equal(s.ok, true);
  const after = (await st.list(true)).find(r => r.id === 'rs20-default');
  for (const k of Object.keys(ST.K_EXIT)) assert.equal(after.params[k], ST.K_EXIT[k], '저장 뒤에도 K: ' + k);
  const old = { ...ST.defaults('intraday'), selector: 'rs20', stopPct: 10, tpStyle: 'fixed', tp1Pct: 30, tp2Pct: 50, runnerPct: 0, ratchet: false, trail: 10, flatOn: true };
  const st2 = ST.createStore({ ...io, sbGet: async p => p.startsWith('auto_strategies') ? [{ id: 'rs20-old', name: '옛 RS20', kind: 'intraday', enabled: true, archived: false, builtin: false, version: 1, params: old }] : [] });
  const row = (await st2.list(true)).find(r => r.id === 'rs20-old');
  for (const k of Object.keys(ST.K_EXIT)) assert.equal(row.params[k], ST.K_EXIT[k], '옛 저장본 K: ' + k);
});
