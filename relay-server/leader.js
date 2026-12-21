'use strict';
/* 전략 G "주도주 추세"(2026-12-04, 333 일봉 백테스트): 오늘의 종목 네 목록 — 거래대금·상승률·무게/주식수 상위 N — 에 든 종목 중
   (52주 신고가 종목은 전략 F 몫이라 제외, 이동평균·고점 거리 조건 없음) 종목을, 장중 시가 위·30분 전보다 오르고 체결강도가 받쳐 주면 산다. 시가 대비 +8% 넘게 오른 종목은 추격하지 않는다. */
const DEF = { ldTopN: 20, openRiseMax: 8, ldCttr: 110, ldMktFilter: true };
const PREF_RE = /우[A-C]?$|\d우[A-C]?\(|우선주/;
const isPref = name => PREF_RE.test(name || '');
const top = (rows, key, n, f = () => true) => new Map(rows.filter(r => f(r) && r[key] != null && !isNaN(+r[key])).sort((a, b) => +b[key] - +a[key]).slice(0, n).map((r, i) => [r.code, i + 1]));
/* rows = 전일 v_screener 행. 반환: 관찰 목록 [{code,name,sector,tags,minRank,prevClose,gapPct,...}] */
/* 2026-12-21: 자료가 아직 안 채워진 날(값이 거의 다 0·빈칸)은 그 목록을 쓰지 않는다.
   12/08·12/10 장 시작 때 전일 v_screener 값이 0으로 비어 있어 세 목록 순위가 모두 같은 "코드 순서"가 되었고,
   코드 번호가 앞선 삼천당제약(7위)·DB하이텍(18위)이 주도주로 잘못 들어가 매수됐다(auto_runs 사유 "거래대금 7위 · 상승률 7위 · 무게/주식수 7위"). */
const LIST_MIN_FILLED = 0.5;
const filled = (rows, key) => rows.length > 0 && rows.filter(r => r[key] != null && !isNaN(+r[key]) && +r[key] !== 0).length >= rows.length * LIST_MIN_FILLED;
function watchList(rows, o = DEF) {
  const n = o.ldTopN == null ? 20 : +o.ldTopN;
  const ok = rows.filter(r => !isPref(r.name) && r.is_new_high !== true);   // 신고가 종목은 전략 F 몫
  const skipped = [['trade_amount', '거래대금'], ['change_pct', '상승률'], ['weight_per_share', '무게/주식수']].filter(([k]) => !filled(ok, k)).map(([, l]) => l);
  const use = (k, l) => skipped.includes(l) ? new Map() : top(ok, k, n);
  const A = use('trade_amount', '거래대금'), C = use('change_pct', '상승률'), W = use('weight_per_share', '무게/주식수');
  const out = [];
  for (const r of ok) {
    const tags = [], ranks = [];
    if (A.has(r.code)) { tags.push(`거래대금 ${A.get(r.code)}위`); ranks.push(A.get(r.code)); }
    if (C.has(r.code)) { tags.push(`상승률 ${C.get(r.code)}위`); ranks.push(C.get(r.code)); }
    if (W.has(r.code)) { tags.push(`무게/주식수 ${W.get(r.code)}위`); ranks.push(W.get(r.code)); }
    if (!tags.length) continue;
    const c = +r.close, gap = r.pct_from_high == null ? null : +r.pct_from_high;
    if (!(c > 0)) continue;
    out.push({ code: r.code, name: r.name || r.code, sector: r.sector || '', tags, nTags: tags.length, minRank: Math.min(...ranks), prevClose: c, gapPct: gap, amtEok: (+r.trade_amount || 0) / 1e8 });
  }
  out.skipped = skipped;   // 자료가 비어 건너뛴 목록 이름(진단·화면 안내용)
  return out;
}
/* 장중 판정: cttr undefined = 아직 조회 전 / null = 자료 없음 */
function evaluate(w, q, P = {}, cttr, px30 = null) {
  const o = { ...DEF, ...P }, fails = [], m = { chg: q && q.changePct, cttr: cttr == null ? null : cttr, px30 };
  if (!q || !(q.price > 0)) return { pass: false, fails: ['시세 없음'], m };
  if (q.open > 0 && Math.round((q.price / q.open - 1) * 1e4) / 100 > o.openRiseMax) fails.push(`시가 대비 +${((q.price / q.open - 1) * 100).toFixed(1)}% (추격 한도 +${o.openRiseMax}%)`);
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
  return [`주도주: ${w.tags.join(' · ')}`, `52주 신고가 종목 아님${w.gapPct != null ? ` · 52주 최고종가 대비 ${w.gapPct.toFixed(1)}%` : ''}`,
    `등락 ${m.chg >= 0 ? '+' : ''}${(+m.chg || 0).toFixed(1)}%${m.px30 != null ? ` · 30분 전 ${f(m.px30)}원보다 상승` : ''}${m.cttr != null ? ` · 체결강도 ${Math.round(m.cttr)}%` : ''}`];
}
module.exports = { DEF, isPref, filled, watchList, evaluate, score, reasons };
