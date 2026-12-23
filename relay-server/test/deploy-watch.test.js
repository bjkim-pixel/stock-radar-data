'use strict';
const test = require('node:test'), assert = require('node:assert/strict');
const { createDeployWatch, dueAt } = require('../deploy-watch');
const k = s => Date.parse(s + '+09:00');
function rig({ last = 'bbbbbbbbb', at = '2026-12-23T23:28:00', msg = '고침\n본문', status = 'behind', fail = false } = {}) {
  const s = { t: k(at), sent: [], calls: [], status, last, fail };
  const w = createDeployWatch({ commit: 'aaaaaaaaa', now: () => s.t, log: () => {}, notify: async m => s.sent.push(m), fetch: async u => { s.calls.push(u); if (s.fail) return { ok: false, status: 403 };
    return { ok: true, json: async () => (u.includes('/compare/') ? { status: s.status } : [{ sha: s.last, commit: { message: msg, committer: { date: new Date(k(at)).toISOString() } } }]) }; } });
  return { s, w };
}
test('배포가 빠지면 20분 뒤 한 번만 알림', async () => {
  const { s, w } = rig(); assert.equal(await w.tick(), 'wait'); s.t += 19 * 60e3; assert.equal(await w.tick(), 'wait'); assert.equal(s.sent.length, 0);
  s.t += 2 * 60e3; assert.equal(await w.tick(), 'missed'); await w.tick(); assert.equal(s.sent.length, 1); assert.match(s.sent[0], /고침 \(bbbbbbb\)/);
});
test('지금 서버가 그 커밋이거나 더 뒤 커밋이면 조용함(확인한 커밋은 다시 묻지 않음)', async () => {
  const a = rig({ last: 'aaaaaaaaa' }); a.s.t += 3600e3; assert.equal(await a.w.tick(), 'ok'); assert.equal(a.s.calls.length, 1);
  const b = rig({ status: 'ahead' }); b.s.t += 3600e3; assert.equal(await b.w.tick(), 'ok'); await b.w.tick(); assert.equal(b.s.calls.filter(u => u.includes('compare')).length, 1); assert.equal(b.s.sent.length, 0);
});
test('장중 커밋은 15:30 부터, 장전·주말·긴급배포는 바로 20분을 셈', () => {
  assert.equal(dueAt(k('2026-12-23T10:00:00')), k('2026-12-23T15:50:00')); assert.equal(dueAt(k('2026-12-23T08:55:00')), k('2026-12-23T09:15:00'));
  assert.equal(dueAt(k('2026-12-26T10:00:00')), k('2026-12-26T10:20:00')); assert.equal(dueAt(k('2026-12-23T10:00:00'), 'x [긴급배포]'), k('2026-12-23T10:20:00'));
});
test('GitHub 확인 실패는 누락으로 알리지 않고, 2시간 이어지면 한 번 알림', async () => {
  const { s, w } = rig({ fail: true }); s.t += 3600e3; for (let i = 0; i < 30; i++) assert.equal(await w.tick(), 'error'); assert.equal(s.sent.length, 1); assert.match(s.sent[0], /확인하지 못하고/);
  assert.equal(await createDeployWatch({ log: () => {} }).tick(), 'off');
});
