'use strict';
/* 시간봉 수집(2026-12-03): 일반종목 440개의 09~20시 1시간봉을 정시 +3분 뒤마다 모아 intraday_hourly 에 저장.
   - KIS 분봉 조회(FHKST03010200): 한 번에 최대 30분봉(최신순) → 시간봉 1개 = 종목당 2회(정시 직전 30분 + 그 앞 30분)
   - 시간봉 H = H:00 초과 ~ (H+1):00 이하 분봉(분봉 라벨 = 분 마감 시각). 10:00 라벨 분봉은 9시 봉에 속함
   - 기본은 통합시세(UN, KRX+NXT 합산). UN 이 거절되면 KRX(J)로, 15시 이후는 NXT(NX)를 더해 합침
   - 최근 5거래일만 보관, 그 이전은 keep=false 행만 자동 삭제. 보유·거래 종목은 keep=true 로 남김 */
const HOURS = [9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19];
const DELAY_SEC = 180;          // 정시 지나고 이 시간 뒤부터 그 시간 봉 수집(체결 집계 지연 여유)
const KEEP_DAYS = 5;
const MAX_ATTEMPTS = 3;

const num = v => { if (v == null || v === '') return null; const n = Number(String(v).replace(/,/g, '')); return Number.isFinite(n) ? n : null; };
const toSec = t => { const s = String(t || '').padStart(6, '0'); return +s.slice(0, 2) * 3600 + +s.slice(2, 4) * 60 + +s.slice(4, 6); };
const hhmmss = sec => { const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60); return String(h).padStart(2, '0') + String(m).padStart(2, '0') + '00'; };

/* KIS 분봉 응답 → [{t(초), o,h,l,c,v}] (0·결측 제외) */
function parseMinuteRows(body) {
  const rows = (body && Array.isArray(body.output2)) ? body.output2 : [];
  return rows.map(r => ({ t: toSec(r.stck_cntg_hour), o: num(r.stck_oprc), h: num(r.stck_hgpr), l: num(r.stck_lwpr), c: num(r.stck_prpr), v: num(r.cntg_vol) || 0 }))
    .filter(r => r.t > 0 && r.c > 0);
}
/* 여러 시장(J·NX)에서 받은 같은 분봉을 합침: 거래량 합, 고가 최대, 저가 최소, 시가·종가는 먼저 온 쪽 */
function mergeMinutes(lists) {
  const m = new Map();
  for (const L of lists) for (const r of L) {
    const x = m.get(r.t);
    if (!x) m.set(r.t, { ...r }); else { x.v += r.v; x.h = Math.max(x.h || 0, r.h || 0); x.l = Math.min(x.l || Infinity, r.l || Infinity); }
  }
  return [...m.values()].sort((a, b) => a.t - b.t);
}
/* 분봉 → 시간봉(없으면 null). 거래대금은 분봉 거래량×분봉 종가 합(추정) */
function buildBar(rows, hour) {
  const lo = hour * 3600, hi = (hour + 1) * 3600;
  const r = rows.filter(x => x.t > lo && x.t <= hi && x.v > 0).sort((a, b) => a.t - b.t);
  if (!r.length) return null;
  let h = -Infinity, l = Infinity, v = 0, amt = 0;
  for (const x of r) { h = Math.max(h, x.h || x.c); l = Math.min(l, x.l || x.c); v += x.v; amt += x.v * x.c; }
  return { open: r[0].o || r[0].c, high: h, low: l, close: r[r.length - 1].c, volume: v, amount: Math.round(amt) };
}
/* 지금(KST 초) 수집할 차례가 된 시간들 */
function dueHours(nowSec, done) { return HOURS.filter(h => nowSec >= (h + 1) * 3600 + DELAY_SEC && !done.has(h)); }
/* 최근 n거래일의 맨 앞 날짜(그보다 이전은 삭제 대상). 날짜가 n개 미만이면 null */
function retentionCutoff(dates, n = KEEP_DAYS) { const u = [...new Set(dates)].sort().reverse(); return u.length >= n ? u[n - 1] : null; }

