'use strict';
const assert = require('assert'), LD = require('../leader');
let fails = 0; const t = (n, f) => { try { f(); console.log('PASS', n); } catch (e) { fails++; console.log('FAIL', n, e.message); } };
const row = (code, o = {}) => ({ code, name: '종목' + code, sector: 'IT', close: 105, ma20: 100, ma60: 90, pct_from_high: -3, trade_amount: 1e10, change_pct: 1, weight_per_share: 1, is_new_high: false, ...o });
t('세 목록 합집합 · 우선주·52주 신고가 종목 제외', () => {
  const rows = [row('A', { trade_amount: 9e10 }), row('B', { change_pct: 20 }), row('C', { weight_per_share: 9 }), row('D', { trade_amount: 5e10, is_new_high: true, pct_from_high: 0 }),   // 신고가 → 전략 F 몫, 제외
    row('E', { trade_amount: 8e10, close: 95 }),                 // 이평선·고점 거리 조건 없음 → 포함
    row('G', { trade_amount: 6e10, name: '삼성전자우' }),          // 우선주
    row('H', { trade_amount: 1, change_pct: -1, weight_per_share: 0 })];
  const w = LD.watchList(rows, { ldTopN: 4 });
  assert.deepEqual(w.map(x => x.code).sort(), ['A', 'B', 'C', 'E']);
  assert.ok(w.find(x => x.code === 'A').tags[0].startsWith('거래대금 1위'));
});
t('여러 목록에 겹칠수록 점수 높음', () => {
  const rows = [row('A', { trade_amount: 9e10, change_pct: 20 }), row('B', { trade_amount: 8e10 })];
  const w = LD.watchList(rows, { ldTopN: 5 }), a = w.find(x => x.code === 'A'), b = w.find(x => x.code === 'B'), m = { cttr: 120 };
  assert.ok(LD.score(m, a).total > LD.score(m, b).total);
});
t('자료가 비어 값이 거의 다 0인 목록은 건너뜀 (12/08·12/10 코드 순서 오선정 재현)', () => {
  // 전일 스크리너 값이 0으로 비어 있으면 세 목록 순위가 코드 순서와 같아져 코드가 앞선 종목이 주도주로 들어갔다
  const blank = Array.from({ length: 30 }, (_, i) => row(String(i).padStart(6, '0'), { trade_amount: 0, change_pct: 0, weight_per_share: 0 }));
  const w0 = LD.watchList(blank, { ldTopN: 20 });
  assert.equal(w0.length, 0);
  assert.deepEqual(w0.skipped, ['거래대금', '상승률', '무게/주식수']);
  // 거래대금만 채워지고 상승률·무게가 빈 날: 거래대금 목록만 쓴다
  const half = blank.map((r, i) => ({ ...r, trade_amount: (i + 1) * 1e9 }));
  const w1 = LD.watchList(half, { ldTopN: 3 });
  assert.deepEqual(w1.skipped, ['상승률', '무게/주식수']);
  assert.deepEqual(w1.map(x => x.code).sort(), ['000027', '000028', '000029']);
  assert.ok(w1.every(x => x.tags.length === 1 && x.tags[0].startsWith('거래대금')));
});
t('정상 자료(일부 0)는 그대로 씀', () => {
  const rows = Array.from({ length: 10 }, (_, i) => row('C' + i, { change_pct: i < 3 ? 0 : i }));
  const w2 = LD.watchList(rows, { ldTopN: 2 });
  assert.deepEqual(w2.skipped, []);
  assert.ok(w2.some(x => x.tags.some(t2 => t2.startsWith('상승률 1위'))));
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
