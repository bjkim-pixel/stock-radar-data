'use strict';
/* 복기용 진단 기록(2026-12-01): 자동매매 선정 회차마다 평가한 종목의 "어디서·왜 탈락했는지"와 그때의 값을 남긴다.
   종목·전략당 하루 1행(auto_diag, PK trade_date+strategy_id+code). 가장 통과에 가까웠던 첫 시점을 보관하고, 통과한 적이 있으면 그 첫 시각·가격도 남긴다.
   근접도: 단계(universe < base < eval < rank < pass) → 같은 단계면 탈락 조건 수가 적을수록 가까움.
   장 마감 뒤 복기 집계(286_review.py)가 이 표와 auto_runs 를 읽어 상승 상위 종목을 왜 놓쳤는지 판정한다. */
const STAGE = { universe: 0, base: 1, eval: 2, rank: 3, pass: 4 };
const rnd = (x, n = 2) => (x == null || !isFinite(x) ? null : Math.round(x * 10 ** n) / 10 ** n);
function closer(a, b) {   // a 가 b 보다 통과에 가까운가
  const sa = STAGE[a.stage] || 0, sb = STAGE[b.stage] || 0;
  if (sa !== sb) return sa > sb;
  return (a.fails || []).length < (b.fails || []).length;
}
function compactV(v) {
  const o = {};
  for (const [k, x] of Object.entries(v || {})) if (x != null && (typeof x !== 'number' || isFinite(x))) o[k] = typeof x === 'number' ? rnd(x, Math.abs(x) >= 1000 ? 0 : 2) : x;
  return o;
}
function createDiag({ sbGet, sbWrite, now = Date.now, flushMs = 20000 } = {}) {
  const rows = new Map(), dirty = new Set(), loaded = new Set();
  let day = null, timer = null;
  async function ensure(date) {
    if (day !== date) { rows.clear(); dirty.clear(); loaded.clear(); day = date; }
    if (loaded.has(date) || !sbGet) { loaded.add(date); return; }
    loaded.add(date);
    try {   // 재시작해도 앞서 기록한 더 가까운 시점을 덮어쓰지 않게 오늘 기록을 먼저 읽음
      for (let off = 0; off < 20000; off += 1000) {
        const part = await sbGet(`auto_diag?select=trade_date,strategy_id,code,name,stage,fails,v,best_at,pass_at,pass_px,n&trade_date=eq.${date}&order=code.asc&limit=1000&offset=${off}`);
        (part || []).forEach(r => { const k = `${r.strategy_id}|${r.code}`; if (!rows.has(k)) rows.set(k, r); });
        if (!part || part.length < 1000) break;
      }
    } catch (_) { /* 표가 없거나 조회 실패: 메모리만으로 진행 */ }
  }
  /* list: [{ code, name, stage, fails:[...], v:{...} }] */
  async function rec(date, sid, list) {
    if (!sid || !Array.isArray(list) || !list.length) return;
    await ensure(date);
    const t = new Date(now()).toISOString();
    for (const x of list) {
      if (!x || !x.code || !STAGE.hasOwnProperty(x.stage)) continue;
      const k = `${sid}|${x.code}`, cur = rows.get(k);
      const nx = { trade_date: date, strategy_id: sid, code: x.code, name: x.name || (cur && cur.name) || null, stage: x.stage, fails: (x.fails || []).slice(0, 8), v: compactV(x.v), best_at: t };
      if (!cur) { rows.set(k, { ...nx, pass_at: x.stage === 'pass' ? t : null, pass_px: x.stage === 'pass' && x.v ? x.v.price || null : null, n: 1 }); dirty.add(k); continue; }
      cur.n = (cur.n || 0) + 1;
      if (x.stage === 'pass' && !cur.pass_at) { cur.pass_at = t; cur.pass_px = (x.v && x.v.price) || null; }
      if (closer(nx, cur)) Object.assign(cur, nx);
      dirty.add(k);
    }
    if (!timer) { timer = setTimeout(() => { timer = null; flush().catch(() => {}); }, flushMs); if (timer.unref) timer.unref(); }
  }
  async function flush() {
    if (!sbWrite || !dirty.size) return 0;
    const ks = [...dirty]; dirty.clear();
    const body = ks.map(k => rows.get(k)).filter(Boolean).map(r => ({ trade_date: r.trade_date, strategy_id: r.strategy_id, code: r.code, name: r.name, stage: r.stage, fails: r.fails, v: r.v, best_at: r.best_at, pass_at: r.pass_at || null, pass_px: r.pass_px || null, n: r.n || 1, updated_at: new Date(now()).toISOString() }));
    try { for (let i = 0; i < body.length; i += 500) await sbWrite('auto_diag?on_conflict=trade_date,strategy_id,code', 'POST', body.slice(i, i + 500)); }
    catch (e) { ks.forEach(k => dirty.add(k)); if (!/42P01|does not exist/.test(String(e && e.message))) console.warn('[diag] 저장 실패:', String(e && e.message).slice(0, 160)); return 0; }
    return body.length;
  }
  return { rec, flush, _rows: rows };
}
module.exports = { createDiag, closer, STAGE };
