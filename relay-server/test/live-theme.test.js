'use strict';
const test = require('node:test'), assert = require('node:assert/strict');
const LT = require('../live-theme');
test('테마·업종 동반 상승 수 세기', () => {
  const themes = [{ name: '로봇', codes: ['A', 'B', 'C', 'D'] }, { name: '기타', codes: ['X', 'Y'] }];
  const rows = [{ code: 'A', sector: '기계', market_cap: 5 }, { code: 'B', sector: '기계', market_cap: 4 }, { code: 'C', sector: '기계', market_cap: 3 }, { code: 'E', sector: '기계', market_cap: 2 }];
  const cands = [{ code: 'A', sector: '기계' }, { code: 'Z', sector: '없는업종' }];
  const w = LT.wanted(cands, themes, rows);
  assert.deepEqual(w.codes.sort(), ['A', 'B', 'C', 'D', 'E']); assert.deepEqual(w.secs, ['기계']);
  const pct = new Map([['B', 4.2], ['C', 3], ['D', 1], ['E', -2], ['A', 5]]);
  const m = LT.calc(cands, themes, rows, pct, w.secs);
  assert.deepEqual(m.get('A').th, [{ n: '로봇', up: 2, tot: 3 }]);
  assert.deepEqual(m.get('A').sec, { n: '기계', up: 2, tot: 3, avg: 1.73 });
  assert.equal(m.has('Z'), false);
});
