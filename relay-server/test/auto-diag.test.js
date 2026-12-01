'use strict';
const test = require('node:test'), assert = require('node:assert/strict');
const { createDiag } = require('../auto-diag');
const { baseWhy } = require('../auto');
test('복기 진단: 가장 통과에 가까운 첫 시점 보관 · 통과 첫 시각 · 재시작 시 기존 기록 이어받음', async () => {
  let t = Date.parse('2026-12-01T00:20:00Z'); const writes = [];
  const g = createDiag({ sbGet: async () => [{ trade_date: '2026-12-01', strategy_id: 'S', code: '000002', stage: 'rank', fails: ['x'], v: {}, n: 3 }], sbWrite: async (p, m, b) => writes.push(...b), now: () => t, flushMs: 1e9 });
  await g.rec('2026-12-01', 'S', [{ code: '000001', name: 'A', stage: 'base', fails: ['a', 'b'], v: { price: 100 } }, { code: '000002', stage: 'base', fails: ['z'] }]);
  t += 600e3; await g.rec('2026-12-01', 'S', [{ code: '000001', stage: 'eval', fails: ['체결강도 90%'], v: { price: 110 } }]);
  t += 600e3; await g.rec('2026-12-01', 'S', [{ code: '000001', stage: 'base', fails: ['a'], v: { price: 105 } }]);
  t += 600e3; await g.rec('2026-12-01', 'S', [{ code: '000001', stage: 'pass', fails: [], v: { price: 120 } }]);
  await g.flush();
  const r1 = writes.filter(w => w.code === '000001').pop(), r2 = writes.find(w => w.code === '000002');
  assert.equal(r1.stage, 'pass'); assert.equal(r1.pass_px, 120); assert.equal(r1.n, 4); assert.ok(r1.pass_at);
  assert.equal(r2.stage, 'rank', '재시작 전 더 가까운 기록 유지');
});
test('baseWhy: 1차 탈락 사유를 모두 모음', () => {
  const P = { maTrend: true, smx: 'cont_stall', amtMinEok: 100, openRiseMax: 8 };
  const scr = { '000001': { close: 90, ma60: 100, ma120: 110 } };
  const f = baseWhy({ code: '000001', name: '가나', price: 110, open: 100, changePct: 12, amt: 50e8 }, scr, {}, P);
  assert.deepEqual(f.length, 4);
  assert.match(f.join(','), /추세/); assert.match(f.join(','), /매집/); assert.match(f.join(','), /거래대금 50억/); assert.match(f.join(','), /시가 대비/);
});
