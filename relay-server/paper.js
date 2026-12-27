'use strict';
/* ════════════════════════════════════════════════════════════════════════
   가상매매 (매매 3~4단계) — KIS 모의투자 없이 자체 체결 시뮬레이터 + 자동 매도 엔진
   · 시세·호가: 실전 API 읽기 전용(trade.js getQuote). KIS 주문 API 는 호출하지 않음(이 파일에는 주문 전송 코드가 없음)
   · 주문·체결·보유는 Supabase paper_* 테이블에만 기록(서비스 키, relay 전용)
   · 사람이 내는 주문은 trade.js 의 로그인·거래 PIN 세션·한도·긴급 정지(guard/checkLimits)를 먼저 통과
   · 자동 매도(4단계): 보유 종목마다 익절 1~5단계 지정가 매도를 걸어두고, 현재가가 손절가 이하가 되면
     남은 매도 주문을 모두 취소한 뒤 남은 수량 전부를 시장가로 매도. 장 마감에 당일 주문은 소멸하고
     다음 거래일 첫 시세에서 다시 접수. 긴급 정지 중에도 매도(손절·익절)는 계속함(정지는 신규 매수만 막음)
   · 호가 10단계는 08:05·09:00·12:00·15:10·16:05(보유·미체결 종목)과 사람 주문·체결·손절 시점에만 저장, 14일 뒤 삭제
   · 8단계(NXT·시간외): 08:00~20:00 동안 종목별 세션(session.js)에 따라 주문·체결. 프리·애프터마켓은 지정가만 —
     손절은 시장가 대신 매수 1호가 n호가 아래 지정가로 내고, 일정 시간 안에 다 안 팔리면 취소 후 다시 냄.
     주문마다 거래소(venue)를 기록: KRX 정규장 주문은 15:30 소멸(애프터마켓 16:00 에 익절 재접수), NXT·SOR 는 20:00 소멸
   ════════════════════════════════════════════════════════════════════════ */
const { createOptCol, cleanOrigin, sidOfOrigin } = require('./opt-col');
const E = require('./paper-engine');
const SES = require('./session');
const { computeReport } = require('./paper-report');

const MISSING = /42P01|PGRST205|does not exist/;
const SLOTS = [['pre', 8 * 60 + 5], ['open', 9 * 60], ['noon', 12 * 60], ['close', 15 * 60 + 10], ['after', 16 * 60 + 5]];
const SNAP_WINDOW = 10, KEEP_DAYS = 14;
const { T } = SES;
const rnd = () => Math.random().toString(36).slice(2, 6);
const TR = require('./trail');
const RT = require('./ratchet');
const isTp = o => /^tp[1-5]$/.test(String(o.reason || ''));

/* 익절 단계 수량 배분(순수 함수).
   steps: [{n,p,q(원래 계획 수량 = 비중),sold(이미 판 수량)}], avail: 지금 익절에 쓸 수 있는 보유 수량
   계획 전체 수량 base = avail + Σsold 를 원래 비중대로 나눈 뒤(최대 나머지 방식), 이미 판 만큼 뺀다.
   반환: { n: 걸어둘 수량 } — 합계는 항상 avail */
function allocSteps(steps, avail) {
  const S = (steps || []).filter(s => s.q > 0).sort((a, b) => a.n - b.n);
  const out = {};
  for (const s of S) out[s.n] = 0;
  if (!S.length || avail <= 0) return out;
  const sold = S.reduce((a, s) => a + (s.sold || 0), 0), base = avail + sold, W = S.reduce((a, s) => a + s.q, 0);
  // 최대 나머지 방식: 비중대로 내림 배분 후 남는 주식은 소수점이 큰 단계부터(같으면 앞 단계 = 낮은 가격부터) 1주씩
  const quota = S.map(s => base * s.q / W), target = quota.map(Math.floor);
  let left = base - target.reduce((a, x) => a + x, 0);
  const order = S.map((s, i) => i).sort((a, b) => (quota[b] - target[b]) - (quota[a] - target[a]) || a - b);
  for (const i of order) { if (left <= 0) break; target[i]++; left--; }
  const want = S.map((s, i) => Math.max(0, target[i] - (s.sold || 0)));
  let diff = avail - want.reduce((a, x) => a + x, 0);   // 이미 판 수량이 목표보다 많았던 단계 때문에 생긴 차이를 뒤 단계부터 맞춤
  for (let i = S.length - 1; diff !== 0 && i >= 0; i--) {
    if (diff > 0) { want[i] += diff; diff = 0; }
    else { const d = Math.min(want[i], -diff); want[i] -= d; diff += d; }
  }
  S.forEach((s, i) => { out[s.n] = want[i]; });
  return out;
}

