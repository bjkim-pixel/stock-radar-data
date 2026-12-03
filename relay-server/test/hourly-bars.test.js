'use strict';
const assert = require('assert');
const H = require('../hourly-bars');
let fail = 0; const t = (n, f) => { try { f(); console.log('PASS ' + n); } catch (e) { fail++; console.log('FAIL ' + n + ' ' + e.message); } };
const mr = (hhmm, o, h, l, c, v) => ({ t: H.toSec(hhmm + '00'), o, h, l, c, v });
t('시간봉: 10:00 라벨 분봉은 9시 봉, 9시 봉은 09:01~10:00', () => {
  const rows = [mr('0900', 99, 99, 99, 99, 5), mr('0901', 100, 102, 99, 101, 10), mr('0930', 101, 105, 100, 104, 20), mr('1000', 104, 104, 98, 103, 30), mr('1001', 103, 110, 103, 109, 40)];
  const b = H.buildBar(rows, 9);
  assert.deepStrictEqual([b.open, b.high, b.low, b.close, b.volume], [100, 105, 98, 103, 60]);
  assert.strictEqual(b.amount, 10 * 101 + 20 * 104 + 30 * 103);
  assert.strictEqual(H.buildBar(rows, 11), null);
});
t('분봉 파싱: 최신순 응답·0/결측 제외', () => {
  const r = H.parseMinuteRows({ output2: [{ stck_cntg_hour: '100000', stck_prpr: '103', stck_oprc: '104', stck_hgpr: '104', stck_lwpr: '98', cntg_vol: '30' }, { stck_cntg_hour: '095900', stck_prpr: '0' }, {}] });
  assert.strictEqual(r.length, 1); assert.strictEqual(r[0].t, 36000); assert.strictEqual(r[0].v, 30);
});
t('시장 합치기: 같은 분은 거래량 합·고저 확장', () => {
  const m = H.mergeMinutes([[mr('1000', 10, 12, 9, 11, 5)], [mr('1000', 10, 13, 8, 10, 7), mr('1001', 1, 1, 1, 1, 1)]]);
  assert.strictEqual(m.length, 2); assert.deepStrictEqual([m[0].v, m[0].h, m[0].l], [12, 13, 8]);
});
t('수집 차례: 정시+3분 이후, 완료한 시간 제외, 20시 이후 19시 봉까지', () => {
  assert.deepStrictEqual(H.dueHours(10 * 3600 + 179, new Set()), []);
  assert.deepStrictEqual(H.dueHours(10 * 3600 + 180, new Set()), [9]);
  assert.deepStrictEqual(H.dueHours(11 * 3600 + 200, new Set([9])), [10]);
  assert.strictEqual(H.dueHours(9 * 3600 + 3000, new Set()).length, 0);
  assert.strictEqual(H.dueHours(20 * 3600 + 200, new Set()).length, 11);
});
t('보관: 최근 5거래일 맨 앞 날짜, 5일 미만이면 삭제 없음', () => {
  assert.strictEqual(H.retentionCutoff(['2026-12-03', '2026-12-02', '2026-12-01', '2026-11-30', '2026-11-27', '2026-11-26']), '2026-11-27');
  assert.strictEqual(H.retentionCutoff(['2026-12-03', '2026-12-02']), null);
});
(async () => {
  const calls = []; const writes = []; let unRejected = true;
  const col = H.createCollector({
    log: () => {}, sleep: async () => {}, paceMs: 0,
    kisGet: async p => { calls.push(p.FID_COND_MRKT_DIV_CODE); if (p.FID_COND_MRKT_DIV_CODE === 'UN' && unRejected) return { ok: false, http: 200, body: { msg1: '시장구분 오류' } };
      const hh = p.FID_INPUT_HOUR_1 === '100000' ? '100000' : '093000'; return { ok: true, body: { output2: [{ stck_cntg_hour: hh, stck_prpr: '100', stck_oprc: '99', stck_hgpr: '101', stck_lwpr: '98', cntg_vol: '10' }] } }; },
    sbGet: async path => path.startsWith('stocks') ? [{ code: '005930' }, { code: '000660' }] : path.startsWith('intraday_hourly?select=code') ? [{ code: '000660' }] : [],
    sbWrite: async (path, m, body) => { writes.push([path, m, body]); },
  });
  await col.tick({ date: '2026-12-03', sec: 10 * 3600 + 300, tradingDay: true });
  const w = writes.find(x => x[1] === 'POST');
  assert.ok(w, '저장 호출 없음'); assert.strictEqual(w[2].length, 1); assert.strictEqual(w[2][0].code, '005930'); assert.strictEqual(w[2][0].hour, 9);
  assert.strictEqual(w[2][0].volume, 20); assert.strictEqual(col.state().mode, 'J');
  assert.ok(col.state().done.includes(9));
  console.log('PASS 수집기 통합: UN 거절→J 전환·기존 종목 건너뜀'); if (fail) process.exit(1);
})().catch(e => { console.log('FAIL 수집기 통합 ' + e.message); process.exit(1); });
