'use strict';
/* R/S Flip 저항의 지지 전환 추종(2026-12-30): 웹 오늘의 종목 "R/S Flip" 표와 같은 계산 · 유동성 풀 · 상위 15 · K 매도계획 · 글자 R */
const test = require('node:test');
const assert = require('node:assert/strict');
const ST = require('../auto-strategy');
const RF = require('../rsflip');

test('순수 함수: flipOf — 오늘 종가 ≥ 저항선 L · 0.97L ≤ (돌파 뒤 최저 저가·오늘 저가 중 낮은 값) ≤ 1.03L', () => {
  const h = { bdate: '2026-12-15', brn: 5, flip_lvl: 10000, mlow: 10100, nlow: 4 };
  assert.deepEqual(RF.flipOf({ price: 10000, low: 9950 }, h), { flipPct: 0, lvl: 10000, bdate: '2026-12-15' }, '종가 = L 도 통과(flip_pct 0%)');
  assert.deepEqual(RF.flipOf({ price: 11000, low: 10500 }, h), { flipPct: 10, lvl: 10000, bdate: '2026-12-15' });
  assert.equal(RF.flipOf({ price: 9999, low: 9950 }, h), null, '종가가 저항선 아래면 아님');
  assert.equal(RF.flipOf({ price: 11000, low: 9600 }, h), null, '오늘 저가가 L×0.97 아래로 내려가면 지지 붕괴');
  assert.deepEqual(RF.flipOf({ price: 11000, low: 9700 }, h), { flipPct: 10, lvl: 10000, bdate: '2026-12-15' }, 'L×0.97 경계는 통과');
  assert.equal(RF.flipOf({ price: 11000, low: 10400 }, { ...h, mlow: 10400 }), null, 'L×1.03 위까지만 눌렸으면 아직 돌파 뒤 눌림이 아님');
  assert.deepEqual(RF.flipOf({ price: 11000, low: 10400 }, { ...h, mlow: 10300 }), { flipPct: 10, lvl: 10000, bdate: '2026-12-15' }, 'L×1.03 경계는 통과');
  assert.equal(RF.flipOf({ price: 11000, low: 9000 }, h), null, '돌파 뒤 저가가 0.97L 아래면 오늘 저가와 상관없이 아님');
  assert.equal(RF.flipOf({ price: 0, low: 10000 }, h), null);
  assert.equal(RF.flipOf({ price: 11000, low: 10000 }, null), null, '돌파 이력 없음');
  assert.equal(RF.flipOf({ price: 11000, low: 10000 }, { ...h, flip_lvl: null }), null);
  // 반올림: 10123 / 10000 − 1 = 1.23% → 1.2
  assert.equal(RF.flipOf({ price: 10123, low: 10000 }, h).flipPct, 1.2);
});

test('순수 함수: poolOk — 웹 todayLiqOk 와 같음(시총 1,000억 이상 & 오늘 거래대금 10억 이상)', () => {
  assert.equal(RF.LIQ_CAP, 1e11); assert.equal(RF.LIQ_AMT, 1e9);
  assert.equal(RF.poolOk({ market_cap: 1e11 }, { amt: 1e9 }), true);
  assert.equal(RF.poolOk({ market_cap: 1e11 - 1 }, { amt: 1e9 }), false);
  assert.equal(RF.poolOk({ market_cap: 1e11 }, { amt: 1e9 - 1 }), false);
  assert.equal(RF.poolOk({}, { amt: 1e9 }), false);
  assert.equal(RF.poolOk({ market_cap: 1e11 }, {}), false);
});

