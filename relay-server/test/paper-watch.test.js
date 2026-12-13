'use strict';
/* 가상 관심종목(2026-12-13 고도화 2단계): auto_config 'paper_watch' 한 줄 저장·읽기, 20종목 한도, 가상 쪽에서만 */
const test = require('node:test');
const assert = require('node:assert/strict');
const { createWatch, clean } = require('../paper-watch');
const { fakeDb, boot } = require('./paper-harness');

function withConfig(db) {   // 시험용 DB 에 auto_config 한 표를 얹음(key 기준 upsert)
  const cfg = new Map(), g = db.sbGet, w = db.sbWrite;
  db.cfg = cfg;
  db.sbGet = async path => {
    if (path.startsWith('auto_config')) { const m = /key=eq\.([a-z_]+)/.exec(path); const r = m && cfg.get(m[1]); return r ? [JSON.parse(JSON.stringify(r))] : []; }
    return g(path);
  };
  db.sbWrite = async (path, method, rows) => {
    if (path.startsWith('auto_config')) { for (const r of rows) cfg.set(r.key, JSON.parse(JSON.stringify(r))); return; }
    return w(path, method, rows);
  };
  return db;
}

test('목록 정리: 6자리 코드만, 중복 빼고, 20개까지', () => {
  const many = Array.from({ length: 25 }, (_, i) => String(100000 + i));
  assert.deepEqual(clean(['005930', '005930', 'abc', '000660', null, ' 0001a0 ']), ['005930', '000660', '0001A0']);
  assert.equal(clean(many).length, 20);
  assert.deepEqual(clean('005930'), []);
});

test('저장·읽기: 처음엔 saved=false, 저장하면 auto_config 한 줄', async () => {
  const db = withConfig({ sbGet: async () => [], sbWrite: async () => {} });
  let t = 1000;
  const w = createWatch({ sbGet: db.sbGet, sbWrite: db.sbWrite, now: () => t });
  const a = await w.get();
  assert.equal(a.ok, true); assert.equal(a.saved, false); assert.deepEqual(a.codes, []); assert.equal(a.max, 20);
  const many = Array.from({ length: 22 }, (_, i) => String(200000 + i));
  const s = await w.set(['005930', ...many]);
  assert.equal(s.ok, true); assert.equal(s.codes.length, 20); assert.equal(s.cut, 3); assert.equal(s.codes[0], '005930');
  assert.equal(db.cfg.get('paper_watch').value.codes.length, 20);
  t += 60000;
  const b = await w.get();
  assert.equal(b.saved, true); assert.equal(b.codes[0], '005930');
  assert.equal((await w.set('x')).status, 400);
});

test('저장 실패는 502로 알리고 다음 읽기는 DB에서 다시', async () => {
  const w = createWatch({ sbGet: async () => { throw new Error('down'); }, sbWrite: async () => { throw new Error('down'); } });
  assert.equal((await w.get()).status, 502);
  assert.equal((await w.set(['005930'])).status, 502);
});

test('주소: 로그인만으로 가상 관심종목을 읽고 저장 · 실전 화면에서 보내면 거부', async () => {
  const db = withConfig(fakeDb()), c = await boot(db);
  const r0 = await c.call('GET', '/trade/paper/watch');
  assert.equal(r0.status, 200); assert.equal(r0.body.saved, false);
  const r1 = await c.call('POST', '/trade/paper/watch', { body: { desk: 'paper', codes: ['005930', '000660'] } });
  assert.equal(r1.status, 200); assert.deepEqual(r1.body.codes, ['005930', '000660']);
  assert.deepEqual(db.cfg.get('paper_watch').value.codes, ['005930', '000660']);
  const r2 = await c.call('POST', '/trade/paper/watch', { body: { desk: 'real', codes: ['005930'] } });
  assert.notEqual(r2.status, 200);
  assert.deepEqual(db.cfg.get('paper_watch').value.codes, ['005930', '000660']);
  assert.equal((await c.call('GET', '/trade/paper/watch', { token: null })).status, 401);
  await c.close();
});
