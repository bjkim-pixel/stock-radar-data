'use strict';
/* 2026-12-25: 가상매매 감시 루프 하트비트 · 한 주기 시간 예산
   - 12-24 09:56 /health/engine 이 "가상매매 감시 루프가 98초째 멈춰 있습니다"(503) 를 냈다.
     hb.lastTick 이 한 주기의 시작에만 기록되고, 종목마다 시세 조회(최대 8초×2회)를 순서대로 기다리는
     한 바퀴가 60초를 넘으면 살아 있는 루프를 '멈춤'으로 보고한 것이다.
   - 이제 종목 하나를 마칠 때마다 lastTick 을 갱신하고(진행 하트비트), 한 주기의 시간 예산(tickBudgetMs)을
     넘기면 남은 종목은 다음 주기로 넘기되 시작 위치를 기억해 모든 종목을 차례로 점검한다. */
const test = require('node:test');
const assert = require('node:assert/strict');
const { createPaper } = require('../paper');
const { evalHealth } = require('../engine-guard');

const T0 = Date.parse('2027-01-13T10:00:00+09:00');   // 수요일 10:00 KST (정규장)
const kstMinOf = ms => { const d = new Date(ms + 9 * 3600e3); return d.getUTCHours() * 60 + d.getUTCMinutes(); };
const hhmmssOf = ms => { const d = new Date(ms + 9 * 3600e3); return [d.getUTCHours(), d.getUTCMinutes(), d.getUTCSeconds()].map(x => String(x).padStart(2, '0')).join(''); };

/* 종목마다 시세 조회에 quoteMs 가 걸리는 가상 엔진(가짜 시계 · 가짜 DB) */
function mk(codes, { quoteMs = 0, tickBudgetMs, afterSweepMs = 0, start = T0 } = {}) {
  const clk = { t: start }, calls = [];
  const rows = codes.map(c => ({ code: c, name: c, qty: 10, avg_price: 10000, opened_at: new Date(T0 - 86400e3).toISOString(), updated_at: new Date(T0 - 86400e3).toISOString(), plan: null }));
  const p = createPaper({
    now: () => clk.t, enabled: () => true, authority: () => true, alert: () => {}, isOpenDay: async () => true,
    sbGet: async path => path.startsWith('paper_positions') ? rows.map(r => ({ ...r })) : [],
    sbWrite: async () => {},
    getQuote: async code => {
      calls.push(code);
      clk.t += quoteMs;                                            // 시세 조회가 그만큼 걸렸다
      return { price: 10000, open: 10000, high: 10100, low: 9900, prevClose: 10000, upper: 13000, lower: 7000, vol: 100000, amt: 1e9, tick: 10,
        vi: false, warnings: [], hour: hhmmssOf(clk.t), mkt: 'J', asks: [{ p: 10010, q: 100 }], bids: [{ p: 9990, q: 100 }], totalAsk: 100, totalBid: 100,
        info: { nxt: false, etf: false, warnings: [] } };
    },
    ...(tickBudgetMs === undefined ? {} : { tickBudgetMs }),
    ...(afterSweepMs ? { afterSweepMs } : {}),
  });
  return { p, clk, calls };
}
/* server.js /health/engine 과 같은 입력으로 판정 */
function verdict(p, now) {
  return evalHealth({ now, bootAt: now - 3600e3, min: kstMinOf(now), tradingDay: true, held: 1, token: { ok: true }, authority: { mode: 'ok', held: true },
    engines: { paper: p.health() } });
}

test('진행 하트비트: 시세가 느려 한 바퀴(종목 3개 × 40초 = 120초)가 걸려도 마지막 종목을 마친 시각으로 갱신 → /health/engine 정상', async () => {
  const { p, clk, calls } = mk(['005930', '000660', '035420'], { quoteMs: 40000, tickBudgetMs: 0 });   // 예산 꺼서 한 주기에 한 바퀴
  await p.tick();
  assert.deepEqual(calls, ['005930', '000660', '035420']);
  assert.equal(p.health().lastTick, T0 + 120000, '한 주기 시작(10:00:00)이 아니라 마지막 종목을 마친 시각');
  const v = verdict(p, clk.t);
  assert.equal(v.ok, true); assert.equal(v.status, 'ok');
  assert.equal(v.engines.paper.lastTickAgeSec, 0);
});

test('한 주기 시간 예산: 한 종목이 예산을 넘기면 거기서 끊고, 다음 주기가 그다음 종목부터 차례로 돈다', async () => {
  const codes = ['005930', '000660', '035420'];
  const { p, clk, calls } = mk(codes, { quoteMs: 40000, tickBudgetMs: 30000 });
  assert.equal(p.health().swept, false);
  await p.tick();                                                       // 40초(예산 30초 초과) → 1종목에서 끊음
  assert.deepEqual(calls, ['005930']);
  assert.equal(p.health().lastTick, T0 + 40000);
  assert.equal(p.health().swept, false, '한 바퀴를 다 돌기 전에는 swept 아님(재시작 손절 점검 완료로 치지 않음)');
  await p.tick();
  assert.deepEqual(calls, ['005930', '000660']);
  await p.tick();                                                       // 세 번째에서 제자리로 돌아옴 = 한 바퀴 완료
  assert.deepEqual(calls, ['005930', '000660', '035420']);
  assert.equal(p.health().swept, true);
  await p.tick();                                                       // 다시 첫 종목부터(굶는 종목 없음)
  assert.deepEqual(calls, ['005930', '000660', '035420', '005930']);
  assert.equal(verdict(p, clk.t).ok, true);
});

test('예산 안에 도는 보통 한 바퀴는 한 주기에 모든 종목을 점검하고, lastTick 은 끝난 시각이다', async () => {
  const { p, calls } = mk(['005930', '000660'], { quoteMs: 5000, tickBudgetMs: 30000 });
  await p.tick();
  assert.deepEqual(calls, ['005930', '000660']);
  assert.equal(p.health().lastTick, T0 + 10000);
  assert.equal(p.health().swept, true);
});

test('15:40 이후 afterSweepMs 간격은 한 바퀴를 다 돈 뒤에만 쉰다(나눠 도는 중에는 이어서)', async () => {
  const start = Date.parse('2027-01-13T15:40:00+09:00');
  const { p, clk, calls } = mk(['005930', '000660'], { quoteMs: 40000, tickBudgetMs: 30000, afterSweepMs: 60000, start });
  await p.tick();                                                       // 첫 종목에서 끊음 — 아직 한 바퀴 아님 → lastSweep 안 찍음
  assert.deepEqual(calls, ['005930']);
  await p.tick();                                                       // 나머지 종목 → 한 바퀴 완료(lastSweep = 지금)
  assert.deepEqual(calls, ['005930', '000660']);
  await p.tick();                                                       // 한 바퀴 마친 직후 → afterSweepMs 동안 쉼
  assert.deepEqual(calls, ['005930', '000660']);
  assert.equal(p.health().lastTick, clk.t, '쉬는 동안에도 하트비트는 갱신(루프는 살아 있음)');
  clk.t += 60000;
  await p.tick();                                                       // 60초 지남 → 다시 첫 종목부터
  assert.deepEqual(calls, ['005930', '000660', '005930']);
});