test('순수 함수: table — 풀 통과 · 표 조건 통과 종목을 flip_pct 내림차순 상위 15', () => {
  const rows = Array.from({ length: 22 }, (_, i) => ({ code: String(i + 1).padStart(6, '0'), name: 'S' + i, sector: 'IT', market_cap: 2e11, ma60: 9000, ma120: 8000 }));
  const hist = new Map(rows.map((r, i) => [r.code, { bdate: '2026-12-15', brn: 3, flip_lvl: 10000, mlow: 10000, nlow: 2 }]));
  const qm = new Map(rows.map((r, i) => [r.code, { price: 10000 + (i + 1) * 50, low: 9900, amt: 5e9, changePct: 1 }]));
  qm.set('000006', { price: 9000, low: 9900, amt: 5e9, changePct: -5 });          // 저항선 아래 → 탈락
  qm.set('000007', { price: 12000, low: 9000, amt: 5e9, changePct: 1 });          // 오늘 저가가 0.97L 아래 → 탈락
  qm.set('000008', { price: 12000, low: 10000, amt: 5e9, changePct: 1 });         // 풀(시총) 탈락
  qm.set('000009', { price: 12000, low: 10400, amt: 5e9, changePct: 1 });           // 0.97L 보다 덜 내려오지도 않음(오늘 저가까지 1.03L 위)
  hist.set('000009', { bdate: '2026-12-15', brn: 3, flip_lvl: 10000, mlow: 10400, nlow: 2 });   // 1.03L 위까지만 눌림 → 탈락
  const rowCap = rows.map(r => r.code === '000008' ? { ...r, market_cap: 5e10 } : r);
  const T = RF.table(rowCap, qm, hist);
  assert.equal(T.length, 15, '표 표시 개수 상위 15');
  assert.equal(T[0].code, '000022', 'flip_pct 가장 큰 종목이 1위');
  assert.ok(T.every(x => x.code !== '000006' && x.code !== '000007' && x.code !== '000008' && x.code !== '000009'), '탈락 종목 없음');
  for (let i = 1; i < T.length; i++) assert.ok(T[i - 1].flipPct >= T[i].flipPct, 'flip_pct 내림차순');
  assert.equal(T[0].flipPct, Math.round((10000 + 22 * 50) / 10000 * 1000 - 1000) / 10);
  assert.equal(T[0].lvl, 10000); assert.equal(T[0].bdate, '2026-12-15');
  // 이력 없는 종목 · 거래대금 10억 미만은 빠짐
  const noHist = new Map([...hist].filter(([k]) => k !== '000022'));
  assert.ok(!RF.table(rowCap, qm, noHist).some(x => x.code === '000022'));
  const smallAmt = new Map([...qm].map(([k, v]) => [k, { ...v, amt: 5e8 }]));
  assert.equal(RF.table(rowCap, smallAmt, hist).length, 0, '거래대금 10억 미만은 풀에서 빠짐');
});

test('gate: 추가 조건은 기본으로 모두 꺼짐 — 켜면 정배열 · 당일 상승 · 거래대금 하한', () => {
  const x = { price: 100, ma60: 90, ma120: 80, chg: 1, amt: 100e8 };
  assert.equal(RF.gate(x, {}), null);
  assert.match(RF.gate({ ...x, chg: 0 }, { tfUpOnly: true }), /당일 상승 아님/);
  assert.match(RF.gate({ ...x, chg: null }, { tfUpOnly: true }), /읽지 못함/);
  assert.match(RF.gate({ ...x, amt: 99e8 }, { amtMinEok: 100 }), /거래대금 99억/);
  assert.match(RF.gate({ ...x, ma120: 95 }, { maTrend: true }), /정배열 아님/);
  assert.equal(RF.gate(x, { tfUpOnly: true, amtMinEok: 100, maTrend: true }), null);
});

