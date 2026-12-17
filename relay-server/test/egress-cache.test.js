'use strict';
/* 2026-12-17 Supabase 전송량 절감 — 전략 목록·오늘 기록(auto_runs)을 "바뀐 표시"로 먼저 확인하고 바뀐 때만 전체를 받는지 */
const test = require('node:test');
const assert = require('node:assert/strict');
const S = require('../auto-strategy');
const A = require('../auto');

function storeDb() {
  const db = { rows: [] };
  let t = 1_800_000_000_000;
  const calls = { full: 0, check: 0 };
  let failCheck = false;
  const io = {
    sbGet: async p => {
      if (p.startsWith('auto_strategies?select=*')) { calls.full++; return JSON.parse(JSON.stringify(db.rows)); }
      if (p.startsWith('auto_strategies?select=id,version,updated_at,enabled,archived')) { calls.check++; if (failCheck) throw new Error('net'); return db.rows.map(r => ({ id: r.id, version: r.version, updated_at: r.updated_at, enabled: r.enabled, archived: r.archived })); }
      return [];
    },
    sbWrite: async () => {},
    now: () => t,
  };
  for (const b of S.BUILTIN.filter(x => !x.off)) db.rows.push({ ...b, enabled: true, archived: false, version: 1, params: S.defaults(b.kind), updated_at: '2026-12-01T00:00:00+00:00' });
  return { db, io, calls, adv: ms => { t += ms; }, setFail: v => { failCheck = v; } };
}

test('전략 목록: 30초 뒤엔 바뀜 표시만 확인하고, 같으면 전체를 다시 받지 않는다', async () => {
  const h = storeDb(), st = S.createStore(h.io);
  const L1 = await st.list();
  assert.equal(h.calls.full, 1); assert.equal(h.calls.check, 0);
  h.adv(10_000); await st.list();                      // 30초 안: 아무것도 안 받음
  assert.deepEqual(h.calls, { full: 1, check: 0 });
  h.adv(31_000); const L2 = await st.list();           // 30초 지남: 표시만
  assert.deepEqual(h.calls, { full: 1, check: 1 });
  assert.deepEqual(L2, L1);
  h.adv(31_000); await st.list();
  assert.deepEqual(h.calls, { full: 1, check: 2 });
});

test('전략 목록: 다른 곳(DB 직접 수정 등)에서 바뀌면 다음 확인 때 전체를 받아 새 값을 쓴다', async () => {
  const h = storeDb(), st = S.createStore(h.io);
  await st.list();
  const r = h.db.rows.find(x => x.id === 'intraday-default');
  r.params = { ...r.params, cttrMin: 137 }; r.version = 2; r.updated_at = '2026-12-17T01:00:00+00:00';
  h.adv(31_000);
  const L = await st.list();
  assert.equal(h.calls.full, 2);
  assert.equal(L.find(x => x.id === 'intraday-default').params.cttrMin, 137);
  // 켜기·끄기만 바뀌어도(버전 그대로) 전체를 받음
  r.enabled = false; h.adv(31_000);
  assert.equal((await st.list()).find(x => x.id === 'intraday-default').enabled, false);
  assert.equal(h.calls.full, 3);
});

test('전략 목록: 10분마다·list(true)·확인 실패 때는 전체를 받는다', async () => {
  const h = storeDb(), st = S.createStore(h.io);
  await st.list();
  await st.list(true); assert.equal(h.calls.full, 2);
  for (let i = 0; i < 19; i++) { h.adv(31_000); await st.list(); }   // 약 9분 50초: 표시만
  assert.equal(h.calls.full, 2);
  h.adv(31_000); await st.list();                                      // 10분 넘음: 전체
  assert.equal(h.calls.full, 3);
  h.setFail(true); h.adv(31_000); await st.list();                     // 표시 확인 실패 → 전체
  assert.equal(h.calls.full, 4);
  // 몰래 바뀐 params(수정 시각도 안 바뀜)도 10분 안에는 반영됨
  h.setFail(false);
  const r = h.db.rows.find(x => x.id === 'intraday-default'); r.params = { ...r.params, cttrMin: 141 };
  for (let i = 0; i < 20; i++) h.adv(31_000), await st.list();
  assert.equal((await st.list()).find(x => x.id === 'intraday-default').params.cttrMin, 141);
});