function createPaper(deps) {
  const now = deps.now || Date.now;
  /* 같은 엔진을 드라이런 전용 장부로도 띄운다(실전매매 자동매매, 2026-11-19): 테이블 접두사·알림 이름·한도 기준만 다르고 체결 규칙은 같음 */
  const PFX = /^[a-z]+$/.test(String(deps.table || '')) ? deps.table : 'paper';
  const TB = { orders: `${PFX}_orders`, fills: `${PFX}_fills`, positions: `${PFX}_positions`, events: `${PFX}_events`, snaps: `${PFX}_book_snaps` };
  const IDP = PFX === 'paper' ? '' : PFX.slice(0, 2);   // 드라이런 주문·체결 번호는 'dr' 로 시작(가상 번호와 겹치지 않게)
  const LBL = deps.label || '가상매매', SNAPS = deps.snaps !== false, LIM_MODE = deps.limitMode === 'REAL' ? 'REAL' : 'VIRTUAL';
  const fees = deps.fees || { buy: 0, sell: 0 };
  const AFTER_SWEEP_MS = deps.afterSweepMs > 0 ? deps.afterSweepMs : 0;   // 15:30 이후 전 종목 점검 간격(0 = 루프마다)
  const STOP_TICKS = deps.stopTicks || 5, STOP_RETRY_MS = (deps.stopRetrySec || 20) * 1000;   // 시간외 손절 지정가: 매수 1호가 n호가 아래 · 다 안 팔리면 다시 내는 간격
  const TRAIL_PCT = deps.tpTrail || 2;   // 트레일링 익절 기본 폭(%) — 계획에 trail 이 없을 때
  const route = (ses) => (ses.venue === 'SOR' && deps.noSor) ? (ses.name === 'regular' ? 'KRX' : 'NXT') : ses.venue;   // % — 기본 0(수수료·세금 무시), 체결 행에 fee 를 따로 저장해 나중에 재계산 가능
  const orders = new Map(), positions = new Map(), lastPx = new Map();
  let fills = [];                                   // 오늘 체결(최신이 앞)
  const snapDone = new Set(), cids = new Map(), warned = new Map(), reopen = new Set(), srcOf = new Map();   // reopen: 전날 소멸한 익절 주문을 다시 거는 종목(내역에 '장 시작 재접수'로 표시)
  const dirty = { orders: new Map(), fills: new Map(), pos: new Map() };
  const hb = { day: '', open: false, close: false, lastTick: 0, restartPending: false, sweptAt: 0, closedDay: '' };   // sweptAt: 이 프로세스가 감시를 한 바퀴 마친 시각(재시작 복구용) · closedDay: 휴장으로 확인된 날
  /* 2026-12-25: 한 주기에서 종목 점검에 쓰는 시간 예산(ms, 0 = 끔). 시세 조회가 느려 한 바퀴가 60초를 넘으면 /health/engine 이
     살아 있는 루프를 '멈춤'으로 보고했다(12-24 09:56, 98초). 종목 하나를 마칠 때마다 진행 시각(hb.lastTick)을 갱신하고,
     예산을 넘기면 남은 종목은 다음 주기로 넘긴다(시작 위치를 기억해 모든 종목을 차례로 점검 — 굶는 종목 없음) */
  const TICK_BUDGET_MS = deps.tickBudgetMs == null ? 30000 : (deps.tickBudgetMs > 0 ? deps.tickBudgetMs : 0);
  let sweepPos = 0;   // 다음 주기에 먼저 점검할 종목 위치
  let loaded = false, missing = false, ticking = false, lastPurge = '', persistAlerted = false;

  /* ── 시간 ── */
  const kstOf = ms => {
    const d = new Date(ms + 9 * 3600e3);
    return { day: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes(), sec: d.getUTCHours() * 3600 + d.getUTCMinutes() * 60 + d.getUTCSeconds(), dow: d.getUTCDay() };
  };
  const kst = () => kstOf(now());
  const dayStartIso = () => new Date(Date.parse(kst().day + 'T00:00:00+09:00')).toISOString();
  const inSession = t => !(t.dow === 0 || t.dow === 6 || t.min < T.START || t.min >= T.END);   // 엔진이 도는 시간(08:00~20:00). 종목별로 열렸는지는 sessionOf
  const fresh = q => {
    const h = /^(\d\d)(\d\d)(\d\d)$/.exec(String(q.hour || ''));
    if (!h) return false;
    const d = kst().sec - (+h[1] * 3600 + +h[2] * 60 + +h[3]);
    return d >= -5 && d <= 120;
  };
  /* 닫혀 있으면 이유를, 열려 있으면 null */
  async function closedReason(q) {
    const t = kst();
    if (t.dow === 0 || t.dow === 6) return '주말입니다';
    if (t.min < T.START || t.min >= T.END) return '거래 시간이 아닙니다(08:00~20:00)';
    if (deps.isOpenDay) { let o = null; try { o = await deps.isOpenDay(t.day); } catch (_) {} if (o === false) return '휴장일입니다'; }
    if (q) { const s = SES.sessionOf(t.min, q.info); if (!s.open) return s.reason; }
    if (q && !fresh(q)) return '시세가 갱신되지 않고 있습니다(휴장·지연)';
    return null;
  }

  /* ── 알림(같은 내용은 10분에 한 번) · 이벤트 기록 ── */
  function notify(text, key) {
    if (key) { const t = warned.get(key); if (t && now() - t < 600000) return; warned.set(key, now()); }
    try { deps.alert && deps.alert(text, LBL); } catch (_) {}
  }
  /* 사람이 낸 지정가 주문 체결 알림(4-3, 2026-12-14): 기다리던 주문이 장중에 체결될 때만(누르자마자 체결된 시장가·즉시 체결 지정가는 화면에 바로 보여 제외).
     자동매매(origin auto)·손절·익절 주문은 기존 알림 그대로. 가상 장부에서만 켬(deps.manualFillAlert) — 드라이런은 사람 주문이 없고 실전은 live.js.
     새로 생긴 체결에서만 보내므로 재시작해도 지난 체결을 다시 보내지 않음. 일부 체결은 주문당 10분에 한 번, 전부 체결은 한 번 */
  const MANUAL_ALERT = !!deps.manualFillAlert;
  function manualFillAlert(o, f) {
    const n = f.reduce((a, x) => a + x.qty, 0); if (!(n > 0)) return;
    const won = v => Math.round(v).toLocaleString('ko-KR'), px = f.reduce((a, x) => a + x.price * x.qty, 0) / n, pl = f.reduce((a, x) => a + (x.realized || 0), 0);
    const side = o.side === 'buy' ? '매수' : '매도', nm = o.name || o.code, done = o.filled >= o.qty;
    const tail = o.side === 'sell' ? ` · 실현손익 ${pl >= 0 ? '+' : ''}${won(pl)}원` : '';
    event('manual_fill', o.code, { orderId: o.id, side: o.side, qty: n, price: Math.round(px), filled: o.filled, total: o.qty, realized: o.side === 'sell' ? Math.round(pl) : null });
    if (done) notify(`✅ ${LBL} ${side} 체결: ${nm} ${n === o.qty ? `${won(n)}주 ${won(px)}원` : `${won(o.qty)}주 모두 체결 · 이번 ${won(n)}주 ${won(px)}원`}${tail}`);
    else notify(`◐ ${LBL} ${side} 일부 체결: ${nm} ${won(o.filled)}/${won(o.qty)}주 · 이번 ${won(n)}주 ${won(px)}원 · 남은 ${won(o.qty - o.filled)}주 대기${tail}`, 'mfp|' + o.id);
  }
  const QW = require('./quote-watch').createQuoteWatch({ tag: PFX, notify: (t, k) => notify(t, k), now: () => now() });
  function event(kind, code, detail) {
    W(TB.events, 'POST', [{ ts: new Date(now()).toISOString(), kind, code: code || null, detail: detail || null }]).catch(() => {});
  }

  /* ── 행 변환 ── */
  const orderRow = o => ({
    id: o.id, created_at: new Date(o.createdAt).toISOString(), updated_at: new Date(o.updatedAt).toISOString(), code: o.code, name: o.name || null,
    side: o.side, type: o.type, price: o.price == null ? null : o.price, qty: o.qty, filled_qty: o.filled, avg_price: o.filled ? o.avg : null, status: o.status,
    queue_ahead: Math.round(o.queueAhead || 0), last_vol: o.lastVol == null ? null : Math.round(o.lastVol), low_seen: o.lowSeen, high_seen: o.highSeen,
    reason: o.reason || 'manual', plan: o.plan || null, note: o.note || null, ref_price: o.refPrice || null, venue: o.venue || null,
    ...(o.origin ? { origin: o.origin } : {}),
  });
  const fromOrder = r => ({
    id: r.id, createdAt: Date.parse(r.created_at), updatedAt: Date.parse(r.updated_at), code: r.code, name: r.name, side: r.side, type: r.type,
    price: r.price == null ? null : +r.price, qty: +r.qty, filled: +r.filled_qty || 0, avg: r.avg_price == null ? 0 : +r.avg_price, status: r.status,
    queueAhead: +r.queue_ahead || 0, lastVol: r.last_vol == null ? null : +r.last_vol, lowSeen: r.low_seen == null ? null : +r.low_seen, highSeen: r.high_seen == null ? null : +r.high_seen,
    reason: r.reason, plan: r.plan, note: r.note, refPrice: r.ref_price == null ? null : +r.ref_price, venue: r.venue || null, origin: r.origin || null,
  });
  const posRow = p => ({ code: p.code, name: p.name || null, qty: p.qty, avg_price: p.avg, opened_at: new Date(p.openedAt).toISOString(), updated_at: new Date(p.updatedAt).toISOString(), plan: p.plan || null });
  const fromPos = r => ({ code: r.code, name: r.name, qty: +r.qty, avg: +r.avg_price, openedAt: Date.parse(r.opened_at), updatedAt: Date.parse(r.updated_at), plan: r.plan, lowSeen: null });
  const fillRow = f => ({ id: f.id, ts: new Date(f.ts).toISOString(), order_id: f.orderId, code: f.code, side: f.side, price: f.price, qty: f.qty, amount: f.amount, fee: f.fee, realized: f.realized, reason: f.reason, ...(f.sid ? { sid: f.sid } : {}) });
  const fromFill = r => ({ id: r.id, ts: Date.parse(r.ts), orderId: r.order_id, code: r.code, side: r.side, price: +r.price, qty: +r.qty, amount: +r.amount, fee: +r.fee || 0, realized: r.realized == null ? null : +r.realized, reason: r.reason, sid: r.sid || null });

  /* ── 저장 ── */
  /* 주문 출처(origin) 컬럼은 선택 — DB 에 아직 없으면 빼고 기록(opt-col.js) */
  const OC = createOptCol('origin', { onMissing: () => console.warn(`[${PFX}] ${TB.orders}.origin 컬럼 없음 — 주문 출처 없이 기록([수시] DB 테이블·뷰 생성 → order_origin)`) });
  /* 체결의 전략 ID(sid) 컬럼도 선택 — 410_auto_trips.sql 로 추가(2026-12-11). 매도 체결도 어느 전략 몫인지 남겨 전략별 성적을 추정 없이 셈 */
  const FC = createOptCol('sid', { onMissing: () => console.warn(`[${PFX}] ${TB.fills}.sid 컬럼 없음 — 전략 ID 없이 체결 기록(410_auto_trips.sql)`) });
  const W = (path, method, body) => (path === TB.orders ? OC.write(deps.sbWrite, path, method, body) : path === TB.fills ? FC.write(deps.sbWrite, path, method, body) : deps.sbWrite(path, method, body));
  async function flush() {
    let err = null;
    for (const [id, o] of [...dirty.orders]) { try { await W(TB.orders, 'POST', [orderRow(o)]); dirty.orders.delete(id); } catch (e) { err = e; } }
    if (dirty.fills.size) {
      const rows = [...dirty.fills.values()];
      try { await W(TB.fills, 'POST', rows.map(fillRow)); for (const f of rows) dirty.fills.delete(f.id); } catch (e) { err = e; }
    }
    for (const [code, p] of [...dirty.pos]) {
      try { if (p) await W(TB.positions, 'POST', [posRow(p)]); else await W(`${TB.positions}?code=eq.${code}`, 'DELETE'); dirty.pos.delete(code); } catch (e) { err = e; }
    }
    if (err) {
      console.warn('[paper] 저장 실패(다시 시도 예정):', err.message);
      if (!persistAlerted) { persistAlerted = true; notify(`${LBL} 기록 저장에 실패했습니다. 다음 주기에 다시 시도합니다.`); }
    } else persistAlerted = false;
    return !err;
  }
  async function snap(kind, code, q, orderId) {
    if (!SNAPS) return true;   // 드라이런 장부는 호가 스냅을 남기지 않음(가상 엔진이 같은 종목을 이미 남김)
    const row = { ts: new Date(now()).toISOString(), code, kind, price: q.price, asks: q.asks.filter(l => l.p > 0).map(l => [l.p, l.q]), bids: q.bids.filter(l => l.p > 0).map(l => [l.p, l.q]), order_id: orderId || null };
    try { await W(TB.snaps, 'POST', [row]); return true; } catch (e) { console.warn('[paper] 호가 스냅 저장 실패:', e.message); return false; }
  }

  /* ── 불러오기(서버 재시작 복구) ── */
  async function init() {
    if (loaded || !deps.sbGet) return loaded;
    try {
      const since = encodeURIComponent(dayStartIso());
      const [open, today, pos, fl, sn] = await Promise.all([
        deps.sbGet(`${TB.orders}?select=*&status=in.(open,partial)&limit=500`),
        deps.sbGet(`${TB.orders}?select=*&created_at=gte.${since}&order=created_at.asc&limit=1000`),
        deps.sbGet(`${TB.positions}?select=*&limit=200`),
        deps.sbGet(`${TB.fills}?select=*&ts=gte.${since}&order=ts.desc&limit=500`),
        SNAPS ? deps.sbGet(`${TB.snaps}?select=code,kind&kind=in.(pre,open,noon,close,after)&ts=gte.${since}&limit=1000`) : [],
      ]);
      orders.clear(); positions.clear(); snapDone.clear();
      for (const r of [...open, ...today]) {
        const o = fromOrder(r);
        if (isOpen(o)) { o.lastVol = null; o.lowSeen = null; o.highSeen = null; }   // 재시작 사이의 거래량은 알 수 없으므로 첫 시세부터 다시 추적(그 사이 체결은 인정 안 함 = 보수적)
        orders.set(r.id, o);
      }
      for (const r of pos) positions.set(r.code, fromPos(r));
      fills = fl.map(fromFill);
      const day = kst().day; for (const s of sn) snapDone.add(`${day}|${s.kind}|${s.code}`);
      loaded = true; missing = false;
      const planned = [...positions.values()].filter(p => p.plan).length;
      console.log(`[${PFX}] 복구: 미체결 ${open.length}건 · 보유 ${pos.length}종목(자동 매도 계획 ${planned}) · 오늘 체결 ${fl.length}건`);
      if (planned && inSession(kst())) hb.restartPending = true;   // 장중 재시작이면 첫 감시 때 알림
    } catch (e) {
      if (MISSING.test(String(e.message))) { missing = true; }
      else console.warn('[paper] 불러오기 실패:', e.message);
      loaded = false;
    }
    return loaded;
  }

  /* ── 직렬화(주문·취소·체결·자동 매도가 동시에 돌지 않게) ── */
  let chain = Promise.resolve();
  const lock = fn => { const p = chain.then(() => fn(), () => fn()); chain = p.catch(() => {}); return p; };

  /* ── 집계 ── */
  function isOpen(o) { return o.status === 'open' || o.status === 'partial'; }
  const openFor = (code, pred) => [...orders.values()].filter(o => isOpen(o) && o.code === code && (!pred || pred(o)));
  const remainOf = list => list.reduce((a, o) => a + (o.qty - o.filled), 0);
  function dayBuyKrw() {
    const since = Date.parse(dayStartIso());
    let sum = 0;
    for (const o of orders.values()) {
      if (o.side !== 'buy' || o.createdAt < since || o.status === 'rejected') continue;
      sum += isOpen(o) ? (o.price || o.avg || 0) * (o.qty - o.filled) + o.avg * o.filled : o.avg * o.filled;
    }
    return sum;
  }
  const heldCodes = () => { const s = new Set(positions.keys()); for (const o of orders.values()) if (isOpen(o) && o.side === 'buy') s.add(o.code); return s; };
  /* 손절가: 계획에 % 가 있으면 실제 평균 매수가 기준으로 계산(호가 단위 내림), 없으면 고정 가격 */
  let preHold = null;   // (code)=>boolean|Promise — 자동매매가 이월 종목인지 알려 줌
  const stopOf = p => !p || !p.plan ? null : RT.ratchetStop(p.plan, p.avg, p.plan.peak || 0, E.floorTick);   // 손절 올리기(ratchet)가 켜진 계획은 고점·체결 단계에 따라 올라간 손절가

  /* 추가매수(피라미딩) 때 매도계획 재계산(2026-12-01): 새 주문 계획의 손절·익절 간격(%)을 '이 주문의 기준가' 대비로 읽어 새 평균단가에 다시 적용.
     이미 판 단계 수량(sold)·고점(peak)·손절 이력(hist)은 이어받고, 같은 주문의 다음 부분 체결에도 같은 간격으로 평균단가에 맞춰 다시 계산. 변경은 plan.hist 와 이벤트에 기록 */
  function pyramidPlan(old, o, fp, oldAvg, newAvg, newQty) {
    const ref = o.refPrice > 0 ? o.refPrice : fp;
    const first = !(old.pyr && old.pyr.orderId === o.id);
    const pyr = first ? { orderId: o.id, ref, steps: {}, stop: null } : old.pyr;
    const src = first ? o.plan : old;
    if (first) {
      for (const s of (o.plan.steps || [])) if (s.p > 0 && ref > 0) pyr.steps[s.n] = s.p / ref - 1;
      if (!(o.plan.stopPct > 0) && o.plan.stop > 0 && ref > 0) pyr.stop = o.plan.stop / ref - 1;
    }
    const oldStop = stopOf({ qty: 0, avg: oldAvg, plan: old });
    const sold = {}; for (const s of (old.steps || [])) sold[s.n] = s.sold || 0;
    const oldRun = new Set((old.steps || []).filter(s => s.runner).map(s => s.n));
    const mk = s => { const pct = pyr.steps[s.n]; const px = pct == null ? s.p : E.floorTick(newAvg * (1 + pct)); return { ...s, p: Math.max(px, E.floorTick(newAvg * 1.003)), sold: sold[s.n] || 0, ...(s.runner || oldRun.has(s.n) ? { runner: true } : {}) }; };
    const np = { ...JSON.parse(JSON.stringify(src)), steps: (src.steps || []).map(mk), orderId: old.orderId, stopped: false, pyr, hist: Array.isArray(old.hist) ? old.hist.slice() : [], peak: old.peak || 0, curStop: 0, ...(old.sid ? { sid: old.sid } : {}) };
    if (pyr.stop != null) np.stop = E.floorTick(newAvg * (1 + pyr.stop));
    const newStop = stopOf({ qty: newQty, avg: newAvg, plan: np });
    np.hist.push({ t: now(), from: oldStop || null, to: newStop || null, why: `추가매수(피라미딩) ${fp.toLocaleString('ko-KR')}원 → 평균단가 ${Math.round(oldAvg).toLocaleString('ko-KR')}→${Math.round(newAvg).toLocaleString('ko-KR')}원, 손절·익절 재계산` });
    if (np.hist.length > 30) np.hist.splice(1, np.hist.length - 30);
    np.curStop = newStop || 0;
    event('plan_pyramid', o.code, { avg: [Math.round(oldAvg), Math.round(newAvg)], stop: [oldStop || null, newStop || null], steps: np.steps.map(x => x.p) });
    return np;
  }
  /* 체결을 주문·보유·체결 목록·익절 진행에 반영 */
  function applyFills(o, list) {
    const out = [];
    for (const f of list) {
      if (!(f.q > 0) || !(f.p > 0)) continue;
      const pos = positions.get(o.code);
      const r = E.applyFill(pos ? { qty: pos.qty, avg: pos.avg } : null, o.side, f.p, f.q);
      o.avg = (o.avg * o.filled + f.p * f.q) / (o.filled + f.q); o.filled += f.q;
      const amount = f.p * f.q;
      const row = { id: `${IDP}f${now().toString(36)}${rnd()}${out.length}`, ts: now(), orderId: o.id, code: o.code, side: o.side, price: f.p, qty: f.q, amount,
        fee: amount * (o.side === 'buy' ? fees.buy : fees.sell) / 100, realized: o.side === 'sell' ? r.realized : null, reason: o.reason || 'manual', sid: orderSid(o) };   // sid: 매도는 보유 계획의 전략(체결 반영 전에 셈)
      out.push(row); fills.unshift(row); dirty.fills.set(row.id, row);
      if (r.pos) {
        let plan = pos && pos.plan || null;
        if (o.side === 'buy' && o.plan && pos && plan && plan.orderId !== o.id) {   // 추가매수(피라미딩): 계획을 새로 덮지 않고 새 평균단가에 맞춰 손절·익절가를 다시 계산하고 이력을 남김
          plan = pyramidPlan(plan, o, f.p, pos.avg, r.pos.avg, r.pos.qty);
        } else if (o.side === 'buy' && o.plan && !(plan && plan.orderId === o.id)) {   // 새 매수 주문의 계획으로 교체(같은 주문의 부분 체결이면 진행 상황 유지)
          plan = { ...JSON.parse(JSON.stringify(o.plan)), orderId: o.id, stopped: false };
          plan.steps = (plan.steps || []).map(s => ({ ...s, sold: 0 }));
          if (sidOfOrigin(o.origin)) plan.sid = sidOfOrigin(o.origin);   // 어느 전략이 산 포지션인지(화면 표시용)
        }
        if (plan && o.side === 'sell' && isTp(o)) { const st = (plan.steps || []).find(s => 'tp' + s.n === o.reason); if (st) st.sold = (st.sold || 0) + f.q; }
        const np = { code: o.code, name: o.name || (pos && pos.name), qty: r.pos.qty, avg: r.pos.avg, openedAt: pos ? pos.openedAt : now(), updatedAt: now(), plan, lowSeen: pos ? pos.lowSeen : null, highSeen: pos ? pos.highSeen : null };
        positions.set(o.code, np); dirty.pos.set(o.code, np);
      } else { positions.delete(o.code); dirty.pos.set(o.code, null); }
    }
    o.status = o.filled >= o.qty ? 'filled' : o.filled > 0 ? 'partial' : 'open';
    o.updatedAt = now();
    dirty.orders.set(o.id, o);
    if (fills.length > 600) fills.length = 600;
    return out;
  }

  const bad = (status, error) => ({ ok: false, status, error });
  /* 주문 1건 생성(잠금 안에서만 호출). 즉시 체결분까지 반영 */
  async function createOrder({ code, name, side, type, price, qty, reason, plan, q, ref, note, venue, origin, sid }) {
    const sub = E.submit({ side, type, price, qty }, q);
    if (sub.reject) return bad(409, sub.reject);
    const t = now();
    const o = { id: `${IDP}o${t.toString(36)}${rnd()}`, createdAt: t, updatedAt: t, code, name: name || null, side, type, price: type === 'limit' ? price : null, qty, filled: 0, avg: 0, status: 'open',
      queueAhead: sub.state.queueAhead, lastVol: sub.state.lastVol, lowSeen: sub.state.lowSeen, highSeen: sub.state.highSeen, reason: reason || 'manual', plan: plan || null, note: note || null,
      venue: venue || 'KRX', src: q.mkt || null, origin: origin || null, sid: sid || null,   // origin: 자동매매가 낸 주문이면 'auto:<전략ID>'
      // 슬리피지 기준가: 손절은 손절가, 시장가는 주문 순간 상대 1호가, 지정가는 지정가
      refPrice: ref || (type === 'limit' ? price : ((side === 'buy' ? q.asks : q.bids).find(l => l.p > 0) || {}).p || q.price) };
    try { await W(TB.orders, 'POST', [orderRow(o)]); } catch (e) { console.warn('[paper] 주문 저장 실패:', e.message); return bad(503, '주문을 저장하지 못했습니다'); }
    orders.set(o.id, o);
    const f = applyFills(o, sub.fills);
    lastPx.set(code, { price: q.price, ts: t });
    return { ok: true, order: o, fills: f };
  }
  function cancelOrder(o, note) { o.status = 'cancelled'; o.note = note || o.note || null; o.updatedAt = now(); dirty.orders.set(o.id, o); }

  /* ── 사람이 내는 주문 ── */
  function cleanPlan(p) {
    if (!p || typeof p !== 'object') return null;
    const num = (v, lo, hi) => { const x = Number(v); return Number.isFinite(x) && x >= lo && x <= hi ? x : null; };
    const steps = Array.isArray(p.steps) ? p.steps.slice(0, 5).map(s => ({ n: Math.floor(num(s && s.n, 1, 5) || 0), p: num(s && s.p, 1, 1e8), q: Math.floor(num(s && s.q, 1, 1e7) || 0), ...(s && s.runner ? { runner: true } : {}), ...(s && s.t === 0 ? { t: 0 } : {}) }))
      .filter(s => s.n && s.p && s.q && E.validTick(s.p)) : [];
    const seen = new Set(), uniq = steps.filter(s => !seen.has(s.n) && seen.add(s.n));
    const stop = num(p.stop, 1, 1e8);
    const rt = p.ratchet === false ? false : (p.ratchet && typeof p.ratchet === 'object') || uniq.length ? { floorPct: num(p.ratchet && p.ratchet.floorPct, 0, 5) == null ? 0.35 : num(p.ratchet.floorPct, 0, 5) } : null;   // 익절 단계가 있으면 손절 올리기는 항상 켬
    return { stopPct: num(p.stopPct, 0.1, 50), stop: stop && E.validTick(stop) ? stop : (stop ? E.floorTick(stop) : null), target: num(p.target, 1, 1e8), trail: num(p.trail, 0.3, 20), steps: uniq, ratchet: rt, ...(p.closeStop ? { closeStop: true } : {}), ...(typeof p.tag === 'string' && /^[A-Z][A-Z0-9]{0,3}$/.test(p.tag) ? { tag: p.tag } : {}) };
  }
  async function place(body) {
    if (!(await init())) return bad(503, missing ? `${PFX} tables missing` : `${PFX} store unavailable`);
    const code = String(body.code || ''), side = body.side, type = body.type, qty = Number(body.qty);
    if (!/^[0-9A-Z]{6}$/.test(code)) return bad(400, 'bad code');
    if (side !== 'buy' && side !== 'sell') return bad(400, 'bad side');
    if (type !== 'limit' && type !== 'market') return bad(400, 'bad type');
    if (!Number.isInteger(qty) || qty < 1 || qty > 1e7) return bad(400, 'bad qty');
    const price = type === 'limit' ? Number(body.price) : null;
    if (type === 'limit' && !E.validTick(price)) return bad(400, '호가 단위에 맞지 않는 가격입니다');
    // 같은 주문 버튼 연타 방지: 화면이 주문마다 만드는 cid 가 같으면 처음 결과를 그대로 돌려줌(10분 보관)
    const cid = /^[A-Za-z0-9_-]{8,40}$/.test(String(body.cid || '')) ? String(body.cid) : null;
    if (cid && cids.has(cid)) { const c = cids.get(cid); return c.p ? c.p : { ...c.r, duplicate: true }; }
    const g = deps.guard(side, 'VIRTUAL');
    if (!g.ok) return bad(403, g.error);
    const run = (async () => {
      let q;
      try { q = await deps.getQuote(code); } catch (_) { return bad(502, '시세를 가져오지 못했습니다'); }
      const closed = await closedReason(q);
      if (closed) return bad(409, closed);
      const ses = SES.sessionOf(kst().min, q.info);
      if (type === 'market' && !ses.market) return bad(409, `${ses.label}에는 시장가 주문을 낼 수 없습니다(지정가만)`);
      if (q.vi) return bad(409, 'VI 발동 중에는 주문할 수 없습니다');
      if ((q.warnings || []).includes('거래정지')) return bad(409, '거래정지 종목입니다');
      if (type === 'limit' && ((q.upper > 0 && price > q.upper) || (q.lower > 0 && price < q.lower))) return bad(400, '상·하한가 범위를 벗어났습니다');
      const name = String(body.name || '').slice(0, 40) || null;
      return lock(async () => {
        if (side === 'sell') {
          // 수동 매도: 걸려 있는 익절 주문을 먼저 취소(남은 수량으로 다음 감시 때 다시 배분)
          const pos = positions.get(code);
          const avail = (pos ? pos.qty : 0) - remainOf(openFor(code, o => o.side === 'sell' && !isTp(o)));
          if (qty > avail) return bad(400, `매도 가능 수량 부족 (가능 ${Math.max(0, avail)}주)`);
          for (const o of openFor(code, o => o.side === 'sell' && isTp(o))) cancelOrder(o, 'manual_sell');
        } else {
          const ref = type === 'limit' ? price : ((q.asks.find(l => l.p > 0) || {}).p || q.price);
          const lim = deps.checkLimits({ mode: LIM_MODE, orderKrw: ref * qty, dayKrw: dayBuyKrw(), positions: heldCodes().size, isNewPosition: !heldCodes().has(code) });
          if (!lim.ok) return bad(403, lim.error);
        }
        const r = await createOrder({ code, name, side, type, price, qty, reason: 'manual', plan: side === 'buy' ? cleanPlan(body.plan) : null, q, venue: route(ses), origin: cleanOrigin(body.origin) });
        await flush();
        if (!r.ok) return r;
        if (side === 'sell' && !positions.has(code)) event('plan_end', code, { why: 'manual_sell' });
        snap(r.fills.length ? 'fill' : 'order', code, q, r.order.id);
        return { ok: true, order: pubOrder(r.order), fills: r.fills.map(pubFill) };
      });
    })();
    if (cid) { cids.set(cid, { p: run }); if (cids.size > 500) cids.delete(cids.keys().next().value); }
    const res = await run;
    if (cid) { if (res.ok) cids.set(cid, { r: res, t: now() }); else cids.delete(cid); }
    return res;
  }
  function cancel(id) {
    return lock(async () => {
      if (!(await init())) return bad(503, 'paper store unavailable');
      const o = orders.get(String(id || ''));
      if (!o) return bad(404, '주문을 찾을 수 없습니다');
      if (!isOpen(o)) return bad(409, '이미 끝난 주문입니다');
      if (isTp(o) || o.reason === 'stop') return bad(409, '자동 매도 주문은 보유 종목의 계획 수정으로 바꾸세요');
      cancelOrder(o, 'user');
      await flush();
      return { ok: true, order: pubOrder(o) };
    });
  }
  /* 정정: 남은 수량(또는 그 일부)을 새 지정가로 — 원주문 취소 후 같은 방향으로 새 주문(대기 순서는 새로 잡힘) */
  async function modify(body) {
    if (!(await init())) return bad(503, 'paper store unavailable');
    const o = orders.get(String(body.id || ''));
    if (!o) return bad(404, '주문을 찾을 수 없습니다');
    if (!isOpen(o)) return bad(409, '이미 끝난 주문입니다');
    if (isTp(o) || o.reason === 'stop') return bad(409, '자동 매도 주문은 매도 계획에서 바꾸세요');
    const left = o.qty - o.filled, price = Number(body.price), qty = body.qty == null || body.qty === '' ? left : Number(body.qty);
    if (!E.validTick(price)) return bad(400, '호가 단위에 맞지 않는 가격입니다');
    if (!Number.isInteger(qty) || qty < 1 || (qty > left && !(body.resize && o.filled === 0))) return bad(400, `정정 수량은 1~${left}주입니다`);
    const c = await cancel(o.id); if (!c.ok) return c;
    o.note = 'modified'; dirty.orders.set(o.id, o); await flush();
    const r = await place({ code: o.code, name: o.name, side: o.side, type: 'limit', price, qty, plan: o.side === 'buy' ? (body.plan !== undefined ? body.plan : o.plan) : null, origin: o.origin || null });
    if (!r.ok) return { ...r, error: '원주문은 취소됐고 새 주문은 거부됐습니다: ' + r.error };
    return { ok: true, order: r.order, fills: r.fills, from: o.id };
  }
  /* 보유 중 계획 수정: 손절(% 또는 가격)·목표가·익절 단계. 단계 수량 합계 = 지금 익절에 쓸 수 있는 수량이어야 함 */
  function editPlan(body) {
    return lock(async () => {
      if (!(await init())) return bad(503, 'paper store unavailable');
      const code = String(body.code || ''), pos = positions.get(code);
      if (!pos) return bad(404, '보유하지 않은 종목입니다');
      const p = cleanPlan(body);
      const noStop = !p.stopPct && !p.stop;   // 2026-11-13: 손절만·익절만 저장 허용, 둘 다 없으면 계획 해제
      const avail = pos.qty - remainOf(openFor(code, o => o.side === 'sell' && !isTp(o)));
      const sum = p.steps.reduce((a, s) => a + s.q, 0);
      // 단계 수량은 비중 — 실제 걸 수량은 allocSteps 가 매도 가능 수량 전체를 이 비중대로 나눔(단계를 지우면 남은 단계가 그 수량을 나눠 가짐)
      if (p.steps.some(s => s.p <= pos.avg * 0.5)) return bad(400, '익절 가격이 너무 낮습니다');
      for (const o of openFor(code, o => o.side === 'sell' && isTp(o))) cancelOrder(o, 'plan_edit');
      const old = pos.plan || {}, oldRun = new Set((old.steps || []).filter(s => s.runner).map(s => s.n));
      const rt = p.ratchet === false ? false : p.ratchet || (p.steps.length ? old.ratchet || { floorPct: 0.35 } : null);   // 화면에서 계획을 고쳐도 손절 올리기·러너 표시는 이어받음. 익절 단계가 있으면 항상 켬
      const hist0 = (Array.isArray(old.hist) ? old.hist : []).concat([{ t: now(), from: null, to: null, why: '매도계획 직접 수정' }]).slice(-30);
      pos.plan = noStop && !p.steps.length ? null : { ...p, ratchet: rt, hist: hist0, ...(rt ? { peak: old.peak || 0 } : {}), steps: TR.keepTrail(old.steps, p.steps.map(s => ({ ...s, sold: 0, ...(s.runner || oldRun.has(s.n) ? { runner: true } : {}) }))), orderId: old.orderId || null, stopped: false };
      pos.updatedAt = now(); dirty.pos.set(code, pos);
      await flush();
      event('plan_edit', code, { stop: stopOf(pos), steps: p.steps.length });
      return { ok: true, position: pubPos(pos) };
    });
  }

  /* ── 자동 매도(잠금 안에서, 종목별로 매 주기) ── */
  /* 반환: 손절 조건이 성립했는지(성립하면 이번 주기엔 익절 주문을 다시 걸지 않음) */
  async function stopCheck(code, q) {
    const pos = positions.get(code);
    if (!pos || !pos.plan) return false;
    { const m0 = kst().min; if (m0 < 540 || (preHold && m0 < 12 * 60 && await preHold(code, m0))) return false; }   // 2026-11-23: NXT 프리마켓(~09:00)에는 모든 종목의 손절을 보류(익절은 계속) — 얇은 호가·개인 털기로 가격이 흔들리는 시간대, 09:00 정규장부터 판단(이월 종목은 아침 보류 유예까지)
    if (RT.active(pos.plan)) {   // 보유 후 본 최고가(손절선을 올리는 기준) — 시세 사이에 찍은 새 고가도 반영
      const prevHi = pos.highSeen, nh = q.high > 0 && prevHi != null && q.high > prevHi ? q.high : 0, pk = Math.max(pos.plan.peak || 0, q.price || 0, nh);
      if (pk > (pos.plan.peak || 0)) { pos.plan.peak = pk; dirty.pos.set(code, pos); }
    }
    {   // 손절선이 올라갔으면 매도계획에 새 손절선·변경 이력을 저장하고 알림
      const ch = RT.track(pos.plan, pos.avg, pos.plan.peak || 0, E.floorTick, now());
      if (ch) { dirty.pos.set(code, pos); if (ch.from != null) { event('stop_raise', code, { from: ch.from, to: ch.to, why: ch.why }); notify(`🔼 손절선 상향: ${pos.name || code} ${Math.round(ch.from).toLocaleString('ko-KR')} → ${Math.round(ch.to).toLocaleString('ko-KR')}원 (${ch.why})`, 'sr|' + code + '|' + Math.round(ch.to)); } }
    }
    const sp = stopOf(pos);
    const newLow = q.low > 0 && pos.lowSeen != null && q.low < pos.lowSeen;   // 시세 사이에 잠깐 찍고 올라온 저가도 잡음(재시작 직후 첫 시세는 기준만 잡음)
    if (q.low > 0) pos.lowSeen = pos.lowSeen == null ? q.low : Math.min(pos.lowSeen, q.low);
    /* 종가 마감 손절(눌림목, 2026-11-26): plan.closeStop 이면 장중 흔들림은 무시하고 15:15 이후 현재가가 손절가 이하일 때만 손절 */
    if (pos.plan.closeStop && !pos.plan.stopped && kst().min < 15 * 60 + 15) return false;
    const hit = !!sp && (pos.plan.closeStop ? q.price <= sp : (q.price <= sp || (newLow && q.low <= sp)));
    if (!hit && !pos.plan.stopped) return false;                              // 한 번 손절이 시작되면 가격이 돌아와도 남은 수량을 끝까지 팜
    if (q.vi) { notify(`손절 조건이지만 VI 발동 중이라 대기합니다: ${pos.name || code}`, 'vi|' + code); return true; }
    const ses = SES.sessionOf(kst().min, q.info);
    // 시간외 손절 지정가가 아직 대기 중이면: 정해진 시간이 지나기 전엔 기다리고, 지나면 취소 후 지금 호가로 다시 냄
    const stops = openFor(code, o => o.side === 'sell' && o.reason === 'stop');
    if (stops.length) {
      if (stops.some(o => now() - o.createdAt < STOP_RETRY_MS)) return true;
      for (const o of stops) cancelOrder(o, 'stop_retry');
    }
    // 1) 걸려 있는 매도 주문(익절·수동) 모두 취소  2) 남은 수량 전부 매도(정규장 시장가 · 시간외 공격적 지정가)
    for (const o of openFor(code, o => o.side === 'sell')) cancelOrder(o, 'stop');
    const qty = pos.qty - remainOf(openFor(code, o => o.side === 'sell'));   // 취소가 안 된 매도분은 빼고(실전 어댑터에서 취소 실패 대비)
    if (qty <= 0) return true;
    const first = !pos.plan.stopped;
    const type = ses.market ? 'market' : 'limit', price = ses.market ? null : SES.stopLimitPrice(q, STOP_TICKS, E.tickOf, E.floorTick);
    const r = await createOrder({ code, name: pos.name, side: 'sell', type, price, qty, reason: 'stop', q, ref: sp || q.price, venue: route(ses), note: stops.length ? 'retry' : null, sid: planSid(pos) });
    if (!r.ok) { notify(`손절 매도 실패(${r.error}) — 다음 주기에 다시 시도: ${pos.name || code}`, 'stopfail|' + code); return true; }   // 손절 조건이면 익절 주문은 다시 걸지 않음
    const s = E.summarize(r.fills.map(f => ({ p: f.price, q: f.qty })));
    const realized = r.fills.reduce((a, f) => a + (f.realized || 0), 0);
    if (positions.get(code)) { positions.get(code).plan.stopped = true; dirty.pos.set(code, positions.get(code)); }
    if (first) event('stop', code, { stop: sp, price: q.price, qty, type, limit: price, session: ses.name });
    if (s.qty) notify(`손절: ${pos.name || code} ${s.qty}주 평균 ${Math.round(s.avg).toLocaleString('ko-KR')}원 (손절가 ${(sp || 0).toLocaleString('ko-KR')}원, 손익 ${Math.round(realized).toLocaleString('ko-KR')}원)`);
    if (s.qty < qty) notify(`손절 지정가 대기(${ses.label}): ${pos.name || code} ${qty - s.qty}주 ${price ? price.toLocaleString('ko-KR') + '원' : ''} — ${Math.round(STOP_RETRY_MS / 1000)}초 안에 안 팔리면 다시 냅니다`, 'stopwait|' + code);
    snap('fill', code, q, r.order.id);
    return true;
  }
  /* 익절(트레일링, 2026-11-13): 주문을 미리 걸지 않고 감시 — 익절가 도달 후 고점 대비 trail% 내리면 그 단계 수량을 매도 */
  async function syncTp(code, q) {
    const pos = positions.get(code), tps = openFor(code, o => o.side === 'sell' && isTp(o));
    if (!pos || !pos.plan || pos.plan.stopped || !(pos.plan.steps || []).length) { for (const o of tps) cancelOrder(o, 'no_plan'); return; }
    const prevHi = pos.highSeen, newHigh = q.high > 0 && prevHi != null && q.high > prevHi ? q.high : 0;
    if (q.high > 0) pos.highSeen = prevHi == null ? q.high : Math.max(prevHi, q.high);
    for (const o of tps) if (o.note !== 'trail') cancelOrder(o, 'to_trail');                  // 예전 방식(미리 걸어 둔 지정가) 익절 주문 정리
    const ses = SES.sessionOf(kst().min, q.info);
    if (kst().min < 540) return;   // 2026-11-30: NXT 프리마켓(~09:00)에는 익절도 하지 않음(손절과 같은 규칙) — 09:00 정규장부터 판단
    if (!ses.open) return;
    const trail0 = pos.plan.trail > 0 ? pos.plan.trail : TRAIL_PCT;
    const avail = pos.qty - remainOf(openFor(code, o => o.side === 'sell' && !isTp(o)));
    const want = allocSteps(pos.plan.steps, avail);
    let changed = false;
    for (const st of pos.plan.steps.slice().sort((a, b) => a.n - b.n)) {
      const w = want[st.n] || 0;
      if (w <= 0) continue;
      const trail = st.t === 0 ? 0 : st.runner ? RT.swingWidth((Math.max(st.peak || 0, q.price || 0, newHigh || 0) / pos.avg - 1) * 100) : trail0;   // 러너는 고점수익에 따라 −5/−4/−3%
      const u = TR.trailUpdate(st, q.price, newHigh, trail);
      if (u.changed) changed = true;
      if (u.armedNow) { event('tp_arm', code, { step: st.n, price: q.price, tp: st.p, trail }); notify(`${st.runner ? '러너' : `익절 ${st.n}단계`} 감시 시작: ${pos.name || code} ${st.p.toLocaleString('ko-KR')}원 도달 — 고점 대비 -${trail}%에서 매도`, `tparm|${code}|${st.n}`); }
      if (!u.fire) continue;
      const my = openFor(code, o => o.side === 'sell' && o.reason === 'tp' + st.n);
      if (my.length) { if (my.some(o => now() - o.createdAt < STOP_RETRY_MS)) continue; for (const o of my) cancelOrder(o, 'tp_retry'); }
      if (q.vi) { notify(`익절 조건이지만 VI 발동 중이라 대기합니다: ${pos.name || code}`, 'vi|' + code); continue; }
      const type = ses.market ? 'market' : 'limit', price = ses.market ? null : SES.stopLimitPrice(q, STOP_TICKS, E.tickOf, E.floorTick);
      const r = await createOrder({ code, name: pos.name, side: 'sell', type, price, qty: w, reason: 'tp' + st.n, q, ref: st.p, venue: route(ses), note: 'trail', sid: planSid(pos) });
      if (!r.ok) { notify(`익절 ${st.n}단계 매도 실패(${r.error}) — 다음 주기에 다시 시도: ${pos.name || code}`, `tpfail|${code}|${st.n}`); continue; }
      const s = E.summarize(r.fills.map(f => ({ p: f.price, q: f.qty }))), pl = r.fills.reduce((a, f) => a + (f.realized || 0), 0);
      if (!my.length) event('tp', code, { step: st.n, qty: s.qty, price: s.avg || price, peak: st.peak, trail, type });
      if (s.qty) notify(`익절 ${st.n}단계(트레일링): ${pos.name || code} ${s.qty}주 평균 ${Math.round(s.avg).toLocaleString('ko-KR')}원 · 고점 ${Math.round(st.peak).toLocaleString('ko-KR')}원 (손익 ${Math.round(pl).toLocaleString('ko-KR')}원)`);
      if (s.qty < w) notify(`익절 지정가 대기(${ses.label}): ${pos.name || code} ${w - s.qty}주 — ${Math.round(STOP_RETRY_MS / 1000)}초 안에 안 팔리면 다시 냅니다`, `tpwait|${code}|${st.n}`);
      snap('fill', code, q, r.order.id);
    }
    const cur = positions.get(code); if (changed && cur) dirty.pos.set(code, cur);
    reopen.delete(code);
  }
  /* 소멸: 지난 날짜 주문 · 20:00 이 지난 오늘 주문 · 15:30 이 지난 KRX 정규장 주문(KRX 는 애프터마켓으로 이어지지 않음) */
  function expireOld() {
    const t = kst(), day0 = Date.parse(t.day + 'T00:00:00+09:00');
    let n = 0;
    for (const o of orders.values()) {
      if (!isOpen(o)) continue;
      const dead = o.createdAt < day0 || t.min >= SES.expiryOf(o.venue || 'KRX', kstOf(o.createdAt).min);
      if (dead) { cancelOrder(o, 'expired'); n++; if (isTp(o)) reopen.add(o.code); }
    }
    return n;
  }

  /* ── 조회 ── */
  /* 전략 표시용: 포지션 계획에 적힌 전략 → 없으면 그 계획을 만든 매수 주문의 출처 */
  const planSid = p => (p && p.plan && (p.plan.sid || sidOfOrigin((orders.get(p.plan.orderId) || {}).origin))) || null;
  const orderSid = o => (o && (sidOfOrigin(o.origin) || o.sid || (o.side === 'sell' && (o.reason === 'stop' || isTp(o)) ? planSid(positions.get(o.code)) : null))) || null;
  const pubOrder = o => ({ id: o.id, ts: o.createdAt, code: o.code, name: o.name, side: o.side, type: o.type, price: o.price, qty: o.qty, filled: o.filled, avg: o.filled ? o.avg : null, status: o.status, queueAhead: o.queueAhead, reason: o.reason, note: o.note, venue: o.venue || null, origin: o.origin || null, sid: orderSid(o) });
  const pubFill = f => ({ sid: orderSid(orders.get(f.orderId)), id: f.id, ts: f.ts, orderId: f.orderId, code: f.code, side: f.side, price: f.price, qty: f.qty, amount: f.amount, fee: f.fee, realized: f.realized, reason: f.reason });
  const pubPos = p => ({ sid: planSid(p), code: p.code, name: p.name, qty: p.qty, avg: p.avg, openedAt: p.openedAt || null, plan: p.plan, stop: stopOf(p), last: (lastPx.get(p.code) || {}).price || null, dayHigh: p.highSeen || null, dayLow: p.lowSeen || null,
    avail: p.qty - remainOf(openFor(p.code, o => o.side === 'sell' && !isTp(o))) });
  /* ── 가상 계좌(2026-12-13, 고도화 1단계): 원금(표시용, 주문 한도 아님)이 있을 때만. 예수금 = 원금 + Σ매도(금액−수수료) − Σ매수(금액+수수료)
     어제까지 체결 합계는 DB에서 10분마다 다시 읽고(수수료 재계산 반영), 오늘 체결은 메모리에서 더함 ── */
  let ledger = null;
  const netOf = (side, amount, fee) => side === 'buy' ? -(amount + fee) : (amount - fee);
  async function account(since) {
    if (!(deps.capital > 0)) return null;
    const day = kst().day;
    if (!ledger || ledger.day !== day || now() - ledger.at > 600000) {
      try {
        const rows = await deps.sbGet(`${TB.fills}?select=side,amount,fee&ts=lt.${encodeURIComponent(new Date(since).toISOString())}&limit=50000`);
        ledger = { day, at: now(), net: rows.reduce((a, r) => a + netOf(r.side, +r.amount || 0, +r.fee || 0), 0), n: rows.length };
      } catch (e) { if (!ledger) return null; }
    }
    const todayNet = fills.filter(f => f.ts >= since).reduce((a, f) => a + netOf(f.side, f.amount, f.fee || 0), 0);
    const cash = deps.capital + ledger.net + todayNet;
    let reserved = 0;   // 미체결 매수(남은 수량 × 주문가, 시장가는 기준가) + 매수 수수료
    for (const o of orders.values()) if (isOpen(o) && o.side === 'buy') reserved += (o.price || o.refPrice || o.avg || 0) * (o.qty - o.filled) * (1 + fees.buy / 100);
    return { capital: deps.capital, cash: Math.round(cash), orderable: Math.round(cash - reserved), reserved: Math.round(reserved), fees: { buy: fees.buy, sell: fees.sell } };
  }
  async function state() {
    if (!(await init())) return bad(503, missing ? `${PFX} tables missing` : `${PFX} store unavailable`);
    const since = Date.parse(dayStartIso());
    const list = [...orders.values()].filter(o => isOpen(o) || o.createdAt >= since).sort((a, b) => b.createdAt - a.createdAt).slice(0, 80);
    const todayFills = fills.filter(f => f.ts >= since);
    const reason = await closedReason(null);
    return {
      ok: true, now: now(), market: { open: !reason, reason },
      engine: { lastTick: hb.lastTick || null, running: !!timer, enabled: !!deps.enabled() },
      positions: [...positions.values()].map(pubPos),
      orders: list.map(pubOrder), fills: todayFills.slice(0, 80).map(pubFill),
      dayBuyKrw: Math.round(dayBuyKrw()), realizedToday: Math.round(todayFills.reduce((a, f) => a + (f.realized || 0), 0)),
      limits: deps.limits || null,
      ...(deps.capital > 0 ? { account: await account(since) } : {}),
    };
  }

  /* ── 성과 리포트(5단계): 기간 'YYYY-MM-DD'(KST, 포함) ── */
  async function report(from, to) {
    if (!(await init())) return bad(503, missing ? `${PFX} tables missing` : `${PFX} store unavailable`);
    const D = /^\d{4}-\d{2}-\d{2}$/;
    if ((from && !D.test(from)) || (to && !D.test(to))) return bad(400, 'bad date');
    const iso = (d, end) => encodeURIComponent(new Date(Date.parse(d + 'T00:00:00+09:00') + (end ? 86400e3 : 0)).toISOString());
    const kFrom = from ? new Date(Date.parse(from) - 10 * 86400e3).toISOString().slice(0, 10) : null;
    try {
      const [fl, od, kp, rj] = await Promise.all([
        deps.sbGet(`${TB.fills}?select=*&order=ts.asc&limit=20000`),
        deps.sbGet(`${TB.orders}?select=*&order=created_at.desc&limit=5000`),
        deps.sbGet(`market_daily?select=trade_date,index_close&market=eq.KOSPI${kFrom ? '&trade_date=gte.' + kFrom : ''}${to ? '&trade_date=lte.' + to : ''}&order=trade_date.asc&limit=2000`).catch(() => []),
        deps.sbGet(`trade_audit?select=ts,detail&event=eq.paper_reject${from ? '&ts=gte.' + iso(from) : ''}${to ? '&ts=lt.' + iso(to, true) : ''}&order=ts.desc&limit=200`).catch(() => []),
      ]);
      const pos = [];
      for (const p of positions.values()) {
        let last = (lastPx.get(p.code) || {}).price || null;
        if (!last) { try { last = (await deps.getQuote(p.code)).price || null; } catch (_) {} }
        pos.push({ code: p.code, name: p.name, qty: p.qty, avg: p.avg, last });
      }
      const rejects = rj.map(r => ({ ts: Date.parse(r.ts), error: r.detail && r.detail.error, code: r.detail && r.detail.code, side: r.detail && r.detail.side, qty: r.detail && r.detail.qty, price: r.detail && r.detail.price }));
      return computeReport({ fills: fl.map(fromFill), orders: od.map(fromOrder), positions: pos, kospi: kp, rejects, from, to });
    } catch (e) { console.warn('[paper] 리포트 실패:', e.message); return bad(502, '리포트를 만들지 못했습니다'); }
  }

  /* 종목 하나 점검: 시세 → 체결 판단 → 손절 → 익절(트레일링) → 호가 스냅. 5초 루프와 틱 깨우기(kick)가 같은 코드를 씀 */
  async function checkCode(code, t, fresh) {
    let q; try { q = await deps.getQuote(code, fresh); } catch (e) { QW.fail(code, e); return; }
    QW.ok(code);
    if (await closedReason(q)) return;
    lastPx.set(code, { price: q.price, ts: now() });
    await lock(async () => {
      // 시세 출처(KRX·NXT·통합)가 바뀌면 누적 거래량·고저가 기준이 달라지므로 재시작처럼 기준을 새로 잡음(그 사이 체결은 인정 안 함 = 보수적)
      const src = (q.mkt || 'J') + (q.mktFallback ? '*' : ''), prevSrc = srcOf.get(code);
      srcOf.set(code, src);
      if (prevSrc && prevSrc !== src) {
        for (const o of openFor(code)) { o.lastVol = null; o.lowSeen = null; o.highSeen = null; }
        const ps = positions.get(code); if (ps) ps.lowSeen = null;
      }
      const shared = E.cloneBook(q); let any = false;
      for (const o of openFor(code).sort((a, b) => a.createdAt - b.createdAt)) {
        const before = o.queueAhead, list = E.restFill(o, q, shared);
        if (list.length) {
          const f = applyFills(o, list); any = true;
          if (isTp(o)) {
            const n = f.reduce((a, x) => a + x.qty, 0), pl = f.reduce((a, x) => a + (x.realized || 0), 0);
            event('tp', code, { step: +o.reason.slice(2), qty: n, price: o.price, realized: pl });
            notify(`익절 ${o.reason.slice(2)}단계: ${o.name || code} ${n}주 ${o.price.toLocaleString('ko-KR')}원 (손익 ${Math.round(pl).toLocaleString('ko-KR')}원)`);
          } else if (o.reason === 'stop') {
            const n = f.reduce((a, x) => a + x.qty, 0), pl = f.reduce((a, x) => a + (x.realized || 0), 0);
            event('stop_fill', code, { qty: n, price: o.price, realized: pl });
            notify(`손절 체결: ${o.name || code} ${n}주 ${o.price.toLocaleString('ko-KR')}원 (손익 ${Math.round(pl).toLocaleString('ko-KR')}원)`);
          } else if (MANUAL_ALERT && o.reason === 'manual' && (!o.origin || /^watch:/.test(o.origin))) manualFillAlert(o, f);   // 감시 매수(watch:) 체결도 같은 알림
        } else if (o.queueAhead !== before) dirty.orders.set(o.id, o);   // 대기 큐 위치가 줄었을 때만 저장(재시작 복구용)
      }
      const stopped = await stopCheck(code, q);
      if (!stopped) await syncTp(code, q);
      await flush();
      if (any) snap('fill', code, q);
    });
    for (const [kind, at] of SLOTS) {
      const key = `${t.day}|${kind}|${code}`;
      if (t.min >= at && t.min < at + SNAP_WINDOW && !snapDone.has(key) && (positions.has(code) || openFor(code).length)) {
        if (await snap(kind, code, q)) snapDone.add(key);
      }
    }
  }
  /* ── 체결 틱으로 깨우기(2026-11-13): 판정은 checkCode 가 REST 시세로 기존과 똑같이 함. 여기서는 언제 깨울 수 있는지만 지킴 ── */
  const KICK_MIN_MS = 2000, kickAt = new Map(), kicking = new Set();
  function watchLines(code) {
    const pos = positions.get(code);
    if (!pos || !pos.plan) return null;
    return { stop: stopOf(pos), stopped: !!pos.plan.stopped, trail: pos.plan.trail > 0 ? pos.plan.trail : TRAIL_PCT,
      steps: (pos.plan.steps || []).filter(st => !st.fired && (st.q || 0) - (st.sold || 0) > 0).map(st => ({ p: st.p, armed: !!st.armed, peak: st.peak || null, ...(st.t === 0 ? { t: 0 } : {}) })) };
  }
  async function kick(code) {
    const t0 = now();
    if (ticking || !deps.enabled() || !hb.open || !hb.lastTick || t0 - hb.lastTick > Math.max(12000, loopMs * 2 + 2000)) return false;   // 감시 루프가 장중 정상 동작 중일 때만(루프 간격의 2배 + 2초 안)
    if (!positions.has(code) || kicking.has(code) || t0 - (kickAt.get(code) || 0) < KICK_MIN_MS) return false;
    const t = kst(); if (!inSession(t)) return false;
    kickAt.set(code, t0); kicking.add(code);
    try { await checkCode(code, t, true); return true; }
    catch (e) { console.warn('[paper] 틱 점검 오류:', e.message); return false; }
    finally { kicking.delete(code); }
  }
  /* ── 장중 루프: 체결 판단 → 손절 → 익절 주문 맞추기 → 호가 스냅 ── */
  async function tick() {
    if (ticking || !deps.enabled()) return;
    if (deps.authority && !deps.authority()) return;   // 주문 권한이 다른 인스턴스에 있으면(배포 중복 구간) 손절·체결 처리를 하지 않음
    ticking = true;
    try {
      if (!(await init())) return;
      const t = kst();
      await lock(async () => { if (expireOld() || dirty.orders.size || dirty.fills.size || dirty.pos.size) await flush(); });
      if (lastPurge !== t.day && SNAPS) {
        lastPurge = t.day;
        const cut = new Date(now() - KEEP_DAYS * 86400e3).toISOString();
        W(`${TB.snaps}?ts=lt.${encodeURIComponent(cut)}`, 'DELETE').catch(e => console.warn('[paper] 오래된 스냅 삭제 실패:', e.message));
      }
      if (hb.day !== t.day) { hb.day = t.day; hb.open = false; hb.close = false; for (const p of positions.values()) p.lowSeen = null; }   // 저가는 날마다 새로
      if (!inSession(t)) {
        if (t.min >= T.END && hb.open && !hb.close) {                             // 20:00 마감 요약(그날 감시를 했을 때만)
          hb.close = true;
          const since = Date.parse(dayStartIso()), fl = fills.filter(f => f.ts >= since);
          notify(`${LBL} 장 마감: 오늘 체결 ${fl.length}건 · 실현손익 ${Math.round(fl.reduce((a, f) => a + (f.realized || 0), 0)).toLocaleString('ko-KR')}원 · 보유 ${positions.size}종목`);
        }
        return;
      }
      if (deps.isOpenDay) { let od = null; try { od = await deps.isOpenDay(t.day); } catch (_) {} if (od === false) { hb.closedDay = t.day; return; } }
      hb.lastTick = now();
      const planned = [...positions.values()].filter(p => p.plan && !p.plan.stopped);
      if (!hb.open) { hb.open = true; if (planned.length) notify(`${LBL} 자동 매도 감시 시작 — 보유 ${planned.length}종목`); }
      const codes = new Set([...heldCodes()]);
      for (const o of orders.values()) if (isOpen(o)) codes.add(o.code);
      /* 2026-12-23 Render 대역폭 절약: 15:30 이후(NXT 애프터마켓)는 afterSweepMs(기본 0 = 끔) 간격으로만 전 종목 점검. 손절·익절선에 닿는 틱은 kick 으로 바로 점검
         (한 바퀴를 여러 주기로 나눠 도는 중에는 쉬지 않고 이어서 돈다 — 한 바퀴를 마쳤을 때만 lastSweep 기록) */
      if (AFTER_SWEEP_MS > 0 && t.min >= T.KRX_CLOSE && hb.sweptAt && now() - (hb.lastSweep || 0) < AFTER_SWEEP_MS) return;
      const list = [...codes], sweep0 = now();
      let fullPass = !list.length;   // 이 주기에 모든 종목을 한 바퀴 다 돌았나(시작 위치에서 한 바퀴 돌아 제자리로 오면 true)
      const startPos = sweepPos;
      for (let i = 0; i < list.length; i++) {
        const idx = (startPos + i) % list.length, code = list[idx];
        if (!kicking.has(code)) await checkCode(code, t);   // 틱으로 깨운 점검이 도는 종목은 이번 주기에서 건너뜀
        sweepPos = idx + 1; const wrapped = sweepPos >= list.length; if (wrapped) sweepPos = 0;
        hb.lastTick = now();   // 종목 하나를 마칠 때마다 진행 시각 갱신 — 오래 걸리는 한 바퀴를 '멈춤'으로 오해하지 않게
        if (wrapped) fullPass = true;
        if (i < list.length - 1 && TICK_BUDGET_MS > 0 && now() - sweep0 >= TICK_BUDGET_MS) break;   // 시간 예산 초과 → 나머지는 다음 주기에 이어서
      }
      if (fullPass) {
        hb.lastSweep = now();
        if (!hb.sweptAt) hb.sweptAt = now();   // 재시작 뒤 첫 한 바퀴(손절 점검)를 마쳤다 → 이제야 자동매매가 새 주문을 낼 수 있다
        if (hb.restartPending) { hb.restartPending = false; notify(`relay 재시작 — ${LBL} 보유 ${planned.length}종목 손절 점검을 먼저 마치고 자동 매도 감시를 다시 시작했습니다`); }
      }
    } catch (e) { console.warn('[paper] 루프 오류:', e.message); }
    finally { ticking = false; }
  }
  let timer = null;
  let loopMs = 5000;
  function start(ms = 5000) { if (timer) return; loopMs = ms; timer = setInterval(() => { tick(); }, ms); if (timer.unref) timer.unref(); }
  function stop() { if (timer) clearInterval(timer); timer = null; }
  /* 외부 감시(/health/engine)용: 감시 루프가 마지막으로 돈 시각 등 */
  function health() { const t = kst(); return { enabled: !!deps.enabled(), lastTick: hb.lastTick || 0, running: !!timer, inSession: inSession(t), closedToday: hb.closedDay === t.day, missing: !!missing, swept: !deps.enabled() || !inSession(t) || hb.closedDay === t.day || hb.sweptAt > 0 || (!!missing && !positions.size) }; }
  /* 주문 권한을 새로 얻었을 때(배포로 인스턴스가 바뀜): 그 사이 다른 인스턴스가 바꾼 기록을 다시 읽도록 */
  function reload() { loaded = false; hb.sweptAt = 0; ledger = null; sweepPos = 0; }

  return { health, reload, setPreHold: fn => { preHold = typeof fn === 'function' ? fn : null; }, place, cancel, modify, editPlan, state, report, tick, start, stop, init, watchLines, kick, heldCodes: () => { const s = heldCodes(); for (const o of orders.values()) if (isOpen(o)) s.add(o.code); return s; }, _orders: orders, _positions: positions, _dirty: dirty };
}

module.exports = { createPaper, allocSteps };
