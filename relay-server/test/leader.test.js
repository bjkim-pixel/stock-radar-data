'use strict';
const assert = require('assert'), LD = require('../leader');
let fails = 0; const t = (n, f) => { try { f(); console.log('PASS', n); } catch (e) { fails++; console.log('FAIL', n, e.message); } };
const row = (code, o = {}) => ({ code, name: '종목' + code, sector: 'IT', close: 105, ma20: 100, ma60: 90, pct_from_high: -3, trade_amount: 1e10, change_pct: 1, weight_per_share: 1, is_new_high: false, ...o });
t('네 목록 합집합 ∩ 상승 추세 · 우선주·추세 이탈 제외', () => {
  const rows = [row('A', { trade_amount: 9e10 }), row('B', { change_pct: 20 }), row('C', { weight_per_share: 9 }), row('D', { is_new_high: true, pct_from_high: 0 }),
    row('E', { trade_amount: 8e10, close: 95 }),                 // 종가 < 20일선 → 제외
    row('F', { trade_amount: 7e10, pct_from_high: -12 }),         // 52주 최고종가 −10% 밖 → 제외
    row('G', { trade_amount: 6e10, name: '삼성전자우' }),          // 우선주
    row('H', { trade_amount: 1, change_pct: -1, weight_per_share: 0 })];
  const w = LD.watchList(rows, { ldTopN: 4 });
  assert.deepEqual(w.map(x => x.code).sort(), ['A', 'B', 'C', 'D']);
  assert.ok(w.find(x => x.code === 'A').tags[0].startsWith('거래대금 1위')); assert.ok(w.find(x => x.code === 'D').tags.includes('52주 신고가'));
});
t('여러 목록에 겹칠수록 점수 높음', () => {
  const rows = [row('A', { trade_amount: 9e10, change_pct: 20, is_new_high: true }), row('B', { trade_amount: 8e10 })];
  const w = LD.watchList(rows, { ldTopN: 5 }), a = w.find(x => x.code === 'A'), b = w.find(x => x.code === 'B'), m = { cttr: 120 };
  assert.ok(LD.score(m, a).total > LD.score(m, b).total);
});
const w = LD.watchList([row('A')], { ldTopN: 5 })[0];
t('장중: 시가 위 · 30분 전보다 상승 · 체결강도 110 · +15% 추격 금지', () => {
  const q = { price: 106, open: 104, changePct: 3 };
  assert.ok(LD.evaluate(w, q, {}, undefined, null).pass);
  assert.equal(LD.evaluate(w, q, {}, 100, null).pass, false); assert.ok(LD.evaluate(w, q, {}, 110, null).pass);
  assert.equal(LD.evaluate(w, { ...q, price: 103 }, {}, 120, null).pass, false);          // 시가 아래
  assert.equal(LD.evaluate(w, q, {}, 120, 107).pass, false);                                  // 30분 전보다 낮음
  assert.equal(LD.evaluate(w, { price: 116, open: 104, changePct: 16 }, {}, 120, null).pass, false);
});
if (fails) process.exit(1);
