'use strict';
/* 전략 "당일 주도주"(2026-12-22 · 기획안 승인 · 일봉 백테스트 2025-09~2026-12, 앞 기간에서 고르고 7~12월로 검증)
   ① 시장: 전체 종목 평균 등락률을 이어 붙인 지수가 20일선 위인 날만(오늘 값 포함) — 아니면 쉼
   ② 종목: 무게/주식수(등락률 × 거래량 ÷ 상장주식수) 상위 10 — 오늘 +28% 이상 · 하락 종목은 순위에서 뺌, 거래대금 50억 미만 제외
   ③ 겹침: 가상 계좌는 종목당 포지션이 하나라, 다른 전략이 들고 있거나 오늘의 종목 추종 전략이 오늘 살 종목은 건너뛰고 다음 순위로(백테스트: 빼도 성과 차이 없음)
   ④ 매도: 15:15 현재가가 10일선 아래 / 매수가 −10% 이하 / 보유 20거래일 중 하나면 전량 — 매수 당일은 보지 않음. 익절 없음
   대조: 백테스트 259거래일의 시장 판정 전부 일치 · 종목 2,570/2,571 일치(2026-12-22)
   백테스트(비용 0.4%): 한 건 평균 앞 +3.5% · 뒤 +2.0%, 승률 36%(이기면 +22% · 지면 −7.8%), 계좌 모의 최대 하락 −15% (위 백테스트 3개 수치는 시총 3조 상한이 있던 때)
   2026-12-23 bj: 시총 3조 상한 해제(capMaxEok 0). 다시 계산하면 한 건 평균은 거의 같고(+4.2→+4.5% · 7~12월 +1.8% 그대로) 계좌 최대 하락은 커짐(10자리 모의 −29→−40%)
   2026-12-23 bj 승인: 업종 조건 추가(wlSecTop 5) — 무게 상위 10 안에서 20일 업종 순위 1~5위만. 한 건 평균 25.12~26.6 +3.0% · 7~12월 +3.5%, 최대 하락 −30% */
