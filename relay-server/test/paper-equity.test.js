'use strict';
/* 가상 계좌 1단계(2026-12-13): 자산 추이·최대 낙폭·코스피 비교 계산, 가상 상태의 예수금 */
const test = require('node:test');
const assert = require('node:assert/strict');
const { computeEquity } = require('../paper-equity');
const { fakeDb, boot } = require('./paper-harness');

const ts = (d, h = 10) => Date.parse(`${d}T${String(h).padStart(2, '0')}:00:00+09:00`);

test('자산 추이: 예수금·보유 평가·수수료·MDD·코스피', () => {
  const fills = [
    { ts: ts('2026-11-13'), code: 'AAA', side: 'buy', qty: 100, amount: 1000000, fee: 150 },
    { ts: ts('2026-11-16'), code: 'AAA', side: 'sell', qty: 100, amount: 900000, fee: 1935 },
  ];
  const closes = [{ code: 'AAA', trade_date: '2026-11-13', close: 11000 }, { code: 'AAA', trade_date: '2026-11-14', close: 9500 }];
  const kospi = [{ trade_date: '2026-11-12', index_close: 100 }, { trade_date: '2026-11-13', index_close: 101 }, { trade_date: '2026-11-14', index_close: 99 }, { trade_date: '2026-11-16', index_close: 98 }];
  const r = computeEquity({ capital: 10000000, fills, closes, kospi, today: '2026-11-20' });
  assert.equal(r.ok, true);
  assert.deepEqual(r.series.map(x => x.d), ['2026-11-13', '2026-11-14', '2026-11-16']);
  assert.equal(r.series[0].equity, 10000000 - 1000150 + 1100000);   // 종가 11,000 평가
  assert.equal(r.series[1].equity, 10000000 - 1000150 + 950000);
  assert.equal(r.series[2].equity, 10000000 - 1000150 + 900000 - 1935);   // 전량 매도 후 현금만
  assert.equal(r.series[2].hold, 0);
  assert.equal(r.fees, 2085);
  assert.equal(r.equity, 9897915);
  assert.equal(r.ret, -1.02);
  assert.equal(r.mdd, +((9897915 / 10099850 - 1) * 100).toFixed(2));
  assert.equal(r.mddDay, '2026-11-16');
  assert.equal(r.kospiBase, 100);
  assert.equal(r.kospiRet, -2);
});

test('자산 추이: 종가가 없으면 마지막 체결가로 평가하고 알림 · 장중 현재가 반영', () => {
  const fills = [{ ts: ts('2026-11-13'), code: 'BBB', side: 'buy', qty: 10, amount: 100000, fee: 0 }];
  const kospi = [{ trade_date: '2026-11-12', index_close: 100 }, { trade_date: '2026-11-13', index_close: 100 }];
  const r = computeEquity({ capital: 1000000, fills, closes: [], kospi, today: '2026-11-16', live: { BBB: 12000 } });
  assert.deepEqual(r.missing, ['BBB']);
  assert.equal(r.series.length, 2);
  assert.equal(r.series[1].d, '2026-11-16');
  assert.equal(r.series[1].equity, 900000 + 120000);
  assert.equal(r.series[1].kospi, null);
});

test('자산 추이: 원금이 없으면 계산하지 않음 · 체결이 없으면 원금 그대로', () => {
  assert.equal(computeEquity({ capital: 0, fills: [] }).ok, false);
  const r = computeEquity({ capital: 5000000, fills: [], closes: [], kospi: [] });
  assert.equal(r.equity, 5000000); assert.equal(r.series.length, 0);
});

test('가상 상태: 원금·예수금·주문가능금액(미체결 매수 차감), 수수료 반영', async () => {
  const db = fakeDb();
  const c = await boot(db, { envExtra: { PAPER_FEE_BUY_PCT: '0.015', PAPER_FEE_SELL_PCT: '0.215', PAPER_CAPITAL: '10000000' } });
  // 어제 체결 한 건(DB에만 있음): 매수 100만원 + 수수료 150원
  const y = new Date(c.st.clock - 86400e3).toISOString();
  db.t.paper_fills.set('fy1', { id: 'fy1', ts: y, order_id: 'oy', code: '005930', side: 'buy', price: 10000, qty: 100, amount: 1000000, fee: 150, realized: null, reason: 'manual' });
  let st = await c.t.paper.state();
  assert.equal(st.account.capital, 10000000);
  assert.equal(st.account.cash, 10000000 - 1000150);
  const r = await c.t.paper.place({ code: '005930', name: '삼성전자', side: 'buy', type: 'limit', price: 9000, qty: 10 });
  assert.equal(r.ok, true, JSON.stringify(r));
  st = await c.t.paper.state();
  assert.equal(st.account.cash, 10000000 - 1000150);
  assert.equal(st.account.orderable, Math.round(10000000 - 1000150 - 90000 * 1.00015));
  await c.close();
});

test('드라이런 상태에는 계좌가 없음(가상 원금은 가상 장부만)', async () => {
  const db = fakeDb();
  const c = await boot(db, {});
  const st = await c.t.dry.state();
  assert.equal(st.account, undefined);
  await c.close();
});
