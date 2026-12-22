'use strict';
/* 주도주 상황판 계산(web/index.html 의 LB-CALC 구간) — 규칙이 바뀌면 여기서 걸림 */
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('fs'), path = require('path');
const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web', 'index.html'), 'utf8');
const src = /\/\*LB-CALC:시작[\s\S]*?\/\*LB-CALC:끝\*\//.exec(html)[0];
const lbCalc = new Function(src + ';return lbCalc;')();
const days = Array.from({ length: 60 }, (_, i) => 'd' + String(i).padStart(3, '0'));
const path_ = (g, k = 60) => Array.from({ length: 60 }, (_, i) => (i < 60 - k ? null : 1000 * Math.pow(1 + g, i)));
/* 업종 5개 × 6종목. 업종 a 가 가장 강하고 e 가 가장 약함 */
function base(drift = 0) {
  const st = {}; 'abcde'.split('').forEach((s, i) => { for (let j = 0; j < 6; j++) st[s + j] = [s + j, s, path_(drift + 0.012 - i * 0.003 - j * 0.0005), 500, 1, 1, 1, 1, 1, 1000]; });
  return { d: days[59], days, st };
}
test('업종 1~3위 · 그 안에서 1~3위 · 묶음당 2 · 모두 5종목', () => {
  const r = lbCalc(base(), null, [], null);
  assert.deepEqual(r.groups.map(o => o.name), ['a', 'b', 'c', 'd', 'e']);
  assert.deepEqual(r.pick.map(x => x.c), ['a0', 'a1', 'b0', 'b1', 'c0']);
  assert.equal(r.by.get('a2').out.k, 'per'); assert.equal(r.by.get('a3').out.k, 'rank'); assert.equal(r.by.get('d0').out.k, 'group'); assert.equal(r.by.get('c1').out.k, 'full');
  assert.equal(r.mkt.on, true); assert.equal(r.groups[0].st, r.groups[0].stMax);
});
test('내 테마 우선: 5종목 이상이면 업종에서 빼서 따로 묶고, 모자라면 업종에 그대로 둔다', () => {
  const r = lbCalc(base(), null, [{ name: 'a', codes: ['e0', 'e1', 'd0', 'd1', 'd2', '없는종목'] }, { name: '작은', codes: ['a0', 'a1'] }], null);
  const th = r.groups.find(o => o.mine); assert.equal(th.m.length, 5); assert.equal(th.id, 'T:a'); assert.ok(r.groups.some(o => o.id === 'S:a'), '이름이 같아도 업종은 따로');
  assert.equal(r.by.get('a0').gid, 'S:a'); assert.deepEqual(r.small.map(o => o.name), ['작은']); assert.ok(!r.groups.some(o => o.id === 'S:d'), '테마로 빠져 5종목이 안 되는 업종은 순위에서 뺌');
});
test('시장 평균이 20일선 아래면 쉬는 장 · 거래대금 100억 미만과 신규 상장은 제외', () => {
  assert.equal(lbCalc(base(-0.03), null, [], null).mkt.on, false);
  const b = base(); b.st.a0[3] = 99; b.st.a1[3] = null; const r = lbCalc(b, null, [], null);
  assert.equal(r.by.get('a0').out.k, 'amt'); assert.equal(r.by.get('a1').out.k, 'amt'); assert.equal(r.pick[0].c, 'a2');
});
test('장중 시세를 붙이면 오늘 등락·쏠림이 들어가고, 바탕 날짜와 같은 날의 시세는 겹쳐 쓰지 않는다', () => {
  const b = base(), q = new Map(Object.keys(b.st).map(c => [c, { p: b.st[c][2][59] * (c[0] === 'd' ? 1.1 : 1), c: c[0] === 'd' ? 10 : 0, a: c[0] === 'd' ? 3e9 : 1e9 }]));
  const r = lbCalc(b, q, [], 'd060'), d = r.groups.find(o => o.name === 'd');
  assert.equal(r.live, true); assert.ok(Math.abs(d.d - 10) < 1e-9); assert.equal(d.up, 6); assert.equal(Math.round(r.mkt.up), 20); assert.ok(d.flow > 1);
  assert.equal(lbCalc(b, q, [], b.d).live, false);
});
test('팔 가격: 10일선이 −8% 보다 가까우면 10일선', () => {
  const x = lbCalc(base(), null, [], null).pick[0]; assert.equal(x.sellBy, 'ma'); assert.ok(x.sell < x.px && x.sell > x.px * 0.92);
});
test('서버(lead-board.js)와 화면(index.html)의 계산은 글자까지 같아야 함', () => {
  const srv = fs.readFileSync(path.join(__dirname, '..', 'lead-board.js'), 'utf8');
  assert.equal(/\/\*LB-CALC:시작[\s\S]*?\/\*LB-CALC:끝\*\//.exec(srv)[0], src, 'web/index.html 의 LB-CALC 구간을 고치면 relay-server/lead-board.js 에도 그대로 복사하세요');
});
test('서버의 살 종목 = 빈 계좌면 화면 후보와 같음 · 보유 종목까지 세어 묶음당 2 · 모두 5 · 건너뛰면 다음 순위', () => {
  const L = require('../lead-board'), R = L.lbCalc(base(), null, [], null), c = o => L.choose(R, o).pass.map(z => z.x.c);
  assert.deepEqual(c(), R.pick.map(x => x.c));
  assert.deepEqual(c({ held: ['a0', 'b0'] }), ['a1', 'b1', 'c0']);
  assert.deepEqual(c({ skip: k => (k === 'a0' ? '다른 전략' : null) }), ['a1', 'a2', 'b0', 'b1', 'c0']);
  assert.deepEqual(c({ held: ['a0', 'a1', 'b0', 'b1', 'z9'] }), [], '순위 밖으로 밀린 보유 종목도 자리를 차지함');
});
