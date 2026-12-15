'use strict';
/* 가상매매 감시 매수(2026-12-15, 고도화 4-4 · 1단계 서버): "이 가격을 넘으면(돌파)·내려오면(눌림) 사 줘"를 서버가 대신 지켜봄.
   - 저장: auto_config 'paper_cond' = { items: [...], ext: ['YYYY-MM-DD' 휴장으로 늘린 날], at } — 새 표를 만들지 않음. 감시 중 최대 20개, 끝난 것은 최근 30개만 보관
   - 발동: 기존 가상 주문 길(paper.place)을 그대로 씀 → 긴급정지·1회/1일 한도·보유 종목 수·VI·거래정지·상하한가가 모두 그대로 적용
   - 주문: 지정가 = 조건가 × (1 + 1%) 를 호가 단위로 내림(상한가 넘지 않게). 급등 보호: 돌파 감시에서 현재가가 조건가 × (1 + 1%) 를 넘었으면 사지 않고 '보호로 건너뜀'
   - 한 번만: 주문 전에 'firing' 을 먼저 저장하고, 재시작 때 'firing' 이 남아 있으면 오늘 주문 중 출처 watch:<id> 를 찾아 맞추기만 함(다시 주문하지 않음)
   - 유효기간: 5거래일(평일, 감시 시간 안에 시작). 평일인데 휴장이면 그날만큼 하루씩 늘림
   - 감시 시간: 정규장 09:05~15:20(KST), 주문 권한을 가진 인스턴스에서만(배포 중 겹침 방지)
   - 알림(텔레그램): 등록·발동(주문)·보호로 건너뜀·보류(한도·긴급정지)·만료·확인 불가. 체결 알림은 paper.js 의 직접 주문 체결 알림이 watch: 출처도 보냄 */
const MAX = 20, KEEP_DONE = 30;
const CODE = /^[0-9A-Z]{6}$/;
const ACTIVE = new Set(['watching', 'firing']);
const DONE_TXT = { ordered: '주문 냄', filled: '체결', partial: '일부 체결', unfilled: '미체결 종료', skipped: '보호로 건너뜀', expired: '만료', cancelled: '취소', failed: '실패' };

