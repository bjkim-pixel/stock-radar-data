'use strict';
/* 전략 "전황"(2026-12-21, 사용자 지정 규칙 · 일봉 백테스트 A안: 3~12월 342건 평균 +0.82% · 승률 25% · 이익 +21% / 손실 −6% · 4월 편중)
   ① 후보: 전일 종가 > 60일선 · 전일 종가 > 120일선 · 60일선 > 120일선(정배열)
   ② 매수: 20일선 재돌파 — 전일 종가가 20일선 이하였는데 오늘 현재가가 오늘 20일선(최근 19일 종가 + 현재가) 위
          + 외국인 장중 잠정 순매수 jhFrnEok 억원 이상 + 오늘 상승 중(등락률 > 0)
   ③ 매도: 15:15 이후 현재가가 오늘 10일선(최근 9일 종가 + 현재가) 아래면 전량 시장가 — 매수 당일은 보지 않음(백테스트와 같게 다음 날부터)
   손절·익절 없음. 엔진이 손절가를 꼭 요구해서 매수가 −30%(하루 가격 제한폭)를 종가 마감 기준 안전선으로만 둔다. */
const DEF = { jhFrnEok: 30, jhReclaim: true, jhExitMa: 10, jhSafetyPct: 30 };
const PREF_RE = /우[A-C]?$|\d우[A-C]?\(|우선주/;
const n = x => (x == null || x === '' || isNaN(+x) ? null : +x);
const LIST_MIN_FILLED = 0.5;
/* 스크리너 이동평균 값이 절반 넘게 비어 있으면(지표 계산 전) 그날 자료는 쓰지 않는다 — 12/08 주도주 추세 오선정과 같은 사고 방지 */
function maFilled(rows) {
  if (!rows.length) return false;
  const ok = rows.filter(r => n(r.ma20) > 0 && n(r.ma60) > 0 && n(r.ma120) > 0).length;
  return ok >= rows.length * LIST_MIN_FILLED;
}
/* rows = 전일 v_screener 행 → 관찰 목록 [{code,name,sector,prevClose,ma20p,ma60p,ma120p,belowMa20}] */
function watchList(rows, o = DEF) {
  const reclaim = o.jhReclaim !== false, out = [];
  for (const r of rows) {
    if (PREF_RE.test(r.name || '')) continue;
    const c = n(r.close), a20 = n(r.ma20), a60 = n(r.ma60), a120 = n(r.ma120);
    if (!(c > 0 && a20 > 0 && a60 > 0 && a120 > 0)) continue;
    if (!(c > a60 && c > a120 && a60 > a120)) continue;
    if (reclaim && !(c <= a20)) continue;   // 재돌파: 전일엔 20일선 이하였던 종목만
    out.push({ code: r.code, name: r.name || r.code, sector: r.sector || '', prevClose: c, ma20p: a20, ma60p: a60, ma120p: a120, belowMa20: c <= a20 });
  }
  return out;
}
/* closes = 오늘 전까지의 종가(오래된 → 최근). 오늘 N일선 = (최근 N−1일 종가 + 현재가) ÷ N. 자료가 모자라면 null */
function maToday(closes, price, N) {
  const L = (closes || []).filter(x => x > 0);
  if (!(price > 0) || L.length < N - 1) return null;
  const s = L.slice(-(N - 1)).reduce((a, x) => a + x, 0) + price;
  return s / N;
}
/* 장중 판정. q = 시세 {price, changePct}, ma20 = 오늘 20일선, fAmt = 외국인 잠정 순매수(원, 아직 조회 전이면 undefined) */
function evaluate(w, q, ma20, fAmt, P = {}) {
  const o = { ...DEF, ...P }, fails = [], m = { chg: q && q.changePct, ma20, fAmt: fAmt == null ? null : fAmt };
  if (!q || !(q.price > 0)) return { pass: false, fails: ['시세 없음'], m };
  if (!(+q.changePct > 0)) fails.push(`하락·보합(${(+q.changePct || 0).toFixed(1)}%)`);
  if (ma20 == null) fails.push('20일선 계산 자료 부족');
  else if (!(q.price > ma20)) fails.push(`20일선(${Math.round(ma20).toLocaleString('ko-KR')}원) 아래`);
  if (!fails.length && fAmt !== undefined) {
    if (fAmt == null) fails.push('외국인 수급 자료 없음');
    else if (fAmt < o.jhFrnEok * 1e8) fails.push(`외국인 ${(fAmt / 1e8).toFixed(1)}억 (기준 ${o.jhFrnEok}억)`);
  }
  return { pass: !fails.length, fails, m };
}
function score(m) {
  const f = Math.max(0, (m.fAmt || 0) / 1e8), parts = { frn: Math.min(40, Math.round(f / 2 * 10) / 10), chg: Math.min(20, Math.max(0, Math.round((+m.chg || 0) * 2 * 10) / 10)) };
  return { total: Math.round((40 + parts.frn + parts.chg) * 10) / 10, parts, ratio: 0 };
}
function reasons(m, w) {
  const f = x => Math.round(x).toLocaleString('ko-KR');
  return [`추세: 전일 종가 ${f(w.prevClose)}원 > 60일선 ${f(w.ma60p)} > 120일선 ${f(w.ma120p)}`,
    `20일선 재돌파: 전일 20일선 ${f(w.ma20p)}원 이하 → 오늘 20일선 ${f(m.ma20)}원 위`,
    `외국인 잠정 순매수 ${((m.fAmt || 0) / 1e8).toFixed(1)}억 · 등락 +${(+m.chg || 0).toFixed(1)}%`];
}
/* 매도 판정: 현재가가 오늘 N일선 아래면 매도. 자료 모자라면 판단 보류(null) */
function exitCheck(closes, price, N = DEF.jhExitMa) {
  const ma = maToday(closes, price, N);
  if (ma == null) return { sell: null, ma: null };
  return { sell: price < ma, ma };
}
module.exports = { DEF, maFilled, watchList, maToday, evaluate, score, reasons, exitCheck };
