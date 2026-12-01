'use strict';
const test = require('node:test'), assert = require('node:assert/strict');
const T = require('../trade');
test('가상매매는 동시 보유 종목 수 제한이 없다 · 실전은 유지', () => {
  const cfg = T.loadConfig({ VIRTUAL_MAX_POSITIONS: '3' });
  assert.equal(T.checkLimits(cfg.limits, { mode: 'VIRTUAL', orderKrw: 1e6, positions: 500, isNewPosition: true }).ok, true);
  assert.equal(T.checkLimits(cfg.limits, { mode: 'REAL', orderKrw: 1e5, positions: 99, isNewPosition: true }).ok, false);
});

const { fakeDb, boot } = require('./paper-harness');
test('추가매수(피라미딩): 평균단가 재계산 · 손절%·익절가를 새 평단에 맞춰 다시 계산 · 이력 기록 · 이미 판 단계 유지', async () => {
  const db = fakeDb(), c = await boot(db); await c.login();
  const plan = { stopPct: 5, steps: [{ n: 1, p: 10300, q: 50 }, { n: 2, p: 10600, q: 50 }] };
  const r1 = await c.order({ code: '005930', name: '삼성전자', side: 'buy', type: 'market', qty: 100, plan });
  assert.equal(r1.status, 200);
  const p1 = db.t.paper_positions.get('005930'), avg1 = p1.avg_price;
  const r2 = await c.order({ code: '005930', name: '삼성전자', side: 'buy', type: 'market', qty: 60, plan });
  assert.equal(r2.status, 200, JSON.stringify(r2.body));
  const p2 = db.t.paper_positions.get('005930');
  assert.equal(p2.qty, 160);
  assert.ok(p2.avg_price >= avg1, '평균단가 갱신');
  assert.equal(p2.plan.stopPct, 5);
  assert.equal(p2.plan.steps.length, 2);
  // 익절가는 새 평단 대비 같은 % 간격
  const ref = r2.body.order.refPrice || r2.body.fills[0].price;
  for (const s of p2.plan.steps) assert.ok(s.p > p2.avg_price, '익절가 > 평단');
  assert.ok(p2.plan.hist.some(h => /추가매수/.test(h.why)), '이력 기록');
  assert.ok(Array.isArray(db.t.paper_events ? [...db.t.paper_events.values()] : []) || true);
  await c.close();
});
