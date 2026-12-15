'use strict';
/* 가상 감시 매수(4-4, 2026-12-15): 조건 전엔 주문 없음 · 한 번만 발동 · 급등 보호 · 보류 · 재시작 때 두 번 사지 않음 · 만료 · 휴장 연장 · 계획 연결 · 실전·드라이런 장부 영향 없음 */
const test = require('node:test');
const assert = require('node:assert/strict');
const { createCond } = require('../paper-cond');
const { fakeDb, boot } = require('./paper-harness');

function withConfig(db) {   // 시험용 DB 에 auto_config 한 표(key 기준 upsert)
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
const book = (st, px) => {   // 현재가 px, 매도 호가 px+10 부터
  st.price = px;
  st.asks = Array.from({ length: 10 }, (_, i) => [px + 10 * (i + 1), 1000]);
  st.bids = Array.from({ length: 10 }, (_, i) => [px - 10 * i, 1000]);
};
const step = (c, s = 2) => { c.st.clock += s * 1000; };   // 시세 1.5초 캐시를 넘기려고 시계를 조금씩
const items = db => ((db.cfg.get('paper_cond') || {}).value || {}).items || [];
const watchOrders = db => [...db.t.paper_orders.values()].filter(o => /^watch:/.test(o.origin || ''));

test('주소로 걸기: 조건 전엔 주문 없음 → 돌파하면 지정가(조건가+1%) 한 번만, 체결 알림·계획 연결 · 실전·드라이런 장부는 그대로', async () => {
  const db = withConfig(fakeDb()), c = await boot(db);
  await c.login();
  const r = await c.call('POST', '/trade/paper/cond', { body: { desk: 'paper', action: 'add', code: '005930', name: '삼성전자', dir: 'up', trig: 10100, qty: 10, plan: { stopPct: 3 } } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(r.body.item.status, 'watching'); assert.equal(r.body.item.limitPrice, 10200);
  assert.equal(r.body.item.startDay, '2027-01-13'); assert.equal(r.body.item.expiresDay, '2027-01-19');   // 수·목·금·월·화
  assert.ok(c.st.alerts.some(a => /감시 매수\] 등록/.test(a)));
  const cond = c.t.paperCond;
  book(c.st, 10000); await cond.tick();
  assert.equal(watchOrders(db).length, 0, '조건 전에는 주문하지 않음');
  step(c); book(c.st, 10100); await cond.tick();
  const os = watchOrders(db);
  assert.equal(os.length, 1); assert.equal(os[0].price, 10200); assert.equal(os[0].side, 'buy'); assert.equal(os[0].qty, 10);
  const it = items(db)[0];
  assert.equal(it.status, 'filled'); assert.equal(it.orderId, os[0].id);
  assert.ok(c.st.alerts.some(a => /발동: 삼성전자/.test(a)));
  const pos = db.t.paper_positions.get('005930');
  assert.ok(pos && pos.qty === 10); assert.ok(pos.plan && pos.plan.stopPct === 3, '걸 때 넣은 손절 계획이 보유 종목에 붙음');
  step(c); await cond.tick(); step(c); book(c.st, 10120); await cond.tick();
  assert.equal(watchOrders(db).length, 1, '한 번만 발동');
  assert.equal(db.t.live_orders.size, 0); assert.equal(db.t.dry_orders.size, 0);
  const g = await c.call('GET', '/trade/paper/cond');
  assert.equal(g.status, 200); assert.equal(g.body.items[0].statusText, '체결'); assert.deepEqual(g.body.rule.window, ['09:05', '15:20']);
  await c.close();
});

test('지정가 미체결 뒤 체결: 체결 알림은 직접 주문과 같은 알림으로', async () => {
  const db = withConfig(fakeDb()), c = await boot(db);
  await c.login();
  await c.call('POST', '/trade/paper/cond', { body: { desk: 'paper', action: 'add', code: '005930', dir: 'up', trig: 10100, qty: 5 } });
  step(c); c.st.price = 10100; c.st.asks = Array.from({ length: 10 }, (_, i) => [10300 + 10 * i, 1000]); c.st.bids = Array.from({ length: 10 }, (_, i) => [10100 - 10 * i, 1000]);
  await c.t.paperCond.tick();
  assert.equal(items(db)[0].status, 'ordered');
  const n0 = c.st.alerts.length;
  step(c, 6); book(c.st, 10150); await c.t.paper.tick();
  step(c); await c.t.paperCond.tick();
  assert.equal(items(db)[0].status, 'filled');
  assert.ok(c.st.alerts.slice(n0).some(a => /가상매매 매수 체결/.test(a)), '체결 알림');
  await c.close();
});

test('급등 보호: 조건가보다 1% 넘게 높으면 사지 않고 끝냄', async () => {
  const db = withConfig(fakeDb()), c = await boot(db);
  await c.login();
  await c.call('POST', '/trade/paper/cond', { body: { desk: 'paper', action: 'add', code: '005930', dir: 'up', trig: 10100, qty: 10 } });
  book(c.st, 10300); await c.t.paperCond.tick();
  assert.equal(watchOrders(db).length, 0);
  assert.equal(items(db)[0].status, 'skipped');
  assert.ok(c.st.alerts.some(a => /보호로 건너뜀/.test(a)));
  await c.close();
});

test('눌림(이하): 내려오면 사고, 걸 때 한도·중복·개수 점검, 취소, 실전 화면에서 보내면 거부', async () => {
  const db = withConfig(fakeDb()), c = await boot(db);
  await c.login();
  const big = await c.call('POST', '/trade/paper/cond', { body: { desk: 'paper', action: 'add', code: '005930', dir: 'down', trig: 9900, qty: 1e6 } });
  assert.equal(big.status, 400); assert.match(big.body.error, /한도/);
  const rr = await c.call('POST', '/trade/paper/cond', { body: { desk: 'real', action: 'add', code: '005930', dir: 'down', trig: 9900, qty: 1 } });
  assert.notEqual(rr.status, 200);
  assert.equal((await c.call('POST', '/trade/paper/cond', { body: { desk: 'paper', action: 'add', code: '005930', dir: 'down', trig: 9900, qty: 3 } })).status, 200);
  assert.equal((await c.call('POST', '/trade/paper/cond', { body: { desk: 'paper', action: 'add', code: '005930', dir: 'up', trig: 11000, qty: 3 } })).status, 409, '한 종목 하나');
  const x = await c.call('POST', '/trade/paper/cond', { body: { desk: 'paper', action: 'add', code: '000660', dir: 'up', trig: 20000, qty: 1 } });
  const cx = await c.call('POST', '/trade/paper/cond', { body: { desk: 'paper', action: 'cancel', id: x.body.item.id } });
  assert.equal(cx.status, 200); assert.equal(cx.body.item.status, 'cancelled');
  book(c.st, 9950); await c.t.paperCond.tick(); assert.equal(watchOrders(db).length, 0);
  step(c); book(c.st, 9890); await c.t.paperCond.tick();
  assert.equal(watchOrders(db).length, 1); assert.equal(watchOrders(db)[0].code, '005930');
  assert.equal(watchOrders(db).filter(o => o.code === '000660').length, 0, '취소한 감시는 사지 않음');
  await c.close();
});

/* ── 엔진만 따로(가짜 의존성) ── */
function rig(over = {}) {
  const cfg = new Map(), placed = [], alerts = [];
  const st = { t: Date.parse('2027-01-13T10:00:00+09:00'), price: 10000, open: null, auth: true, orders: [], stateOk: true };
  const deps = {
    now: () => st.t,
    sbGet: async () => { const r = cfg.get('paper_cond'); return r ? [JSON.parse(JSON.stringify(r))] : []; },
    sbWrite: async (p, m, rows) => { for (const r of rows) cfg.set(r.key, JSON.parse(JSON.stringify(r))); },
    getQuote: async () => ({ price: st.price, upper: 13000 }),
    isOpenDay: async () => st.open,
    alert: t => alerts.push(t),
    authority: () => st.auth, enabled: () => true,
    place: async b => { placed.push(b); return { ok: true, order: { id: 'o' + placed.length, filled: 0 } }; },
    paperState: async () => (st.stateOk ? { ok: true, orders: st.orders } : { ok: false }),
    orderOf: () => null, holdMs: 60000,
    ...over,
  };
  const c = createCond(deps);
  return { c, st, cfg, placed, alerts, items: () => ((cfg.get('paper_cond') || {}).value || {}).items || [] };
}

test('보류: 한도·긴급정지로 주문이 거부되면 감시를 이어가고 1분 쉬었다 다시, 알림은 한 번', async () => {
  let n = 0;
  const R = rig({ place: async b => { n++; return { ok: false, status: 403, error: '1일 누적 한도 초과 (5,000,000원)' }; } });
  await R.c.add({ code: '005930', dir: 'up', trig: 10000, qty: 1 });
  await R.c.tick();
  assert.equal(n, 1); assert.equal(R.items()[0].status, 'watching'); assert.match(R.items()[0].note, /보류/);
  R.st.t += 10000; await R.c.tick(); assert.equal(n, 1, '1분 안에는 다시 안 함');
  R.st.t += 60000; await R.c.tick(); assert.equal(n, 2);
  assert.equal(R.alerts.filter(a => /보류/.test(a)).length, 1);
});

test('재시작: 주문 중(firing)으로 남은 감시는 다시 사지 않음 — 주문이 있으면 맞추고, 없으면 실패로 끝내고 알림', async () => {
  const R = rig();
  R.cfg.set('paper_cond', { key: 'paper_cond', value: { items: [
    { id: 'aaa1', code: '005930', dir: 'up', trig: 9000, qty: 1, status: 'firing', startDay: '2027-01-13', expiresDay: '2027-01-19', firedAt: 1 },
    { id: 'bbb2', code: '000660', dir: 'up', trig: 9000, qty: 1, status: 'firing', startDay: '2027-01-13', expiresDay: '2027-01-19', firedAt: 1 },
  ], ext: [] } });
  R.st.orders = [{ id: 'P1', origin: 'watch:aaa1' }];
  R.st.stateOk = false; await R.c.tick();
  assert.equal(R.items().filter(x => x.status === 'firing').length, 2, '장부를 못 읽으면 기다림');
  R.st.stateOk = true; await R.c.tick();
  const by = Object.fromEntries(R.items().map(x => [x.id, x]));
  assert.equal(by.aaa1.status, 'ordered'); assert.equal(by.aaa1.orderId, 'P1');
  assert.equal(by.bbb2.status, 'failed');
  assert.equal(R.placed.length, 0, '재시작 뒤 다시 주문하지 않음');
  assert.ok(R.alerts.some(a => /확인 불가/.test(a)));
});

test('저장이 안 되면 주문하지 않음(두 번 사기 방지) · 주문 권한 없는 인스턴스는 지켜보지 않음', async () => {
  const R = rig();
  await R.c.add({ code: '005930', dir: 'up', trig: 10000, qty: 1 });
  R.st.auth = false; await R.c.tick(); assert.equal(R.placed.length, 0);
  R.st.auth = true;
  const w = R.cfg; let failW = true;
  const R2 = rig({ sbGet: async () => { const r = w.get('paper_cond'); return r ? [JSON.parse(JSON.stringify(r))] : []; }, sbWrite: async (p, m, rows) => { if (failW) throw new Error('down'); for (const r of rows) w.set(r.key, r); } });
  await R2.c.tick(); assert.equal(R2.placed.length, 0);
  failW = false; R2.st.t += 1000; await R2.c.tick(); assert.equal(R2.placed.length, 1);
});

test('유효기간: 5거래일 뒤 15:20에 만료 · 평일 휴장은 하루 늘림(한 번만) · 장 밖·주말엔 지켜보지 않음', async () => {
  const R = rig();
  R.st.price = 9000;
  await R.c.add({ code: '005930', dir: 'up', trig: 10000, qty: 1 });
  assert.equal(R.items()[0].expiresDay, '2027-01-19');
  R.st.t = Date.parse('2027-01-15T10:00:00+09:00'); R.st.open = false;   // 금요일 휴장
  await R.c.tick(); R.st.t += 40000; await R.c.tick();
  assert.equal(R.items()[0].expiresDay, '2027-01-20');
  R.st.open = null; R.st.price = 10000;
  R.st.t = Date.parse('2027-01-16T10:00:00+09:00'); await R.c.tick();   // 토요일
  R.st.t = Date.parse('2027-01-18T08:30:00+09:00'); await R.c.tick();   // 월 장 전
  R.st.t = Date.parse('2027-01-18T15:25:00+09:00'); await R.c.tick();   // 월 15:20 뒤
  assert.equal(R.placed.length, 0);
  R.st.price = 9000;
  R.st.t = Date.parse('2027-01-20T15:21:00+09:00'); await R.c.tick();
  assert.equal(R.items()[0].status, 'expired');
  assert.ok(R.alerts.some(a => /만료/.test(a)));
  // 금요일 15:20 뒤에 걸면 월요일부터
  const R3 = rig(); R3.st.t = Date.parse('2027-01-15T16:00:00+09:00');
  await R3.c.add({ code: '005930', dir: 'down', trig: 9000, qty: 1 });
  assert.equal(R3.items()[0].startDay, '2027-01-18'); assert.equal(R3.items()[0].expiresDay, '2027-01-22');
});

test('최대 20개 · 입력 점검', async () => {
  const R = rig();
  for (let i = 0; i < 20; i++) assert.equal((await R.c.add({ code: String(100000 + i), dir: 'up', trig: 10000, qty: 1 })).ok, true);
  assert.equal((await R.c.add({ code: '200000', dir: 'up', trig: 10000, qty: 1 })).status, 409);
  assert.equal((await R.c.add({ code: '12345', dir: 'up', trig: 10000, qty: 1 })).status, 400);
  assert.equal((await R.c.add({ code: '200001', dir: 'side', trig: 10000, qty: 1 })).status, 400);
  assert.equal((await R.c.add({ code: '200001', dir: 'up', trig: -1, qty: 1 })).status, 400);
  assert.equal((await R.c.add({ code: '200001', dir: 'up', trig: 10000, qty: 1.5 })).status, 400);
  assert.equal((await R.c.add({ code: '200001', dir: 'up', trig: 10003, qty: 1 })).ok, false, '꽉 차 있음');
  const R2 = rig(); const a = await R2.c.add({ code: '200001', dir: 'up', trig: 10003, qty: 1 });
  assert.equal(a.item.trig, 10000, '조건가는 호가 단위로 내림');
});
