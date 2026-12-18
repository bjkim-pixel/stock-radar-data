'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { loadScreenerWith } = require('../auto');

/* 가짜 v_screener: 날짜별 행. ma60 이 null 인 행은 'ma60=not.is.null' 조건에서 빠진다 */
function fakeDb(byDate) {
  const calls = [];
  const sbGet = async p => {
    calls.push(p);
    if (p.startsWith('v_screener?select=trade_date')) {
      const needMa = p.includes('ma60=not.is.null'), lt = (p.match(/trade_date=lt\.([\d-]+)/) || [])[1];
      const ds = Object.keys(byDate).filter(d => (!lt || d < lt) && (!needMa || byDate[d].some(r => r.ma60 != null))).sort().reverse();
      return ds.length ? [{ trade_date: ds[0] }] : [];
    }
    const d = (p.match(/trade_date=eq\.([\d-]+)/) || [])[1];
    return p.includes('offset=0') ? (byDate[d] || []) : [];
  };
  return { sbGet, calls };
}
const P = { capMinEok: 1000 };
const ok = code => ({ code, close: 110, ma60: 100, ma120: 90 });
const noMa = code => ({ code, close: 110, ma60: null, ma120: null });

test('오늘 행의 이평선이 비어 있으면 이평선이 있는 전날을 쓴다', async () => {
  const { sbGet } = fakeDb({ '2026-12-17': [ok('053800')], '2026-12-18': [noMa('053800')] });
  const r = await loadScreenerWith(sbGet, P);
  assert.equal(r.date, '2026-12-17');
  assert.equal(r.map['053800'].ma60, 100);
});
test('평소(가장 최근 날짜에 이평선 있음)에는 가장 최근 날짜', async () => {
  const { sbGet } = fakeDb({ '2026-12-16': [ok('A')], '2026-12-17': [ok('A')] });
  assert.equal((await loadScreenerWith(sbGet, P)).date, '2026-12-17');
});
test('이평선이 절반 넘게 빈 날(계산 도중)은 한 번 전 날짜로 물러난다', async () => {
  const codes = Array.from({ length: 30 }, (_, i) => String(i).padStart(6, '0'));
  const half = codes.map((c, i) => (i < 5 ? ok(c) : noMa(c)));
  const { sbGet } = fakeDb({ '2026-12-16': codes.map(ok), '2026-12-17': half });
  const r = await loadScreenerWith(sbGet, P);
  assert.equal(r.date, '2026-12-16');
  assert.equal(Object.keys(r.map).length, 30);
});
test('일부 종목만 이평선이 없는 것(상장 120일 미만 등)은 그대로 둔다', async () => {
  const codes = Array.from({ length: 30 }, (_, i) => String(i).padStart(6, '0'));
  const { sbGet } = fakeDb({ '2026-12-16': codes.map(ok), '2026-12-17': codes.map((c, i) => (i < 3 ? noMa(c) : ok(c))) });
  assert.equal((await loadScreenerWith(sbGet, P)).date, '2026-12-17');
});
test('이평선 있는 날짜가 하나도 없으면 예전처럼 가장 최근 날짜', async () => {
  const { sbGet } = fakeDb({ '2026-12-18': [noMa('A')] });
  assert.equal((await loadScreenerWith(sbGet, P)).date, '2026-12-18');
});