function createCond(deps) {
  const now = deps.now || Date.now;
  const E = deps.engine || require('./paper-engine');
  const key = deps.key || 'paper_cond';
  const LIMIT_PCT = deps.limitPct == null ? 1 : deps.limitPct;     // 지정가 = 조건가 + 1%
  const GUARD_PCT = deps.guardPct == null ? 1 : deps.guardPct;     // 급등 보호 1%
  const DAYS = deps.days == null ? 5 : deps.days;                  // 5거래일
  const WIN = deps.window || [9 * 60 + 5, 15 * 60 + 20];           // 09:05 ~ 15:20(끝 분 포함 안 함)
  const HOLD_MS = deps.holdMs == null ? 60000 : deps.holdMs;       // 보류 뒤 다시 해 보기까지
  const RELOAD_MS = 30000;
  let S = null, loadedAt = 0, timer = null, busy = false, reconciled = false;
  const held = new Map();   // id -> 다음 시도 가능 시각(보류 중)
  const warned = new Map(); // 같은 알림 반복 방지 key -> 시각

  const kst = (t = now()) => { const d = new Date(t + 9 * 3600e3); return { day: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes(), dow: d.getUTCDay() }; };
  const won = v => Math.round(v).toLocaleString('ko-KR');
  const nm = it => it.name || it.code;
  const dirTxt = d => (d === 'up' ? '이상(돌파)' : '이하(눌림)');
  function notify(text, k) {
    if (k) { const t = warned.get(k); if (t && now() - t < 6 * 3600e3) return; warned.set(k, now()); }
    try { deps.alert && deps.alert(`[감시 매수] ${text}`, '가상매매'); } catch (_) {}
  }
  /* 평일 더하기: day 부터 n번째 평일(day 가 평일이면 day 가 1번째) */
  function nthWeekday(day, n) {
    let d = new Date(day + 'T00:00:00Z'), c = 0;
    for (let i = 0; i < 40; i++) {
      const w = d.getUTCDay();
      if (w !== 0 && w !== 6 && ++c >= n) return d.toISOString().slice(0, 10);
      d = new Date(d.getTime() + 864e5);
    }
    return d.toISOString().slice(0, 10);
  }
  /* 감시 첫날: 평일 15:20 전에 걸면 오늘, 아니면 다음 평일 */
  function firstDay(t = now()) {
    const k = kst(t);
    if (k.dow !== 0 && k.dow !== 6 && k.min < WIN[1]) return k.day;
    return nthWeekday(new Date(Date.parse(k.day + 'T00:00:00Z') + 864e5).toISOString().slice(0, 10), 1);
  }

  async function load(force) {
    if (S && !force && now() - loadedAt < RELOAD_MS) return S;
    const r = await deps.sbGet(`auto_config?select=value,updated_at&key=eq.${key}&limit=1`);
    const v = (r && r[0] && r[0].value) || {};
    S = { items: Array.isArray(v.items) ? v.items.filter(x => x && x.id && CODE.test(x.code)) : [], ext: Array.isArray(v.ext) ? v.ext.slice(-20) : [], at: v.at || null };
    loadedAt = now();
    return S;
  }
  async function save() {
    const act = S.items.filter(x => ACTIVE.has(x.status)), done = S.items.filter(x => !ACTIVE.has(x.status)).sort((a, b) => (b.endedAt || 0) - (a.endedAt || 0)).slice(0, KEEP_DONE);
    S.items = [...act, ...done]; S.at = now();
    await deps.sbWrite('auto_config?on_conflict=key', 'POST', [{ key, value: S, updated_at: new Date(S.at).toISOString() }]);
    loadedAt = now();
  }
  const pub = it => ({ ...it, statusText: it.status === 'watching' ? '감시 중' : it.status === 'firing' ? '주문 중' : DONE_TXT[it.status] || it.status,
    limitPrice: limitOf(it, null) });
  function limitOf(it, q) {
    let p = E.floorTick(it.trig * (1 + LIMIT_PCT / 100));
    if (q && q.upper > 0 && p > q.upper) p = q.upper;
    return p;
  }

  async function get() {
    if (!deps.sbGet) return { ok: false, status: 503, error: 'cond unavailable' };
    try { await load(); } catch (e) { return { ok: false, status: 502, error: '감시 목록을 읽지 못했습니다' }; }
    const items = S.items.map(pub);
    return { ok: true, items, max: MAX, active: items.filter(x => ACTIVE.has(x.status)).length, rule: { limitPct: LIMIT_PCT, guardPct: GUARD_PCT, days: DAYS, window: WIN.map(m => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`) } };
  }

  function cleanPlan(p) {
    if (!p || typeof p !== 'object' || Array.isArray(p)) return null;
    try { const s = JSON.stringify(p); return s.length <= 3000 ? JSON.parse(s) : null; } catch (_) { return null; }
  }
  async function add(body) {
    if (!deps.sbGet || !deps.sbWrite) return { ok: false, status: 503, error: 'cond unavailable' };
    const code = String(body.code || '').trim().toUpperCase(), dir = body.dir, qty = Number(body.qty);
    let trig = Number(body.trig);
    if (!CODE.test(code)) return { ok: false, status: 400, error: '종목 코드가 맞지 않습니다' };
    if (dir !== 'up' && dir !== 'down') return { ok: false, status: 400, error: '조건(이상·이하)을 고르세요' };
    if (!Number.isFinite(trig) || trig <= 0 || trig > 1e8) return { ok: false, status: 400, error: '조건 가격이 맞지 않습니다' };
    trig = E.floorTick(trig);
    if (!Number.isInteger(qty) || qty < 1 || qty > 1e7) return { ok: false, status: 400, error: '수량이 맞지 않습니다' };
    if (deps.checkLimits) { const lim = deps.checkLimits({ mode: 'VIRTUAL', orderKrw: limitOf({ trig }, null) * qty, dayKrw: 0, positions: 0, isNewPosition: false }); if (!lim.ok) return { ok: false, status: 400, error: lim.error }; }
    try { await load(true); } catch (e) { return { ok: false, status: 502, error: '감시 목록을 읽지 못했습니다' }; }
    const act = S.items.filter(x => ACTIVE.has(x.status));
    if (act.some(x => x.code === code)) return { ok: false, status: 409, error: '이 종목은 이미 감시 중입니다 — 기존 감시를 취소하고 다시 거세요' };
    if (act.length >= MAX) return { ok: false, status: 409, error: `감시 매수는 최대 ${MAX}개까지입니다` };
    const t = now(), d0 = firstDay(t);
    const it = { id: (t.toString(36) + Math.random().toString(36).slice(2, 8)).slice(0, 16), code, name: String(body.name || '').slice(0, 40) || null, dir, trig, qty,
      plan: cleanPlan(body.plan), createdAt: t, startDay: d0, expiresDay: nthWeekday(d0, DAYS), status: 'watching', note: null };
    S.items.unshift(it);
    try { await save(); } catch (e) { S = null; return { ok: false, status: 502, error: '감시를 저장하지 못했습니다' }; }
    notify(`등록: ${nm(it)} ${won(trig)}원 ${dirTxt(dir)} ${qty}주 · 지정가 ${won(limitOf(it))}원까지 · ${it.expiresDay}까지`);
    return { ok: true, item: pub(it) };
  }
  async function cancel(id) {
    if (!deps.sbGet || !deps.sbWrite) return { ok: false, status: 503, error: 'cond unavailable' };
    try { await load(true); } catch (e) { return { ok: false, status: 502, error: '감시 목록을 읽지 못했습니다' }; }
    const it = S.items.find(x => x.id === String(id || ''));
    if (!it) return { ok: false, status: 404, error: '감시를 찾을 수 없습니다' };
    if (it.status === 'firing') return { ok: false, status: 409, error: '지금 주문을 내는 중입니다 — 잠시 뒤 주문 목록에서 취소하세요' };
    if (it.status !== 'watching') return { ok: false, status: 409, error: '이미 끝난 감시입니다' };
    it.status = 'cancelled'; it.endedAt = now(); it.note = '직접 취소';
    try { await save(); } catch (e) { S = null; return { ok: false, status: 502, error: '저장하지 못했습니다' }; }
    held.delete(it.id);
    return { ok: true, item: pub(it) };
  }

  function end(it, status, note) { it.status = status; it.endedAt = now(); it.note = note || it.note || null; }
  const orderOf = id => (deps.orderOf ? deps.orderOf(id) : null);
  /* 재시작 맞추기: firing 이 남아 있으면 오늘 주문에서 watch:<id> 를 찾음. 못 찾으면 다시 사지 않고 실패로 끝냄 */
  async function reconcile() {
    let ch = false;
    const firing = S.items.filter(x => x.status === 'firing');
    if (!firing.length) return false;
    let st = null;
    try { st = deps.paperState ? await deps.paperState() : null; } catch (_) {}
    if (!st || !st.ok) return null;   // 가상 장부를 아직 못 읽음 → 다음 감시 때 다시 맞춤(그동안 아무것도 사지 않음)
    const list = st.orders || [];
    for (const it of firing) {
      const o = list.find(x => x.origin === 'watch:' + it.id);
      if (o) { it.status = 'ordered'; it.orderId = o.id; it.endedAt = it.firedAt || now(); ch = true; }
      else { end(it, 'failed', '재시작 중 주문 여부를 확인하지 못해 다시 사지 않음'); ch = true; notify(`확인 불가: ${nm(it)} — 서버 재시작 중이라 주문이 나갔는지 확인하지 못했습니다. 두 번 사지 않도록 감시를 끝냈어요. 주문 목록을 확인하고 필요하면 다시 거세요.`); }
    }
    return ch;
  }
  /* 주문 낸 뒤 결과 반영(체결·미체결 종료) */
  function trackOrders() {
    let ch = false;
    for (const it of S.items) {
      if (!['ordered', 'partial'].includes(it.status) || !it.orderId) continue;
      const o = orderOf(it.orderId); if (!o) continue;
      const st = o.filled >= o.qty ? 'filled' : (['open', 'partial'].includes(o.status) ? (o.filled > 0 ? 'partial' : 'ordered') : (o.filled > 0 ? 'partial' : 'unfilled'));
      const fin = !['open', 'partial'].includes(o.status);
      if (st !== it.status || (fin && !it.final)) { it.status = st; it.filled = o.filled; if (fin) it.final = true; ch = true; }
    }
    return ch;
  }
  /* 평일 휴장: 감시 중인 것의 만료일을 하루(평일)씩 늘림 */
  async function holidayExtend(day) {
    if (S.ext.includes(day)) return false;
    S.ext.push(day); S.ext = S.ext.slice(-20);
    for (const it of S.items) if (it.status === 'watching' && it.expiresDay >= day) it.expiresDay = nthWeekday(new Date(Date.parse(it.expiresDay + 'T00:00:00Z') + 864e5).toISOString().slice(0, 10), 1);
    return true;
  }

  async function fire(it, q) {
    const price = limitOf(it, q);
    it.status = 'firing'; it.firedAt = now(); it.firedPx = q.price;
    try { await save(); } catch (e) { it.status = 'watching'; delete it.firedAt; delete it.firedPx; return false; }   // 저장 못 하면 주문하지 않음(두 번 사기 방지)
    let r;
    try { r = await deps.place({ code: it.code, name: it.name, side: 'buy', type: 'limit', price, qty: it.qty, plan: it.plan, origin: 'watch:' + it.id, cid: ('w' + it.id).slice(0, 40).padEnd(8, '0') }); }
    catch (e) { r = { ok: false, status: 500, error: String((e && e.message) || e).slice(0, 120) }; }
    if (r && r.ok) {
      it.status = 'ordered'; it.orderId = r.order.id; it.endedAt = now(); it.price = price; it.note = null;
      const f = r.order.filled || 0;
      if (f >= it.qty) { it.status = 'filled'; it.filled = f; it.final = true; } else if (f > 0) { it.status = 'partial'; it.filled = f; }
      notify(`발동: ${nm(it)} 현재가 ${won(q.price)}원 (조건 ${won(it.trig)}원 ${dirTxt(it.dir)}) → 지정가 ${won(price)}원 ${it.qty}주 매수 주문${f >= it.qty ? ' · 바로 체결' : f > 0 ? ` · ${f}주 체결` : ''}`);
    } else {
      const err = (r && r.error) || '주문 실패';
      // 다시 해 볼 만한 것(긴급정지·한도·시간·VI·시세 오류 등): 감시를 이어가며 잠시 쉬었다가 다시. 알림은 하루 한 번
      it.status = 'watching'; delete it.firedAt; it.note = `보류: ${err}`.slice(0, 120);
      held.set(it.id, now() + HOLD_MS);
      notify(`보류: ${nm(it)} 조건은 맞았지만 주문하지 않았어요 — ${err}. 감시는 계속합니다.`, `hold|${it.id}|${kst().day}|${/한도/.test(err) ? 'lim' : err.slice(0, 20)}`);
    }
    try { await save(); } catch (e) { console.warn('[cond] 저장 실패(주문 뒤):', e && e.message); }
    return true;
  }

  async function tick() {
    if (busy || !deps.sbGet || !deps.sbWrite) return;
    if (deps.enabled && !deps.enabled()) return;
    if (deps.authority && !deps.authority()) return;   // 배포 중 겹친 인스턴스는 지켜보지 않음
    busy = true;
    try {
      await load(!reconciled);
      let ch = false;
      if (!reconciled) { const r = await reconcile(); if (r === null) return; ch = r || ch; reconciled = true; }
      ch = trackOrders() || ch;
      const k = kst();
      // 만료: 만료일이 지났거나, 만료일 당일 감시 시간이 끝남
      for (const it of S.items) if (it.status === 'watching' && (k.day > it.expiresDay || (k.day === it.expiresDay && k.min >= WIN[1]))) {
        end(it, 'expired', `${it.expiresDay}까지 조건이 오지 않음`); ch = true;
        notify(`만료: ${nm(it)} ${won(it.trig)}원 ${dirTxt(it.dir)} — ${it.expiresDay}까지 조건이 오지 않아 끝냈어요.`);
      }
      const inWin = k.dow !== 0 && k.dow !== 6 && k.min >= WIN[0] && k.min < WIN[1];
      if (inWin) {
        const open = deps.isOpenDay ? await deps.isOpenDay(k.day).catch(() => null) : null;
        if (open === false) ch = (await holidayExtend(k.day)) || ch;
        else {
          for (const it of S.items.filter(x => x.status === 'watching' && x.startDay <= k.day)) {
            if ((held.get(it.id) || 0) > now()) continue;
            let q;
            try { q = await deps.getQuote(it.code); } catch (_) { continue; }
            if (!q || !(q.price > 0)) continue;
            it.last = q.price; it.lastAt = now();
            const hit = it.dir === 'up' ? q.price >= it.trig : q.price <= it.trig;
            if (!hit) continue;
            if (it.dir === 'up' && q.price > it.trig * (1 + GUARD_PCT / 100)) {
              end(it, 'skipped', `현재가 ${won(q.price)}원이 조건가보다 ${GUARD_PCT}% 넘게 높아 사지 않음`); ch = true;
              notify(`보호로 건너뜀: ${nm(it)} 현재가 ${won(q.price)}원이 조건 ${won(it.trig)}원보다 ${GUARD_PCT}% 넘게 높아 사지 않았어요(급등 보호).`);
              continue;
            }
            if (deps.pendingAutoBuy) { const pid = await Promise.resolve(deps.pendingAutoBuy(it.code)).catch(() => null); if (pid) { held.set(it.id, now() + HOLD_MS); it.note = '보류: 자동매매 매수 주문이 체결 대기 중'; ch = true; continue; } }
            await fire(it, q);   // fire 가 직접 저장
          }
        }
      }
      if (ch) await save();
    } catch (e) { console.warn('[cond] 감시 중 오류:', e && e.message); }
    finally { busy = false; }
  }
  function start(ms = deps.intervalMs || 10000) { if (timer) return; timer = setInterval(() => { tick(); }, ms); if (timer.unref) timer.unref(); }
  function stop() { if (timer) clearInterval(timer); timer = null; }
  return { get, add, cancel, tick, start, stop, max: MAX, _state: () => S, _nthWeekday: nthWeekday, _firstDay: firstDay };
}

module.exports = { createCond, MAX };
