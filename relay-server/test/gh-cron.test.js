'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { createGhCron } = require('../gh-cron');

const kstMs = (iso) => Date.parse(iso + '+09:00');
function rig({ at, runs = [], status = 204, token = 't' }) {
  const calls = []; let t = kstMs(at);
  const fetch = async (url, o = {}) => {
    calls.push({ url, method: o.method || 'GET' });
    if (o.method === 'POST') return { status };
    return { ok: true, json: async () => ({ workflow_runs: runs }) };
  };
  const g = createGhCron({ token, fetch, now: () => t, log: () => {} });
  return { g, calls, set: v => { t = kstMs(v); } };
}
const posts = c => c.filter(x => x.method === 'POST').map(x => x.url.match(/workflows\/([^/]+)\//)[1]);
const only = (c, wf) => posts(c).filter(x => x === wf);   // 시간봉·통합 슬롯이 같이 잡히므로 확인할 워크플로만 걸러 본다

test('예비: 16:05 의 10분 뒤에도 실행이 없으면 상시1 요청, 같은 슬롯 중복 없음', async () => {
  const r = rig({ at: '2026-11-16T16:15:10' });          // 월
  await r.g.tick(); await r.g.tick();
  assert.deepEqual(only(r.calls, 'daily_collect.yml'), ['daily_collect.yml']);
});
test('예비 대기 10분 전/주말에는 요청 없음', async () => {
  const r = rig({ at: '2026-11-16T16:14:00' }); await r.g.tick();
  const w = rig({ at: '2026-11-15T16:15:10' }); await w.g.tick();   // 일
  assert.equal(only(r.calls, 'daily_collect.yml').length + posts(w.calls).length, 0);
});
test('늦게 깨어나도 150분 안이면 실행, 넘으면 건너뜀', async () => {
  const a = rig({ at: '2026-11-16T17:30:00' }); await a.g.tick();
  const b = rig({ at: '2026-11-16T23:30:00' }); await b.g.tick();
  assert.deepEqual(only(a.calls, 'daily_collect.yml'), ['daily_collect.yml']);
  assert.deepEqual(only(b.calls, 'daily_collect.yml'), []);
});
test('이미 그 시각 이후 실행이 있으면 건너뜀(취소된 건 무시)', async () => {
  const a = rig({ at: '2026-11-16T16:16:00', runs: [{ conclusion: 'success' }] }); await a.g.tick();
  const b = rig({ at: '2026-11-16T16:16:00', runs: [{ conclusion: 'cancelled' }] }); await b.g.tick();
  assert.equal(only(a.calls, 'daily_collect.yml').length, 0); assert.equal(only(b.calls, 'daily_collect.yml').length, 1);
});
test('미국 마감 후 06:30은 화~토만, 18:05 두 번째 슬롯도 동작', async () => {
  const mon = rig({ at: '2026-11-16T06:51:00' }); await mon.g.tick();    // 월 → 없음(08:15 전)
  const tue = rig({ at: '2026-11-17T06:51:00' }); await tue.g.tick();
  const ev = rig({ at: '2026-11-16T18:16:00' }); await ev.g.tick();
  assert.deepEqual(only(mon.calls, 'run_pipeline.yml'), []); assert.deepEqual(only(tue.calls, 'run_pipeline.yml'), ['run_pipeline.yml']); assert.ok(posts(ev.calls).includes('daily_collect.yml'));
});
test('20:05 세 번째 슬롯도 예비 실행(18:05 를 이미 보낸 서버 기준, 20:14 엔 아직)', async () => {
  const r = rig({ at: '2026-11-16T18:16:00' }); await r.g.tick();          // 16:05 늦은 몫 + 18:05
  const before = only(r.calls, 'daily_collect.yml').length;
  r.set('2026-11-16T20:14:10'); await r.g.tick();                           // 20:05 슬롯 10분 전 — 새 요청 없음
  assert.equal(only(r.calls, 'daily_collect.yml').length, before);
  r.set('2026-11-16T20:15:10'); await r.g.tick();                           // 20:05 + 10분 — 한 번 요청
  assert.equal(only(r.calls, 'daily_collect.yml').length, before + 1);
});
test('요청 실패 시 다음 틱에 재시도, 토큰 없으면 아무것도 안 함', async () => {
  const r = rig({ at: '2026-11-16T16:15:10', status: 403 }); await r.g.tick(); await r.g.tick();
  assert.equal(only(r.calls, 'daily_collect.yml').length, 2);
  const n = rig({ at: '2026-11-16T16:15:10', token: '' }); await n.g.tick();
  assert.equal(n.calls.length, 0);
});

test('통합 실행기: 카테고리 입력을 실어 보내고, 같은 제목의 이전 실행이 있으면 건너뜀', async () => {
  const bodies = []; const fetch = async (u, o = {}) => { if (o.method === 'POST') { bodies.push(JSON.parse(o.body)); return { status: 204 }; } return { ok: true, json: async () => ({ workflow_runs: [{ conclusion: 'success', display_title: '통합 kr_pre' }] }) }; };
  const g = createGhCron({ token: 't', fetch, now: () => kstMs('2026-11-17T19:41:00'), log: () => {} }); await g.tick();   // 화 19:31 → kr_evening 슬롯(이전 실행은 kr_pre 제목이라 건너뛰지 않음)
  assert.deepEqual(bodies, [{ ref: 'main', inputs: { category: 'kr_evening' } }]);
  const g2 = createGhCron({ token: 't', fetch: async (u, o = {}) => o.method === 'POST' ? { status: 204 } : { ok: true, json: async () => ({ workflow_runs: [{ conclusion: 'success', display_title: '통합 kr_evening' }] }) }, now: () => kstMs('2026-11-17T19:41:00'), log: () => {} });
  const out = await g2.tick(); assert.deepEqual(out, []);
});
