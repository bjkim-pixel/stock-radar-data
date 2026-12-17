'use strict';
/* 2026-12-17 전송량 절감 — 안전 스위치 3개(긴급정지·실전주문·실전잠금)를 15초마다 함수 하나로 한 번에 읽는지,
   함수가 실패하면 예전 3개 조회로 돌아가 예전과 똑같이 반영하는지 */
const test = require('node:test');
const assert = require('node:assert/strict');
const { createTrade } = require('../trade');

const ev = (event, ts) => ({ event, ts });
function rig({ rpc = 'ok', env = {} } = {}) {
  let clock = Date.parse('2026-12-18T07:00:00Z');
  const rec = { kill: null, real: null, lock: null };   // 각 스위치의 최근 기록
  const calls = { rpc: 0, k: 0, rk: 0, lk: 0 };
  const fail = { rpc: rpc === 'fail', k: false, rk: false, lk: false, shape: rpc === 'shape' };
  const sbGet = async p => {
    if (p === 'rpc/trade_switches') { calls.rpc++; if (fail.rpc) throw new Error('PGRST202 function not found'); if (fail.shape) return { foo: 1 }; return JSON.parse(JSON.stringify(rec)); }
    if (p.includes('event=in.(kill,resume)')) { calls.k++; if (fail.k) throw new Error('net'); return rec.kill ? [rec.kill] : []; }
    if (p.includes('event=in.(real_on,real_off)')) { calls.rk++; if (fail.rk) throw new Error('net'); return rec.real ? [rec.real] : []; }
    if (p.includes('event=in.(real_lock,real_unlock)')) { calls.lk++; if (fail.lk) throw new Error('net'); return rec.lock ? [rec.lock] : []; }
    return [];
  };
  const t = createTrade({ env: { REAL_TRADING_ENABLED: '1', ...env }, now: () => clock, sbGet, sbWrite: async () => {}, skipLoop: true, skipRestore: true, notify: async () => {} });
  const st = () => { const s = t.adminStatus(); return { halted: /긴급정지 ON/.test(s), real: /사이트 실전 주문 🚨 ON/.test(s), lock: /실전잠금 🔒 ON/.test(s) }; };
  return { t, rec, calls, fail, st, adv: ms => { clock += ms; }, iso: (d = 0) => new Date(clock + d).toISOString() };
}

test('묶음 조회 성공: 한 번만 읽고 세 스위치를 모두 반영한다', async () => {
  const h = rig();
  h.rec.kill = ev('kill', h.iso(-5000)); h.rec.real = ev('real_on', h.iso(-5000)); h.rec.lock = ev('real_lock', h.iso(-5000));
  await h.t._syncSwitches();
  assert.deepEqual(h.calls, { rpc: 1, k: 0, rk: 0, lk: 0 });
  assert.deepEqual(h.st(), { halted: true, real: true, lock: true });
  h.rec.kill = ev('resume', h.iso()); h.rec.real = ev('real_off', h.iso()); h.rec.lock = ev('real_unlock', h.iso());
  h.adv(15000); await h.t._syncSwitches();
  assert.deepEqual(h.calls, { rpc: 2, k: 0, rk: 0, lk: 0 });
  assert.deepEqual(h.st(), { halted: false, real: false, lock: false });
});

test('기록이 하나도 없으면(빈 값) 모두 꺼진 상태', async () => {
  const h = rig();
  await h.t._syncSwitches();
  assert.deepEqual(h.st(), { halted: false, real: false, lock: false });
});

test('함수가 없거나 실패하면 예전 3개 조회로 같은 결과, 1시간 동안은 함수를 다시 부르지 않는다', async () => {
  const h = rig({ rpc: 'fail' });
  h.rec.kill = ev('kill', h.iso(-5000)); h.rec.lock = ev('real_lock', h.iso(-5000));
  const warn = console.warn; console.warn = () => {};
  try {
    await h.t._syncSwitches();
    assert.deepEqual(h.calls, { rpc: 1, k: 1, rk: 1, lk: 1 });
    assert.deepEqual(h.st(), { halted: true, real: false, lock: true });
    h.adv(15000); await h.t._syncSwitches();
    assert.deepEqual(h.calls, { rpc: 1, k: 2, rk: 2, lk: 2 });   // 함수는 다시 안 부름
    h.fail.rpc = false; h.adv(3600e3); await h.t._syncSwitches();
    assert.deepEqual(h.calls, { rpc: 2, k: 2, rk: 2, lk: 2 });   // 1시간 뒤 다시 함수로
  } finally { console.warn = warn; }
});

test('함수 응답 모양이 이상하면 예전 방식으로', async () => {
  const h = rig({ rpc: 'shape' });
  h.rec.real = ev('real_on', h.iso(-5000));
  const warn = console.warn; console.warn = () => {};
  try { await h.t._syncSwitches(); } finally { console.warn = warn; }
  assert.deepEqual(h.calls, { rpc: 1, k: 1, rk: 1, lk: 1 });
  assert.deepEqual(h.st(), { halted: false, real: true, lock: false });
});

test('예전 방식에서 한 조회만 실패하면 그 스위치만 그대로 두고 나머지는 반영(정지는 풀지 않음)', async () => {
  const h = rig({ rpc: 'fail' });
  h.rec.kill = ev('kill', h.iso(-5000));
  const warn = console.warn; console.warn = () => {};
  try {
    await h.t._syncSwitches();
    assert.equal(h.st().halted, true);
    h.rec.kill = ev('resume', h.iso()); h.rec.real = ev('real_on', h.iso());
    h.fail.k = true; h.adv(15000); await h.t._syncSwitches();
    assert.deepEqual(h.st(), { halted: true, real: true, lock: false });   // 긴급정지 조회 실패 → 정지 유지, 실전주문은 반영
  } finally { console.warn = warn; }
});

test('이 서버에서 방금 켠 긴급정지를 옛 기록으로 되돌리지 않는다(묶음 조회에서도)', async () => {
  const h = rig();
  h.rec.kill = ev('resume', h.iso(-60000));
  await h.t.adminKill('test');                     // 방금 정지(기록 저장은 가짜라 DB엔 안 남음)
  h.adv(15000); await h.t._syncSwitches();
  assert.equal(h.st().halted, true);
});

test('실전잠금 무시 설정이면 잠금 기록을 반영하지 않는다', async () => {
  const h = rig({ env: { REAL_LOCK_IGNORE: '1' } });
  h.rec.lock = ev('real_lock', h.iso(-5000));
  await h.t._syncSwitches();
  assert.equal(h.st().lock, false);
});

test('권한을 새로 얻을 때 쓰는 reloadKill() 은 예전처럼 따로 읽는다', async () => {
  const h = rig();
  h.rec.kill = ev('kill', h.iso(-5000));
  await h.t.reloadKill();
  assert.deepEqual(h.calls, { rpc: 0, k: 1, rk: 0, lk: 0 });
  assert.equal(h.st().halted, true);
});
