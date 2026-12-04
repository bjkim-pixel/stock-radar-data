'use strict';
const assert = require('assert'), NH = require('../newhigh');
let fails = 0; const t = (n, f) => { try { f(); console.log('PASS', n); } catch (e) { fails++; console.log('FAIL', n, e.message); } };
const row = (o = {}) => ({ code: '000001', name: '테스트', sector: '반도체', close: 9500, high_period: 10000, trade_amount: 50e8, ...o });
t('관찰: −15% 이내만, 우선주·유동성 미달 제외', () => {
  assert.ok(NH.watchOf(row()));
  assert.equal(NH.watchOf(row({ close: 8400 })), null);                // −16%
  assert.ok(NH.watchOf(row({ close: 8500 })));                         // 정확히 −15%
  assert.equal(NH.watchOf(row({ name: '삼성전자우' })), null);
  assert.equal(NH.watchOf(row({ trade_amount: 5e8 })), null);
  assert.equal(NH.watchOf(row({ close: 10000 })).newHighPrev, true);
});
t('시장 필터: 전일 > 앞 20일 평균', () => {
  const up = [105, ...Array(20).fill(100)], dn = [95, ...Array(20).fill(100)];
  assert.equal(NH.mktOk(up), true); assert.equal(NH.mktOk(dn), false); assert.equal(NH.mktOk([1, 2, 3]), null);
});
const w = NH.watchOf(row());   // H=10000
t('돌파: +0.5% 이상 · 시가 위 · 체결강도 110', () => {
  const q = { price: 10100, open: 9800, changePct: 6 };
  assert.ok(NH.evaluate(w, q, {}, undefined, null).pass);
  assert.equal(NH.evaluate(w, q, {}, 105, null).pass, false);
  assert.ok(NH.evaluate(w, q, {}, 110, null).pass);
});
t('임박: −3% 이내는 체결강도 130 필요, 그 밖은 탈락', () => {
  const q = { price: 9800, open: 9600, changePct: 3 };
  assert.equal(NH.evaluate(w, q, {}, 120, null).pass, false);
  assert.ok(NH.evaluate(w, q, {}, 130, null).pass);
  assert.equal(NH.evaluate(w, { price: 9500, open: 9400, changePct: 1 }, {}, 200, null).pass, false);
});
t('이미 넘은 종목: +10% 이내만 추격, 그 위는 제외', () => {
  assert.ok(NH.evaluate(w, { price: 10900, open: 10200, changePct: 14 }, {}, 120, null).pass);
  assert.equal(NH.evaluate(w, { price: 11200, open: 10200, changePct: 18 }, {}, 120, null).pass, false);
});
t('상승 추세: 시가 아래·30분 전보다 낮으면 탈락, 상한가 근처 제외', () => {
  assert.equal(NH.evaluate(w, { price: 10100, open: 10200, changePct: 3 }, {}, 120, null).pass, false);
  assert.equal(NH.evaluate(w, { price: 10100, open: 9800, changePct: 3 }, {}, 120, 10150).pass, false);
  assert.ok(NH.evaluate(w, { price: 10100, open: 9800, changePct: 3 }, {}, 120, 10050).pass);
  assert.equal(NH.evaluate(w, { price: 10400, open: 9800, changePct: 29.8 }, {}, 120, null).pass, false);
});
t('점수·사유', () => {
  const ev = NH.evaluate(w, { price: 10100, open: 9800, changePct: 6 }, {}, 130, 10000);
  assert.ok(NH.score(ev.m, w).total > 50); assert.match(NH.reasons(ev.m, w)[0], /돌파/);
});
if (fails) process.exit(1);