/* ── 1분 점검의 오늘 기록 읽기 ── */
function runsHarness() {
  const I = S.defaults('intraday'), C = S.defaults('closing');
  const Is = [{ id: 'intraday-default', name: '기본', version: 1, enabled: true, params: I, letter: 'A', T: S.timesOf(I, C) }];
  const strategies = { actives: async () => ({ Is, C: { id: 'closing-default', enabled: true, params: C } }), byId: async id => Is.find(i => i.id === id) || null, isMissing: () => false, list: async () => Is, pair: async () => ({ I: Is[0], C: { params: C }, T: Is[0].T }) };
  const runs = {}, calls = { full: 0, check: 0 };
  const clock = { date: '2026-11-16', min: 12 * 60 };
  const deps = {
    strategies,
    sbGet: async p => {
      if (p.startsWith('auto_config')) return [{ key: 'main', value: { on: true } }];
      if (p.startsWith('auto_runs?select=*&trade_date=eq.2026-11-16&order=')) calls.full++;
      if (p.startsWith('auto_runs?select=strategy_id,updated_at')) calls.check++;
      if (p.startsWith('auto_runs')) {
        const d = (p.match(/trade_date=eq\.([\d-]+)/) || [])[1], s = (p.match(/strategy_id=eq\.([\w-]+)/) || [])[1];
        return Object.values(runs).filter(r => (!d || r.trade_date === d) && (!s || r.strategy_id === s)).map(r => JSON.parse(JSON.stringify(r)));
      }
      return [];
    },
    sbWrite: async (p, m, b) => { if (p.startsWith('auto_runs')) b.forEach(x => { runs[x.strategy_id] = { ...JSON.parse(JSON.stringify(x)), updated_at: x.updated_at.replace('Z', '+00:00') }; }); },
    sendTelegram: async () => {}, kstNow: () => clock, isTradingDay: () => true, now: () => Date.now(),
    livePool: async () => [], fetchFlow: async () => null, fetchPower: async () => null, fetchCttr: async () => null, marketState: async () => null,
  };
  runs['intraday-default'] = { trade_date: '2026-11-16', strategy_id: 'intraday-default', status: 'selected', payload: { strategy: { id: 'intraday-default', version: 1 }, picks: [], orders: {} }, updated_at: '2026-11-16T01:00:00+00:00' };
  return { auto: A.createAuto(deps), runs, calls };
}

test('1분 점검: 오늘 기록이 그대로면 수정 시각만 보고, 바뀌면(다른 서버가 씀) 전체를 다시 받는다', async (t) => {
  const real = Date.now; let T = real();
  Date.now = () => T; t.after(() => { Date.now = real; });
  const h = runsHarness();
  await h.auto.tick();
  const f0 = h.calls.full; assert.ok(f0 >= 1);
  T += 61_000; await h.auto.tick();
  assert.equal(h.calls.full, f0, '바뀐 것 없으면 전체를 다시 받지 않음'); assert.ok(h.calls.check >= 1);
  // 다른 인스턴스가 기록을 고침(수정 시각 바뀜)
  h.runs['intraday-default'] = { ...h.runs['intraday-default'], status: 'other', updated_at: '2026-11-16T03:00:00.123+00:00' };
  T += 61_000; await h.auto.tick();
  assert.equal(h.calls.full, f0 + 1);
  T += 61_000; await h.auto.tick();
  assert.equal(h.calls.full, f0 + 1);
  // 새 전략 기록이 생김(줄 수 바뀜)
  h.runs['intraday-x'] = { trade_date: '2026-11-16', strategy_id: 'intraday-x', status: 'selected', payload: { picks: [], orders: {} }, updated_at: '2026-11-16T03:10:00+00:00' };
  T += 61_000; await h.auto.tick();
  assert.equal(h.calls.full, f0 + 2);
  // 10분 지나면 바뀐 게 없어도 전체
  for (let i = 0; i < 9; i++) { T += 61_000; await h.auto.tick(); }
  assert.equal(h.calls.full, f0 + 2);
  T += 61_000; await h.auto.tick(); T += 61_000; await h.auto.tick();
  assert.equal(h.calls.full, f0 + 3);
});

test('1분 점검: 이 서버가 기록을 쓴 뒤에는 전체를 다시 받지 않는다(쓴 내용이 곧 최신)', async (t) => {
  const real = Date.now; let T = real();
  Date.now = () => T; t.after(() => { Date.now = real; });
  const h = runsHarness();
  await h.auto.tick();
  const f0 = h.calls.full;
  await h.auto._mutateRun('2026-11-16', 'intraday-default', run => { run.payload.note = 'x'; });
  T += 61_000; await h.auto.tick();
  assert.equal(h.calls.full, f0);
  assert.equal(h.runs['intraday-default'].payload.note, 'x');
});