function createCollector(deps) {
  const { kisGet, sbGet, sbWrite, log = console.log, sleep = ms => new Promise(r => setTimeout(r, ms)), paceMs = 150 } = deps;
  const S = { date: null, done: new Set(), tries: {}, running: false, mode: 'UN', codes: null, last: null, err: [] };
  const note = m => { S.err.unshift(new Date().toISOString().slice(11, 19) + ' ' + m); S.err.length = Math.min(S.err.length, 20); log('[시간봉] ' + m); };

  async function fetchMin(code, t, hour, forceJ) {
    const mk = (S.mode === 'UN' && !forceJ) ? ['UN'] : ['J'].concat(hour >= 15 ? ['NX'] : []);
    const lists = []; let anyOk = false;
    for (const m of mk) {
      let r;
      for (let k = 0; k < 4; k++) {   // 초당 호출 한도 초과(EGW00201)는 잠깐 쉬었다 다시 — 다른 매매 감시와 한도를 나눠 쓰므로 자주 생김
        r = await kisGet({ FID_ETC_CLS_CODE: '', FID_COND_MRKT_DIV_CODE: m, FID_INPUT_ISCD: code, FID_INPUT_HOUR_1: hhmmss(t), FID_PW_DATA_INCU_YN: 'N' });
        const msg = r && r.body && ((r.body.msg1 || '') + (r.body.msg_cd || ''));
        if (r && !r.ok && /초당|EGW00201/.test(msg || '') && k < 3) { await sleep(1200); continue; }
        break;
      }
      if (r && r.ok) { anyOk = true; lists.push(parseMinuteRows(r.body)); }
      else if (S.mode === 'UN' && !forceJ && m === 'UN') return { fail: true, msg: (r && r.body && (r.body.msg1 || r.body.msg_cd)) || ('HTTP ' + (r && r.http)) };
      await sleep(paceMs);
    }
    return anyOk ? { rows: mergeMinutes(lists) } : { fail: true, msg: 'no ok' };
  }
  async function barFor(code, hour, forceJ) {
    const a = await fetchMin(code, (hour + 1) * 3600, hour, forceJ); if (a.fail) return a;
    const b = await fetchMin(code, hour * 3600 + 1800, hour, forceJ); if (b.fail) return b;
    const bar = buildBar(mergeMinutes([a.rows, b.rows]), hour);
    // 통합시세(UN)가 이 종목은 거래량 0 분봉만 주면 KRX(J)(+15시 이후 NX)로 다시 받아 본다
    if (!bar && S.mode === 'UN' && !forceJ) { const r = await barFor(code, hour, true); if (r.bar) r.bar._src = hour >= 15 ? 'J+NX' : 'J'; return r; }
    return { bar };
  }
  async function codesToday() {
    if (S.codes && S.codes.date === S.date) return S.codes.list;
    const r = await sbGet('stocks?select=code&security_type=eq.STOCK&is_active=eq.true&order=code&limit=1000');
    S.codes = { date: S.date, list: r.map(x => x.code) }; return S.codes.list;
  }
  async function collectHour(date, hour) {
    const codes = await codesToday();
    const have = new Set((await sbGet(`intraday_hourly?select=code&trade_date=eq.${date}&hour=eq.${hour}&limit=2000`)).map(x => x.code));
    const pri = new Set();   // 보유·최근 거래 종목을 먼저 받아 화면에 빨리 보이게
    try { (await sbGet('paper_positions?select=code&qty=gt.0&limit=500')).forEach(x => pri.add(x.code)); } catch (_) {}
    try { (await sbGet(`paper_orders?select=code&created_at=gte.${date}T00:00:00%2B09:00&limit=1000`)).forEach(x => pri.add(x.code)); } catch (_) {}
    const todo = codes.filter(c => !have.has(c)).sort((x, y) => (pri.has(y) ? 1 : 0) - (pri.has(x) ? 1 : 0));
    let buf = [], fail = 0, empty = 0, ok = 0, first = true;
    const flush = async () => { if (!buf.length) return; await sbWrite('intraday_hourly?on_conflict=trade_date,code,hour', 'POST', buf); buf = []; };
    for (const code of todo) {
      let r; try { r = await barFor(code, hour); } catch (e) { r = { fail: true, msg: e.message }; }
      if (r.fail && first && S.mode === 'UN') { S.mode = 'J'; note(`통합시세(UN) 거절(${r.msg}) → KRX(J)${hour >= 15 ? '+NXT(NX)' : ''}로 전환`); try { r = await barFor(code, hour); } catch (e) { r = { fail: true, msg: e.message }; } }
      first = false;
      if (r.fail) { fail++; if (fail <= 3) note(`${code} ${hour}시 실패: ${r.msg}`); continue; }
      if (!r.bar) { empty++; continue; }
      ok++; { const { _src, ...bar } = r.bar; buf.push({ trade_date: date, code, hour, ...bar, src: _src || (S.mode === 'UN' ? 'UN' : (hour >= 15 ? 'J+NX' : 'J')) }); }
      if (buf.length >= 200) await flush();
    }
    await flush();
    note(`${date} ${hour}시 봉: 저장 ${ok} · 거래없음 ${empty} · 실패 ${fail} / 대상 ${todo.length}(이미 ${have.size})`);
    return { fail, todo: todo.length };
  }
  async function retention(date) {
    return;   // 2026-12-06: 시간대별 가격은 계속 저장(삭제 안 함) — 예전에는 최근 5거래일(keep 제외)만 남기고 지웠음
    const rows = await sbGet('intraday_hourly?select=trade_date&hour=eq.9&order=trade_date.desc&limit=3000');
    const cut = retentionCutoff(rows.map(x => x.trade_date));
    if (cut) { await sbWrite(`intraday_hourly?trade_date=lt.${cut}&keep=eq.false`, 'DELETE'); note(`보관 정리: ${cut} 이전(keep 제외) 삭제`); }
  }
  async function markKeep(date) {
    const set = new Set();
    try { (await sbGet('paper_positions?select=code&qty=gt.0&limit=500')).forEach(x => set.add(x.code)); } catch (_) {}
    try { (await sbGet(`paper_orders?select=code&created_at=gte.${date}T00:00:00%2B09:00&limit=1000`)).forEach(x => set.add(x.code)); } catch (_) {}
    if (set.size) { await sbWrite(`intraday_hourly?trade_date=eq.${date}&code=in.(${[...set].join(',')})`, 'PATCH', { keep: true }); note(`보유·거래 종목 ${set.size}개 keep 표시`); }
  }
  /* now: {date, sec, tradingDay} */
  async function tick(now) {
    if (S.running || !now.tradingDay) return;
    if (S.date !== now.date) { S.date = now.date; S.done = new Set(); S.tries = {}; S.codes = null; }
    const due = dueHours(now.sec, S.done); if (!due.length) return;
    S.running = true;
    try {
      for (const h of due) {
        const r = await collectHour(now.date, h);
        S.tries[h] = (S.tries[h] || 0) + 1;
        if (r.fail <= Math.max(2, Math.floor(r.todo * 0.03)) || S.tries[h] >= MAX_ATTEMPTS) S.done.add(h);
        S.last = { date: now.date, hour: h, at: new Date().toISOString(), fail: r.fail, todo: r.todo };
        if (h === HOURS[HOURS.length - 1] && S.done.has(h)) { await markKeep(now.date); await retention(now.date); }
      }
    } catch (e) { note('수집 오류: ' + e.message); }
    finally { S.running = false; }
  }
  return { tick, state: () => ({ date: S.date, mode: S.mode, done: [...S.done], tries: S.tries, running: S.running, last: S.last, err: S.err }), _S: S };
}
module.exports = { HOURS, DELAY_SEC, KEEP_DAYS, parseMinuteRows, mergeMinutes, buildBar, dueHours, retentionCutoff, hhmmss, toSec, createCollector };