const DEF = { wlSecTop: 5, wlTopN: 10, wlChgMax: 28, wlMktMa: 20, wlExitMa: 10, wlStopPct: 10, wlHoldDays: 20, wlMaxHold: 15, wlSafetyPct: 30 };
const PREF_RE = /우[A-C]?$|\d우[A-C]?\(|우선주/;
const n = x => (x == null || x === '' || isNaN(+x) ? null : +x);
/* 시장: hist = [{trade_date, r(%)}] 오늘 전까지(오래된 → 최근), today = 오늘 평균 등락률(%). 자료가 모자라면 on: null */
function market(hist, today, N = DEF.wlMktMa) {
  const L = (hist || []).map(x => n(x.r)).filter(x => x != null);
  if (L.length < N || n(today) == null) return { on: null, gap: null, today: n(today) };
  let v = 1; const I = [v];
  for (const r of L.concat(+today)) { v *= 1 + r / 100; I.push(v); }
  const ma = I.slice(-N).reduce((a, x) => a + x, 0) / N;
  return { on: v > ma, gap: (v / ma - 1) * 100, today: +today };
}
/* 오늘 평균 등락률: 시세를 읽은 종목 전체(거래 없음 · 가격 제한 밖 값 제외) */
function avgChg(rows, qm) {
  let s = 0, k = 0;
  for (const r of rows) { const q = qm.get(r.code), c = q && n(q.changePct); if (c == null || !(q.price > 0) || !(q.vol > 0) || Math.abs(c) >= 31) continue; s += c; k++; }
  return { avg: k ? s / k : null, n: k };
}
/* rows = 전일 v_screener 행(code,name,sector,close,market_cap) · qm = Map(code → 시세) → 무게 큰 순 상위 N [{...,w,rank}] */
function rank(rows, qm, o = DEF) {
  const L = [], capMax = (n(o.capMaxEok) || 0) * 1e8;
  for (const r of rows) {
    if (PREF_RE.test(r.name || '')) continue;
    const q = qm.get(r.code), c0 = n(r.close), mc = n(r.market_cap);
    if (!q || !(q.price > 0) || !(c0 > 0) || !(mc > 0) || !(q.vol > 0)) continue;
    const chg = n(q.changePct), shares = mc / c0, cap = shares * q.price;
    if (!(chg > 0) || chg >= o.wlChgMax || (capMax > 0 && cap >= capMax)) continue;
    L.push({ code: r.code, name: q.name || r.name || r.code, sector: r.sector || '', price: q.price, chg, amt: n(q.amt) || 0, cap, w: chg * q.vol / shares });
  }
  return L.sort((a, b) => b.w - a.w || (a.code < b.code ? -1 : 1)).slice(0, o.wlTopN).map((x, i) => ({ ...x, rank: i + 1 }));
}
/* 업종 순위: hist = [{sector, s(최근 19거래일 평균 등락률의 로그 합), days}] + 오늘 업종 평균. 추적 종목 5개 이상인 업종만. 반환 Map(업종 → 순위) */
function sectorRank(rows, qm, hist) {
  const T = new Map();
  for (const r of rows) {
    if (!r.sector || PREF_RE.test(r.name || '')) continue;
    const t = T.get(r.sector) || { n: 0, k: 0, sum: 0 }; T.set(r.sector, t); t.n++;
    const q = qm.get(r.code), c = q && n(q.changePct); if (c == null || !(q.price > 0) || Math.abs(c) >= 31) continue; t.k++; t.sum += c;
  }
  const L = [];
  for (const h of hist || []) { const t = T.get(h.sector); if (t && t.n >= 5 && t.k > 0 && n(h.days) >= 19 && n(h.s) != null) L.push([h.sector, +h.s + Math.log(1 + t.sum / t.k / 100)]); }
  return new Map(L.sort((a, b) => b[1] - a[1]).map((x, i) => [x[0], i + 1]));
}
/* 자료 점검: 전일 종가·시총이 절반 넘게 비어 있으면(지표 계산 전) 쓰지 않는다 */
const filled = rows => rows.length > 0 && rows.filter(r => n(r.close) > 0 && n(r.market_cap) > 0).length >= rows.length * 0.5;
const score = x => ({ total: Math.round((90 - (x.rank - 1) * 4) * 10) / 10, parts: { rank: x.rank }, ratio: 0 });
function reasons(x, m) {
  const f = v => Math.round(v).toLocaleString('ko-KR');
  return [`무게/주식수 ${x.rank}위(등락 +${x.chg.toFixed(1)}% · 회전율 ${(x.w / x.chg * 100).toFixed(1)}%)`, `거래대금 ${f(x.amt / 1e8)}억 · 시총 ${f(x.cap / 1e8)}억`,
    `시장: 전체 종목 평균이 20일선보다 ${m.gap >= 0 ? '+' : ''}${m.gap.toFixed(1)}%`];
}
/* 매도 판정(15:15): closes = 오늘 전까지 종가. 반환 { sell: true|false|null(자료 부족), why } */
function exitCheck({ closes, price, avg, held, o = DEF }) {
  if (!(price > 0)) return { sell: null, why: '현재가 없음' };
  const f = v => Math.round(v).toLocaleString('ko-KR'), pct = avg > 0 ? (price / avg - 1) * 100 : null;
  if (pct != null && pct <= -o.wlStopPct) return { sell: true, why: `매수가 대비 ${pct.toFixed(1)}%(손절 −${o.wlStopPct}%)` };
  if (o.wlHoldDays > 0 && held >= o.wlHoldDays) return { sell: true, why: `보유 ${held}거래일(최대 ${o.wlHoldDays}일)` };
  const L = (closes || []).filter(x => x > 0), N = o.wlExitMa;
  if (L.length < N - 1) return { sell: null, why: `${N}일선 계산 자료 부족` };
  const ma = (L.slice(-(N - 1)).reduce((a, x) => a + x, 0) + price) / N;
  return price < ma ? { sell: true, ma, why: `현재가 ${f(price)} < ${N}일선 ${f(ma)}` } : { sell: false, ma, why: `현재가 ${f(price)} ≥ ${N}일선 ${f(ma)}` };
}
module.exports = { DEF, market, avgChg, rank, filled, sectorRank, score, reasons, exitCheck };
