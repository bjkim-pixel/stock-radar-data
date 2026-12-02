'use strict';
/* 전략 E "매물대 공백 돌파"(2026-12-02, 289 백테스트): 위쪽 개인 매물대(현재가~+50%)가 가벼운 종목이 거래대금·상승률이 평소보다 크게 터지며 전일 고가를 넘을 때 산다.
   · 관찰 목록(전일까지 일봉·개인 순매수로 계산) → 장중 시세로 트리거 판정 → 체결강도 확인 → 점수순
   · 금융·지주·우선주 제외. 매도 계획은 전략 설정(손절 5%, +15%·+30% 2분할, 첫 익절 뒤 손절 본전)이 만든다. */
const DEF = { ohUpPct: 50, ohMaxEok: 50, liqMinEok: 10, amtX: 3, volX: 1.5, minRisePct: 3, maxRisePct: 29.5, cttrMin: 110, buckets: 24 };
const FIN_RE = /금융|은행|보험|증권|지주|홀딩스|캐피탈|투자|한진칼|SK스퀘어/;
const PREF_RE = /우[A-C]?$|\d우[A-C]?\(|우선주/;
const isFinance = (name, sector) => FIN_RE.test(`${sector || ''} ${name || ''}`);
const isPref = name => PREF_RE.test(name || '');

/* 위쪽 매물대(원): rows = 오래된 날 → 전일. 마지막 종가 ~ ×(1+up%) 구간을 buckets 등분해 구간별 개인 순매수 합 중 양수만 더함 */
function overheadWon(rows, upPct = DEF.ohUpPct, nb = DEF.buckets) {
  if (!rows || !rows.length) return 0;
  const lo = rows[rows.length - 1].c, hi = lo * (1 + upPct / 100);
  if (!(lo > 0)) return 0;
  const w = (hi - lo) / nb, b = new Array(nb).fill(0);
  for (const x of rows) if (x.c > lo && x.c <= hi) b[Math.min(nb - 1, Math.max(0, Math.floor((x.c - lo) / w)))] += x.ind || 0;
  return b.reduce((a, v) => a + (v > 0 ? v : 0), 0);
}
/* 평소 변동폭: 최근 n일 일간 등락률 절댓값 평균(%) */
function typMovePct(rows, n = 20) {
  const r = rows.slice(-(n + 1)); if (r.length < 6) return null;
  let s = 0, k = 0; for (let i = 1; i < r.length; i++) if (r[i - 1].c > 0) { s += Math.abs(r[i].c / r[i - 1].c - 1) * 100; k++; }
  return k ? s / k : null;
}
/* 관찰 목록 한 종목: hist = [{d,c,h,a(거래대금 원),mc(시총 원),ind(개인 순매수 원)}] 오름차순(전일까지). 조건 미달이면 null */
function watchOf(code, name, sector, hist, o = DEF) {
  if (!hist || hist.length < 30 || isPref(name) || isFinance(name, sector)) return null;
  const last = hist[hist.length - 1], tail = hist.slice(-20);
  const avgAmt = tail.reduce((s, x) => s + (x.a || 0), 0) / tail.length;
  if (!(avgAmt > 0) || avgAmt < o.liqMinEok * 1e8) return null;
  const oh = overheadWon(hist, o.ohUpPct, o.buckets) / 1e8;
  if (oh > o.ohMaxEok) return null;
  const mv = typMovePct(hist, 20);
  return { code, name: name || code, sector: sector || '', prevClose: last.c, prevHigh: last.h, avgAmtEok: avgAmt / 1e8, typMove: mv, ohEok: oh, ohRatio: last.mc > 0 ? oh * 1e8 / last.mc * 100 : null, mcEok: last.mc / 1e8, lastD: last.d };
}
/* 장중 트리거: q = { price, high, changePct, amt } (changePct = 전일 종가 대비 %) */
function evaluate(w, q, P = {}, cttr = null) {
  const o = { ...DEF, ...P }, fails = [], m = {};
  if (!q || !(q.price > 0)) return { pass: false, fails: ['시세 없음'], m };
  const amtX = o.amtX > 0 ? (q.amt || 0) / (w.avgAmtEok * 1e8) : 0;
  const minRise = Math.max(o.minRisePct, o.volX * (w.typMove || 0));
  m.amtX = amtX; m.chg = q.changePct; m.minRise = minRise; m.hiBreak = q.price > w.prevHigh; m.cttr = cttr;
  if (amtX < o.amtX) fails.push(`거래대금 ${amtX.toFixed(1)}배 (평균 ${w.avgAmtEok.toFixed(0)}억 대비 ${o.amtX}배 미만)`);
  if (!(q.changePct >= minRise)) fails.push(`상승 ${(+q.changePct || 0).toFixed(1)}% (기준 ${minRise.toFixed(1)}%)`);
  if (!m.hiBreak) fails.push(`전일 고가 ${Math.round(w.prevHigh).toLocaleString('ko-KR')}원 미돌파`);
  if (q.changePct >= o.maxRisePct) fails.push('상한가 근처');
  if (!fails.length && o.cttrMin > 0) { if (cttr == null) fails.push('체결강도 자료 없음'); else if (cttr < o.cttrMin) fails.push(`체결강도 ${Math.round(cttr)}% (기준 ${o.cttrMin}%)`); }
  return { pass: !fails.length, fails, m };
}
function score(m, w) {
  const parts = { amt: Math.min(30, Math.round(m.amtX * 5 * 10) / 10), rise: Math.min(20, Math.round(((m.chg || 0) / Math.max(1, m.minRise)) * 8 * 10) / 10), cttr: m.cttr != null ? Math.min(15, Math.max(0, Math.round((m.cttr - 100) / 2 * 10) / 10)) : 0, light: w.ohEok <= 0 ? 15 : Math.round(15 * Math.max(0, 1 - w.ohEok / 50) * 10) / 10 };
  return { total: Math.round((40 + parts.amt + parts.rise + parts.cttr + parts.light) * 10) / 10, parts, ratio: 0 };
}
function reasons(m, w) {
  const r = [`거래대금 평균(${Math.round(w.avgAmtEok)}억)의 ${m.amtX.toFixed(1)}배 · 등락 ${m.chg >= 0 ? '+' : ''}${(+m.chg || 0).toFixed(1)}% (평소 변동 ${w.typMove == null ? '–' : w.typMove.toFixed(1)}% → 기준 ${m.minRise.toFixed(1)}%)`,
    `전일 고가 ${Math.round(w.prevHigh).toLocaleString('ko-KR')}원 돌파${m.cttr != null ? ` · 체결강도 ${Math.round(m.cttr)}%` : ''}`,
    `위쪽 매물대(+50%까지) ${w.ohEok < 1 ? '없음' : Math.round(w.ohEok).toLocaleString('ko-KR') + '억'}${w.ohRatio != null && w.ohEok >= 1 ? ` (시총의 ${w.ohRatio.toFixed(1)}%)` : ''}`];
  return r;
}
module.exports = { DEF, isFinance, isPref, overheadWon, typMovePct, watchOf, evaluate, score, reasons };
