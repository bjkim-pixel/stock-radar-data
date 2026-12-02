'use strict';
const test = require('node:test'), assert = require('node:assert/strict');
const O = require('../overhead');
const mk = (n, f) => Array.from({ length: n }, (_, i) => f(i));
test('위쪽 매물대: 현재가~+50% 구간의 양수 개인 순매수만 합산', () => {
  const rows = [{ c: 120, ind: 5e8 }, { c: 130, ind: 3e8 }, { c: 140, ind: -9e8 }, { c: 400, ind: 7e8 }, { c: 100, ind: 0 }];   // 마지막 종가 100 → 구간 100~150
  assert.equal(O.overheadWon(rows), 8e8);   // 120·130 는 양수 합, 140 은 음수 구간(제외), 400 은 구간 밖
  assert.equal(O.overheadWon([{ c: 100, ind: 5e8 }]), 0);
});
test('금융·지주·우선주 제외', () => {
  assert.equal(O.isFinance('BNK금융지주', ''), true);
  assert.equal(O.isFinance('삼현', '전기·전자'), false);
  assert.equal(O.isPref('삼성전자우'), true);
  const h = mk(40, i => ({ d: i, c: 100, h: 101, a: 5e9, mc: 1e11, ind: 0 }));
  assert.equal(O.watchOf('1', 'XX홀딩스', '', h), null);
  assert.ok(O.watchOf('2', '삼현', '', h));
});
test('관찰 목록: 유동성 하한·매물대 상한', () => {
  const h = mk(40, i => ({ d: i, c: 100 + (i % 2), h: 103, a: 5e9, mc: 1e11, ind: 1e8 }));
  assert.ok(O.watchOf('1', 'A', '', h, { ...O.DEF }));
  assert.equal(O.watchOf('1', 'A', '', h, { ...O.DEF, liqMinEok: 100 }), null);
  const heavy = mk(40, i => ({ d: i, c: i < 39 ? 120 : 100, h: 121, a: 5e9, mc: 1e11, ind: 5e9 }));   // 위에 큰 매물대
  assert.equal(O.watchOf('1', 'A', '', heavy), null);
});
test('트리거: 거래대금 3배 · 변동폭 1.5배 · 전일 고가 돌파 · 체결강도', () => {
  const h = mk(40, i => ({ d: i, c: i % 2 ? 100 : 102, h: 103, a: 5e9, mc: 1e11, ind: 0 }));
  const w = O.watchOf('1', 'A', '', h), q = { price: 109, changePct: 8, amt: 2e10 };
  assert.equal(O.evaluate(w, q, {}, 120).pass, true);
  assert.match(O.evaluate(w, { ...q, amt: 1e9 }, {}, 120).fails[0], /거래대금/);
  assert.match(O.evaluate(w, { ...q, price: 102, changePct: 8 }, {}, 120).fails.join(), /미돌파/);
  assert.match(O.evaluate(w, q, {}, 100).fails.join(), /체결강도/);
  assert.match(O.evaluate(w, q, {}, null).fails.join(), /자료 없음/);
  assert.match(O.evaluate(w, { ...q, changePct: 2 }, {}, 120).fails.join(), /상승/);
  assert.match(O.evaluate(w, { ...q, changePct: 29.8 }, {}, 120).fails.join(), /상한가/);
});
test('점수·사유', () => {
  const h = mk(40, i => ({ d: i, c: 100, h: 101, a: 5e9, mc: 1e11, ind: 0 }));
  const w = O.watchOf('1', 'A', '', h), ev = O.evaluate(w, { price: 110, changePct: 10, amt: 3e10 }, {}, 130);
  assert.ok(ev.pass); const s = O.score(ev.m, w); assert.ok(s.total > 40 && s.total <= 120);
  assert.equal(O.reasons(ev.m, w).length, 3);
});