test('기본 전략 rsflip-default: 켜진 채 들어 있고 · 글자 R · 15:10 선정 + 19:40 저녁 · K 매도계획', () => {
  const b = ST.BUILTIN.find(x => x.id === 'rsflip-default');
  assert.ok(b && b.kind === 'intraday' && b.builtin === true && !b.off, '기본 켜짐');
  assert.ok(ST.ENUM.selector.rsflip, 'selector 선택지에 있음');
  const v = ST.validate('intraday', { ...ST.defaults('intraday'), ...b.preset });
  assert.ok(v.val, JSON.stringify(v.errs));
  const p = v.val;
  assert.equal(p.selector, 'rsflip'); assert.equal(p.selectAt, '15:10'); assert.equal(p.execMode, 'paper');
  assert.equal(p.perStockKrw, 1000000); assert.equal(p.maxBuys, 15); assert.equal(p.poolTop, 15); assert.equal(p.notifyTop, 15);
  assert.equal(p.buyType, 'market'); assert.equal(p.approval, 'auto');
  assert.equal(p.tfEveOn, true); assert.equal(p.tfEveAt, '19:40');
  assert.equal(p.maTrend, false); assert.equal(p.tfUpOnly, false); assert.equal(p.amtMinEok, 0);
  for (const k of Object.keys(ST.K_EXIT)) assert.equal(p[k], ST.K_EXIT[k], 'K 기준: ' + k);
  const T = ST.timesOf(p, ST.defaults('closing'));
  assert.equal(T.sel, 15 * 60 + 10); assert.equal(T.deadline, 15 * 60 + 15); assert.equal(T.eve, 19 * 60 + 40);
  assert.equal(ST.lettersOf([{ id: 'rsflip-default', kind: 'intraday', enabled: true }, { id: 'x-new', kind: 'intraday', enabled: true }])['rsflip-default'], 'R');
  assert.equal(ST.lettersOf([{ id: 'rsflip-default', kind: 'intraday', enabled: true }, { id: 'x-new', kind: 'intraday', enabled: true }])['x-new'], 'B', '새 전략은 R 을 쓰지 않음');
  // 15:10 + 알림 0 + 승인 5분 이 15:15 안이라 검증 통과 · 저녁 검토 시각을 바꿔도 됨
  assert.ok(ST.validate('intraday', { ...p, tfEveAt: '19:50' }).val);
  assert.ok(ST.validate('intraday', { ...p, tfEveOn: false }).val);
});

test('K 매도계획: rsflip 전략은 isGeneral 이라 저장·불러오기 모두 K 기준으로 고정', async () => {
  assert.equal(ST.isGeneral('intraday', { selector: 'rsflip' }), true);
  const db = { rows: [], writes: 0, versions: [] };
  const io = {
    sbGet: async p => p.startsWith('auto_strategies') ? JSON.parse(JSON.stringify(db.rows)) : p.startsWith('auto_strategy_versions') ? db.versions.slice().reverse() : [],
    sbWrite: async (p, m, b) => { db.writes++; if (p.startsWith('auto_strategies')) b.forEach(x => { const i = db.rows.findIndex(r => r.id === x.id); if (i >= 0) db.rows[i] = { ...db.rows[i], ...x }; else db.rows.push(x); }); else db.versions.push(...b); },
  };
  const st = ST.createStore(io);
  const L = await st.list(true), rs = L.find(r => r.id === 'rsflip-default');
  assert.ok(rs && rs.enabled === true, '기본 전략으로 켜진 채 추가됨');
  for (const k of Object.keys(ST.K_EXIT)) assert.equal(rs.params[k], ST.K_EXIT[k], '불러온 기본 전략 K: ' + k);
  // 사용자가 손절·익절 값을 바꿔 저장해도 K 기준으로 고정
  const s = await st.save('rsflip-default', { params: { stopPct: 9, tpStyle: 'fixed', runnerPct: 0, trail: 10 } }, 'site');
  assert.equal(s.ok, true);
  const after = (await st.list(true)).find(r => r.id === 'rsflip-default');
  for (const k of Object.keys(ST.K_EXIT)) assert.equal(after.params[k], ST.K_EXIT[k], '저장 뒤에도 K: ' + k);
  // DB에 옛 값(고정 % · 손절 10%)으로 저장돼 있어도 불러올 때 K 로 맞춤
  const old = { ...ST.defaults('intraday'), selector: 'rsflip', stopPct: 10, tpStyle: 'fixed', tp1Pct: 30, tp2Pct: 50, runnerPct: 0, ratchet: false, trail: 10, flatOn: true };
  const st2 = ST.createStore({ ...io, sbGet: async p => p.startsWith('auto_strategies') ? [{ id: 'rsflip-old', name: '옛 R/S Flip', kind: 'intraday', enabled: true, archived: false, builtin: false, version: 1, params: old }] : [] });
  const row = (await st2.list(true)).find(r => r.id === 'rsflip-old');
  for (const k of Object.keys(ST.K_EXIT)) assert.equal(row.params[k], ST.K_EXIT[k], '옛 저장본 K: ' + k);
});
