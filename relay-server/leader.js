'use strict';
/* 전략 G "주도주 추세"(2026-12-04, 333 일봉 백테스트): 오늘의 종목 네 목록 — 거래대금·상승률·무게/주식수 상위 N, 52주 신고가 — 에 든 종목 중
   상승 추세(종가>20일선>60일선, 52주 최고종가 −10% 이내)인 종목을, 장중 시가 위·30분 전보다 오르고 체결강도가 받쳐 주면 산다. 이미 +15% 오른 종목은 추격하지 않는다. */
const DEF = { ldTopN: 20, ldNearHighPct: 10, ldMaxRise: 15, ldCttr: 110, ldMktFilter: true };
const PREF_RE = /우[A-C]?$|\d우[A-C]?\(|우선주/;
const isPref = name => PREF_RE.test(name || '');
const top = (rows, key, n, f = () => true) => new Map(rows.filter(r => f(r) && r[key] != null && !isNaN(+r[key])).sort((a, b) => +b[key] - +a[key]).slice(0, n).map((r, i) => [r.code, i + 1]));
/* rows = 전일 v_screener 행. 반환: 관찰 목록 [{code,name,sector,tags,minRank,prevClose,gapPct,...}] */
function watchList(rows, o = DEF) {
  const n = o.ldTopN == null ? 20 : +o.ldTopN, nearH = o.ldNearHighPct == null ? 10 : +o.ldNearHighPct;
  const ok = rows.filter(r => !isPref(r.name));
  const A = top(ok, 'trade_amount', n), C = top(ok, 'change_pct', n), W = top(ok, 'weight_per_share', n), N = top(ok, 'trade_amount', n, r => r.is_new_high === true);
  const out = [];
  for (const r of ok) {
    const tags = [], ranks = [];
    if (A.has(r.code)) { tags.push(`거래대금 ${A.get(r.code)}위`); ranks.push(A.get(r.code)); }
    if (C.has(r.code)) { tags.push(`상승률 ${C.get(r.code)}위`); ranks.push(C.get(r.code)); }
    if (W.has(r.code)) { tags.push(`무게/주식수 ${W.get(r.code)}위`); ranks.push(W.get(r.code)); }
    if (N.has(r.code)) { tags.push('52주 신고가'); ranks.push(N.get(r.code)); }
    if (!tags.length) continue;
    const c = +r.close, m20 = +r.ma20, m60 = +r.ma60, gap = r.pct_from_high == null ? null : +r.pct_from_high;
    if (!(c > 0) || !(c > m20) || !(m20 > m60) || gap == null || gap < -nearH - 1e-9) continue;
    out.push({ code: r.code, name: r.name || r.code, sector: r.sector || '', tags, nTags: tags.length, minRank: Math.min(...ranks), prevClose: c, gapPct: gap, amtEok: (+r.trade_amount || 0) / 1e8 });
  }
  return out;
}
/* 장중 판정: cttr undefined = 아직 조회 전 / null = 자료 없음 */
function evaluate(w, q, P = {}, cttr, px30 = null) {
  const o = { ...DEF, ...P }, fails = [], m = { chg: q && q.changePct, cttr: cttr == null ? null : cttr, px30 };
  if (!q || !(q.price > 0)) return { pass: false, fails: ['시세 없음'], m };
  if (q.changePct >= o.ldMaxRise) fails.push(`오늘 이미 +${(+q.changePct).toFixed(1)}% (추격 한도 +${o.ldMaxRise}%)`);
  if (q.open > 0 && !(q.price > q.open)) fails.push(`시가 ${Math.round(q.open).toLocaleString('ko-KR')}원 이하`);
  if (px30 != null && !(q.price > px30)) fails.push(`30분 전(${Math.round(px30).toLocaleString('ko-KR')}원)보다 낮음`);
  if (!fails.length && cttr !== undefined && o.ldCttr > 0) { if (cttr == null) fails.push('체결강도 자료 없음'); else if (cttr < o.ldCttr) fails.push(`체결강도 ${Math.round(cttr)}% (기준 ${o.ldCttr}%)`); }
  return { pass: !fails.length, fails, m };
}
function score(m, w) {
  const parts = { tags: Math.min(24, w.nTags * 8), rank: Math.round((21 - Math.min(20, w.minRank)) * 0.75 * 10) / 10, cttr: m.cttr != null ? Math.min(20, Math.max(0, Math.round((m.cttr - 100) / 2 * 10) / 10)) : 0 };
  return { total: Math.round((40 + parts.tags + parts.rank + parts.cttr) * 10) / 10, parts, ratio: 0 };
}
function reasons(m, w) {
  const f = x => Math.round(x).toLocaleString('ko-KR');
  return [`주도주: ${w.tags.join(' · ')}`, `상승 추세(종가>20일선>60일선) · 52주 최고종가 대비 ${w.gapPct.toFixed(1)}%`,
    `등락 ${m.chg >= 0 ? '+' : ''}${(+m.chg || 0).toFixed(1)}%${m.px30 != null ? ` · 30분 전 ${f(m.px30)}원보다 상승` : ''}${m.cttr != null ? ` · 체결강도 ${Math.round(m.cttr)}%` : ''}`];
}
module.exports = { DEF, isPref, watchList, evaluate, score, reasons };
