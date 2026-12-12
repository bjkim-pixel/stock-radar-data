'use strict';
// kis-ws-conn.js — KIS 실시간 웹소켓 연결 관리 (2026-12-12 server.js에서 분리)
//
// 2026-12-09 07:56 KST 서버가 "WebSocket is not open: readyState 0 (CONNECTING)"로 죽었다.
// 원인: 12시간 주기 승인키 재발급 → reconnectKisWs()가 옛 소켓을 닫고 0.5초 뒤 새로 연결하는데,
// 옛 소켓의 'close' 처리도 재연결을 하나 더 예약해 소켓이 두 개 생겼다. 먼저 열린 소켓의 'open'이
// "준비됨"으로 표시한 순간 kisWs 변수는 아직 연결 중인 두 번째 소켓을 가리키고 있어 send()가 예외를 던졌다.
// 여기서는 (1) 현재 소켓이 아닌 옛 소켓의 이벤트는 무시하고 닫으며, (2) 재연결 예약은 하나만 두고,
// (3) 열린 소켓에만 보내고 보내기 예외도 삼킨다.
function createKisConn({ WebSocket, url, onOpen, onMessage, onClose, onSocket, log = console, timers = { setTimeout, clearTimeout } }) {
  let ws = null;
  let attempt = 0;
  let timer = null;

  function setSocket(s) { ws = s; if (onSocket) onSocket(s); }
  function clearTimer() { if (timer) { timers.clearTimeout(timer); timer = null; } }
  function later(ms) { clearTimer(); timer = timers.setTimeout(() => { timer = null; connect(); }, ms); }

  function connect() {
    clearTimer();
    const sock = new WebSocket(url);
    setSocket(sock);
    sock.on('open', () => {
      if (sock !== ws) { try { sock.close(); } catch (_) {} return; }   // 옛 소켓 — 버림
      attempt = 0;
      onOpen();
    });
    sock.on('message', (raw) => { if (sock === ws) onMessage(raw); });
    sock.on('close', (code, reason) => {
      if (sock !== ws) return;   // 일부러 닫은 옛 소켓 — 재연결 예약 안 함
      onClose(code, reason);
      scheduleReconnect();
    });
    sock.on('error', (err) => { log.error('[KIS WS] 에러:', err && err.message); });
    return sock;
  }

  function scheduleReconnect() {
    attempt += 1;
    later(Math.min(30000, 1000 * 2 ** Math.min(attempt, 5)));
  }

  function reconnect(delayMs = 500) {
    const old = ws;
    setSocket(null);             // 옛 소켓의 close 이벤트가 재연결을 또 예약하지 않게 먼저 떼어 냄
    try { old && old.close(); } catch (_) {}
    later(delayMs);
  }

  function isOpen() { return !!ws && ws.readyState === WebSocket.OPEN; }

  function send(text) {
    if (!isOpen()) return false;
    try { ws.send(text); return true; }
    catch (err) { log.error('[KIS WS] 전송 실패(무시):', err && err.message); return false; }
  }

  function close() { const old = ws; setSocket(null); clearTimer(); try { old && old.close(); } catch (_) {} }

  return { connect, reconnect, scheduleReconnect, send, isOpen, close, get socket() { return ws; }, get pending() { return !!timer; } };
}

module.exports = { createKisConn };
