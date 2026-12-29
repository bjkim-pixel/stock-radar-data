'use strict';
const test = require('node:test'), assert = require('node:assert/strict');
const X = require('../auto-exec'), S = require('../auto-strategy');

test('fixedPlan: +6%·+9% 두 단계, 50/50', () => {
  const r = X.fixedPlan(10000, 100, { tp1Pct: 6, tp2Pct: 9, tp1Share: 50 });
  assert.deepEqual(r.steps, [{ n: 1, p: 10600, q: 50 }, { n: 2, p: 10900, q: 50 }]);
  assert.equal(r.target, 10900);
});
test('fixedPlan: 1주면 한 단계, 호가 단위 올림, 수량 합 보존', () => {
  assert.equal(X.fixedPlan(10000, 1, {}).steps.length, 1);
  const r = X.fixedPlan(53300, 18, { tp1Pct: 6, tp2Pct: 9, tp1Share: 50 });
  assert.equal(r.steps.reduce((a, x) => a + x.q, 0), 18);
  assert.ok(r.steps[0].p >= 53300 * 1.06 && r.steps[1].p >= 53300 * 1.09);
});
test('makeOrder: fixed 방식은 매물대와 무관하게 6/9% 단계 + 손절 −3%', () => {
  const q = { price: 20000, open: 19500, bids: [{ p: 19950, q: 100 }], amt: 5e9 };
  const o = X.makeOrder({ q, rows: [], perStockKrw: 1000000, opt: { tpStyle: 'fixed', stopPct: 3, tp1Pct: 6, tp2Pct: 9, tp1Share: 50, ratchet: true } });
  assert.ok(!o.skip);
  assert.equal(o.plan.steps.length, 2);
  assert.ok(Math.abs(o.plan.steps[0].p / o.buy - 1.06) < 0.01 && Math.abs(o.plan.steps[1].p / o.buy - 1.09) < 0.01);
  assert.equal(o.plan.target, o.plan.steps[1].p);
  assert.equal(o.plan.stop, X.floorTick(o.buy * 0.97));
});
test('시동 기본 전략은 2026-12-29 매도계획 K 통일로 손절 −5% · 새 방식(+1R/중간/목표 + 러너 20%) · fixed 일 때 tp2<=tp1 은 거부', () => {
  const b = S.BUILTIN.find(x => x.id === 'ignite-default');
  const v = S.validate('intraday', b.preset);
  assert.ok(v.val, JSON.stringify(v.errs));
  assert.equal(v.val.tpStyle, 'r'); assert.equal(v.val.stopPct, 5); assert.equal(v.val.runnerPct, 20); assert.equal(v.val.ratchet, true); assert.equal(v.val.trail, 2); assert.equal(v.val.flatOn, false);
  const bad = S.validate('intraday', { ...b.preset, tpStyle: 'fixed', tp1Pct: 9, tp2Pct: 6 });
  assert.ok(bad.errs && bad.errs.some(e => e.key === 'tp2Pct'));
});
test('makeOrder: buyType market 이면 최우선 매도 호가 기준 시장가, 손절 3% · 목표 +9%(손익비 1:3)', () => {
  const q = { price: 20000, open: 19500, bids: [{ p: 19950, q: 100 }], asks: [{ p: 20050, q: 50 }, { p: 20100, q: 80 }], amt: 5e9 };
  const o = X.makeOrder({ q, rows: [], perStockKrw: 1000000, opt: { buyType: 'market', tpStyle: 'fixed', stopPct: 3, ratchet: true } });
  assert.equal(o.market, true); assert.equal(o.buy, 20050); assert.equal(o.pick, 'ask1');
  const rr = (o.target - o.buy) / (o.buy - o.plan.stop);
  assert.ok(rr > 2.5 && rr < 3.2, String(rr));
  const l = X.makeOrder({ q, rows: [], perStockKrw: 1000000, opt: { tpStyle: 'fixed', stopPct: 3 } });
  assert.equal(l.market, false);
});
test('시동 기본 전략은 시장가 매수', () => {
  const b = S.BUILTIN.find(x => x.id === 'ignite-default');
  assert.equal(S.validate('intraday', b.preset).val.buyType, 'market');
  assert.equal(S.defaults('intraday').buyType, 'limit');
});

test('fixedPlan: tp2Fixed 면 2단계는 트레일 0(도달 즉시) — 전략 I', () => {
  const r = X.fixedPlan(10000, 100, { tp1Pct: 10, tp2Pct: 20, tp1Share: 50, tp2Fixed: true });
  assert.deepEqual(r.steps, [{ n: 1, p: 11000, q: 50 }, { n: 2, p: 12000, q: 50, t: 0 }]);
  const TR = require('../trail'), st = { n: 2, p: 12000, q: 50, t: 0 };
  assert.equal(TR.trailUpdate(st, 12000, 12000, 0).fire, true, '도달 즉시 발동');
  assert.equal(TR.trailUpdate({ n: 1, p: 11000, q: 50 }, 11000, 11000, 10).fire, false, '트레일 단계는 도달만으로 팔지 않음');
  assert.equal(TR.shouldKick({ stop: 0, trail: 10, steps: [{ p: 12000, armed: true, peak: 12100, t: 0 }] }, 12100, 12100), true);
});
