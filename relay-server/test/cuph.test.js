'use strict';
/* 주도주 컵앤핸들(전략 H) 순수 계산 — 기준봉 판정 · 가짜하락 무장 · 오늘 회복+무게 돌파 · 손절가 */
const test = require('node:test');
const assert = require('node:assert/strict');
const CH = require('../cuph');

// 20일 평범한 날(거래대금 200억) → 기준봉(종가 10,000 · 무게 5 · 3,000억) → 가짜하락(−12%) → 회복 근처
function hist({ dip = 8800, after = [9000, 9300, 9600] } = {}) {
  const h = [];
  for (let i = 0; i < 22; i++) h.push({ d: `2026-10-${String(i + 1).padStart(2, '0')}`, o: 8000, h: 8100, l: 7900, c: 8000, a: 2e10, w: 0.05 });
  h.push({ d: '2026-11-02', o: 8800, h: 10100, l: 8700, c: 10000, a: 3e11, w: 5 });   // 기준봉
  h.push({ d: '2026-11-03', o: 9900, h: 9950, l: 9400, c: 9500, a: 1e11, w: -1 });
  h.push({ d: '2026-11-04', o: 9400, h: 9450, l: dip, c: dip + 100, a: 6e10, w: -0.8 });   // 가짜하락
  after.forEach((c, k) => h.push({ d: `2026-11-0${5 + k}`, o: c - 100, h: c + 50, l: c - 150, c, a: 4e10, w: 0.1 }));
  return h;
}

test('기준봉: 무게·거래대금·몸통·20일 평균 배수 모두 채워야', () => {
  const h = hist();
  assert.equal(CH.isBar(h, 22), true);
  assert.equal(CH.isBar(h, 22, { chWMin: 6 }), false, '무게 부족');
  assert.equal(CH.isBar(h, 22, { chAmtEok: 5000 }), false, '거래대금 부족');
  assert.equal(CH.isBar(h, 23), false, '음봉');
});

test('관찰 상태: 가짜하락 뒤 무장 · 회복 근접 단계 · 너무 깊으면 제외', () => {
  const s = CH.setups(hist());
  assert.equal(s.length, 1); assert.equal(s[0].dipped, true); assert.equal(s[0].R, 10000);
  assert.equal(s[0].stage, 'near', '마지막 종가 9,600 = 기준가 −4%');
  assert.equal(s[0].dipLow, 8800);
  assert.equal(CH.setups(hist({ dip: 5800 })).length, 0, '저가 −42% → 관찰 끝');
  assert.equal(CH.setups(hist({ dip: 9500, after: [9600, 9700, 9750] }))[0].dipped, false, '−8% 아래로 간 적 없음 = 아직 가짜하락 전');
});

test('이미 회복+무게 돌파가 난 기준봉은 다시 신호를 내지 않음', () => {
  const h = hist({ after: [9300, 10300] }); h[h.length - 1].w = 0.5; h[h.length - 1].a = 5e10;
  assert.equal(CH.setups(h).length, 0);
});

test('오늘 매수: 기준봉 종가 위 · 무게 0.3↑ · 거래대금 300억↑ · 추격 15% 이내', () => {
  const s = CH.bestSetup(CH.setups(hist())), shares = 1e7;
  const q = { price: 10200, open: 9700, low: 9650, changePct: 6, vol: 6e5, amt: 6e10 };   // 무게 = 6 × 6e5 / 1e7 = 0.36
  const ok = CH.evaluate(s, q, shares);
  assert.equal(ok.pass, true, ok.fails.join('|'));
  assert.ok(Math.abs(ok.m.wNow - 0.36) < 1e-9);
  assert.equal(CH.evaluate(s, { ...q, price: 9900 }, shares).pass, false, '기준가 아래');
  assert.match(CH.evaluate(s, { ...q, vol: 3e5 }, shares).fails.join('|'), /무게\/주식수 18%/);
  assert.match(CH.evaluate(s, { ...q, amt: 2e10 }, shares).fails.join('|'), /거래대금 200억/);
  assert.match(CH.evaluate(s, { ...q, price: 11600 }, shares).fails.join('|'), /추격 한도/);
});

test('손절가: 가짜하락 저점 −2%, 단 매수가 −15% 보다 깊으면 −15%', () => {
  assert.equal(CH.stopOf({ dipLow: 9000 }, 10200), 9000 * 0.98);
  assert.equal(CH.stopOf({ dipLow: 7000 }, 10200), 10200 * 0.85);
});
