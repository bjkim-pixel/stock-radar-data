'use strict';
// 2026-12-09 서버 다운(연결 중인 소켓에 send → 예외) 재발 방지 시험
const test = require('node:test');
const assert = require('node:assert');
const { EventEmitter } = require('node:events');
const { createKisConn } = require('../kis-ws-conn');

class FakeWS extends EventEmitter {
  static CONNECTING = 0; static OPEN = 1; static CLOSING = 2; static CLOSED = 3;
  static all = [];
  constructor(url) { super(); this.url = url; this.readyState = 0; this.sent = []; FakeWS.all.push(this); }
  send(t) { if (this.readyState !== 1) throw new Error(`WebSocket is not open: readyState ${this.readyState} (CONNECTING)`); this.sent.push(t); }
  open() { this.readyState = 1; this.emit('open'); }
  close() { if (this.readyState === 3) return; this.readyState = 3; this.emit('close', 1000, ''); }
}
function fakeTimers() {
  const q = [];
  return { q, setTimeout: (fn, ms) => { const h = { fn, ms }; q.push(h); return h; }, clearTimeout: (h) => { const i = q.indexOf(h); if (i >= 0) q.splice(i, 1); }, runAll() { while (q.length) q.shift().fn(); } };
}
function make() {
  FakeWS.all = [];
  const timers = fakeTimers();
  const ev = { open: 0, close: 0, msg: 0, socket: [] };
  const log = { error() {} };
  const conn = createKisConn({ WebSocket: FakeWS, url: 'ws://x', timers, log,
    onOpen: () => { ev.open++; assert.ok(conn.send('sub'), '열린 직후 보내기는 성공해야 함'); },
    onMessage: () => ev.msg++, onClose: () => ev.close++, onSocket: (s) => ev.socket.push(s) });
  return { conn, timers, ev };
}

test('연결 중인 소켓에 보내도 예외 없이 false', () => {
  const { conn } = make();
  conn.connect();
  assert.strictEqual(FakeWS.all[0].readyState, 0);
  assert.doesNotThrow(() => assert.strictEqual(conn.send('x'), false));
});

test('재연결 때 소켓은 하나만 새로 생기고 옛 소켓 close가 재연결을 또 예약하지 않음', () => {
  const { conn, timers, ev } = make();
  conn.connect(); FakeWS.all[0].open();
  conn.reconnect(500);                 // 승인키 재발급 경로
  assert.strictEqual(ev.close, 0, '일부러 닫은 옛 소켓의 close는 무시');
  assert.strictEqual(timers.q.length, 1, '재연결 예약은 하나');
  timers.runAll();
  assert.strictEqual(FakeWS.all.length, 2);
});

test('12/9 상황 재현: 옛 소켓이 늦게 열려도 연결 중 소켓에 send하지 않음', () => {
  const { conn, ev } = make();
  conn.connect(); const a = FakeWS.all[0];
  conn.connect(); const b = FakeWS.all[1];   // 예약이 겹쳐 두 번 연결된 경우
  assert.doesNotThrow(() => a.open());       // 옛 소켓 open — 예전엔 여기서 b.send()가 예외
  assert.strictEqual(ev.open, 0, '옛 소켓 open은 무시');
  assert.strictEqual(a.readyState, 3, '옛 소켓은 닫음');
  assert.strictEqual(b.readyState, 0);
  b.open();
  assert.strictEqual(ev.open, 1);
  assert.deepStrictEqual(b.sent, ['sub']);
});

test('끊기면 재연결 예약은 하나만, 열리면 다시 보냄', () => {
  const { conn, timers, ev } = make();
  conn.connect(); FakeWS.all[0].open();
  FakeWS.all[0].close();
  assert.strictEqual(ev.close, 1);
  assert.strictEqual(timers.q.length, 1);
  conn.scheduleReconnect();
  assert.strictEqual(timers.q.length, 1, '겹친 예약은 하나로 합침');
  timers.runAll();
  FakeWS.all[1].open();
  assert.strictEqual(ev.open, 2);
  assert.strictEqual(conn.isOpen(), true);
});

test('옛 소켓 메시지는 무시', () => {
  const { conn, ev } = make();
  conn.connect(); const a = FakeWS.all[0]; a.open();
  conn.reconnect(); a.emit('message', Buffer.from('x'));
  assert.strictEqual(ev.msg, 0);
});
