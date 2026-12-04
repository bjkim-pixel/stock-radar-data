'use strict';
/* 전략 F "52주 신고가 돌파"(2026-12-04, 331 일봉 백테스트): 오늘의 종목의 52주 신고가·신고가 −15% 이내 종목 중
   ① 52주 최고종가를 돌파했거나 ② 돌파 임박(−3% 이내)이면서 체결강도가 높고, 시가 위·30분 전보다 오르는 중이면 산다.
   이미 넘었어도 넘은 폭이 +10% 이내면(상승 추세) 대상. 매도 계획(손절 5%, +15%·+30% 2분할, 첫 익절 뒤 본전)은 전략 설정이 만든다. */
const DEF = { nhNearPct: 15, nhBreakPct: 0.5, nhImminentPct: 3, nhExtMax: 10, nhCttrBreak: 110, nhCttrNear: 130, nhLiqMinEok: 10, maxRisePct: 29.5, openRiseMax: 8, nhMktFilter: true };
const PREF_RE = /우[A-C]?$|\d우[A-C]?\(|우선주/;
const isPref = name => PREF_RE.test(name || '');

/* 관찰 한 종목: r = 전일 v_screener 행 { code, name, sector, close, high_period(52주 최고종가, 전일 포함), pct_from_high, trade_amount }. 조건 밖이면 null */
function watchOf(r, o = DEF) {
  const H = +r.high_period, pc = +r.close;
  if (!(H > 0) || !(pc > 0) || isPref(r.name)) return null;
  const gap = (pc / H - 1) * 100;   // 0 이면 전일 신고가
  if (gap < -(o.nhNearPct == null ? 15 : o.nhNearPct) - 1e-9) return null;
  if (o.nhLiqMinEok > 0 && (+r.trade_amount || 0) < o.nhLiqMinEok * 1e8) return null;
  return { code: r.code, name: r.name || r.code, sector: r.sector || '', H, prevClose: pc, gapPct: gap, newHighPrev: gap >= -1e-9, amtEok: (+r.trade_amount || 0) / 1e8 };
}
/* 시장 필터: closes = 최신순 코스피 종가(전일부터). 전일 종가 > 그 앞 20일 평균이면 true. 자료가 모자라면 null */
function mktOk(closes) {
  const c = (closes || []).map(Number).filter(x => x > 0);
  if (c.length < 21) return null;
  return c[0] > c.slice(1, 21).reduce((a, b) => a + b, 0) / 20;
}
/* 장중 판정: q = { price, open, changePct }, px30 = 약 30분 전 가격(없으면 null = 이 항목은 건너뜀), cttr = undefined(아직 조회 전) | null(자료 없음) | 숫자 */
function evaluate(w, q, P = {}, cttr, px30 = null) {
  const o = { ...DEF, ...P }, fails = [], m = {};
  if (!q || !(q.price > 0)) return { pass: false, fails: ['시세 없음'], m };
  const over = (q.price / w.H - 1) * 100;
  m.over = over; m.chg = q.changePct; m.cttr = cttr == null ? null : cttr; m.px30 = px30;
  m.kind = over >= o.nhBreakPct ? 'break' : over >= -o.nhImminentPct ? 'near' : 'far';
  m.cttrMin = m.kind === 'near' ? o.nhCttrNear : o.nhCttrBreak;
  if (m.kind === 'far') fails.push(`52주 최고종가 ${Math.round(w.H).toLocaleString('ko-KR')}원까지 ${(-over).toFixed(1)}% (임박 기준 ${o.nhImminentPct}% 이내)`);
  if (over > o.nhExtMax) fails.push(`신고가 위 +${over.toFixed(1)}% (추격 한도 +${o.nhExtMax}%)`);
  if (q.changePct >= o.maxRisePct) fails.push('상한가 근처');
  if (q.open > 0 && Math.round((q.price / q.open - 1) * 1e4) / 100 > o.openRiseMax) fails.push(`시가 대비 +${((q.price / q.open - 1) * 100).toFixed(1)}% (추격 한도 +${o.openRiseMax}%)`);
  if (q.open > 0 && !(q.price > q.open)) fails.push(`시가 ${Math.round(q.open).toLocaleString('ko-KR')}원 이하`);
  if (px30 != null && !(q.price > px30)) fails.push(`30분 전(${Math.round(px30).toLocaleString('ko-KR')}원)보다 낮음`);
  if (!fails.length && cttr !== undefined && m.cttrMin > 0) { if (cttr == null) fails.push('체결강도 자료 없음'); else if (cttr < m.cttrMin) fails.push(`체결강도 ${Math.round(cttr)}% (기준 ${m.cttrMin}%)`); }
  return { pass: !fails.length, fails, m };
}
function score(m, w) {
  const parts = { cttr: m.cttr != null ? Math.min(25, Math.max(0, Math.round((m.cttr - 100) / 2 * 10) / 10)) : 0, brk: m.kind === 'break' ? 15 : 8, near: Math.round(10 * Math.max(0, 1 - Math.abs(m.over) / 10) * 10) / 10, amt: Math.min(10, Math.round(w.amtEok / 50 * 10) / 10) };
  return { total: Math.round((50 + parts.cttr + parts.brk + parts.near + parts.amt) * 10) / 10, parts, ratio: 0 };
}
function reasons(m, w) {
  const f = x => Math.round(x).toLocaleString('ko-KR');
  return [m.kind === 'break' ? `52주 최고종가 ${f(w.H)}원 돌파(+${m.over.toFixed(1)}%)${w.newHighPrev ? ' · 전일도 신고가(상승 추세)' : ''}` : `52주 최고종가 ${f(w.H)}원까지 ${(-m.over).toFixed(1)}% — 돌파 임박`,
    `등락 ${m.chg >= 0 ? '+' : ''}${(+m.chg || 0).toFixed(1)}%${m.px30 != null ? ` · 30분 전 ${f(m.px30)}원보다 상승` : ''}${m.cttr != null ? ` · 체결강도 ${Math.round(m.cttr)}%` : ''}`];
}
module.exports = { DEF, isPref, watchOf, mktOk, evaluate, score, reasons };
