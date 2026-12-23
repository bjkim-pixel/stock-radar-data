'use strict';
/* 오늘의 종목 표 추종(2026-12-21, 사용자 지정): 표에 든 종목을 산다.
   전략 조건(gate): 정배열(maTrend: 현재가 > 60일선 > 120일선, 이평선은 전일 값) · 당일 상승(tfUpOnly) · 거래대금 하한(amtMinEok) — 거래대금 신기록(K)만 켬(2026-12-23, 사용자 지정), F 는 조건 없음.
   표(웹 오늘의 종목 TD_TOP_LISTS 와 같은 정의 · 거래대금 큰 순 상위 N):
     nh  : 52주 신고가 — 오늘 가격 ≥ 52주 최고 종가(전일 v_screener high_period)            · 상위 10 (#tdTopBody5)
     a52 : 52주 최고거래대금 — 오늘 거래대금 > 직전 250거래일 최고(120일 이상 있는 종목)       · 상위 15 (#tdTopBody10)
     a20 : 20영업일 최고거래대금 돌파 — 오늘 거래대금 > 직전 20거래일 최고(20일 있는 종목)   · 상위 15 (#tdTopBody11)
   장중(15:10)은 현재가·누적 거래대금으로, 저녁(NXT)은 정규장 확정값으로 같은 계산을 한다.
   직전 최고 거래대금은 SQL tf_hist(d)(425_tf_hist.sql · scan_today 와 같은 창)에서 읽는다. */
const LISTS = { nh: ['nh'], amt: ['a52', 'a20'] };
const TOP = { nh: 10, a52: 15, a20: 15 };
const LABEL = { nh: '52주 신고가', a52: '52주 최고거래대금', a20: '20영업일 최고거래대금 돌파' };
const n = x => (x == null || x === '' || isNaN(+x) ? null : +x);
/* rows = 전일 v_screener 행(code,name,sector,high_period) · qm = Map(code → 시세 {price, amt}) · hist = Map(code → {a250,c250,a20,c20})
   반환: 표마다 [{code,name,sector,price,amt,...}] (거래대금 큰 순 상위 N) */
function tables(rows, qm, hist) {
  const T = { nh: [], a52: [], a20: [] };
  for (const r of rows) {
    const q = qm.get(r.code);
    if (!q || !(q.price > 0)) continue;
    const amt = n(q.amt) || 0, H = n(r.high_period), h = hist.get(r.code) || {};
    const base = { code: r.code, name: q.name || r.name || r.code, sector: r.sector || '', price: q.price, chg: n(q.changePct), ma60: n(r.ma60), ma120: n(r.ma120), amt, H, h };
    if (H > 0 && q.price >= H) T.nh.push(base);
    if (n(h.c250) >= 120 && n(h.a250) != null && amt > n(h.a250)) T.a52.push(base);
    if (n(h.c20) === 20 && n(h.a20) != null && amt > n(h.a20)) T.a20.push(base);
  }
  for (const k of Object.keys(T)) T[k] = T[k].sort((a, b) => b.amt - a.amt || (a.code < b.code ? -1 : 1)).slice(0, TOP[k]);
  return T;
}
/* mode(nh | amt) 의 표들을 합쳐 종목별 한 줄로: 어느 표 몇 위인지 tags. 정렬 = 거래대금 큰 순 */
function picksOf(T, mode) {
  const by = new Map();
  for (const k of LISTS[mode] || []) T[k].forEach((x, i) => {
    const e = by.get(x.code) || { ...x, tags: [] };
    e.tags.push(`${LABEL[k]} ${i + 1}위`);
    by.set(x.code, e);
  });
  return [...by.values()].sort((a, b) => b.amt - a.amt || (a.code < b.code ? -1 : 1));
}
/* 표에 든 종목을 이 전략이 사도 되는지: null = 통과, 아니면 이유. 자료가 없으면 사지 않는다 */
function gate(x, P) {
  const f = v => Math.round(v).toLocaleString('ko-KR');
  if (P && P.tfUpOnly && !(x.chg > 0)) return x.chg == null ? '당일 등락률을 읽지 못함' : `당일 상승 아님(${x.chg > 0 ? '+' : ''}${x.chg.toFixed(1)}%)`;
  const lo = P && +P.amtMinEok || 0;
  if (lo > 0 && !(x.amt >= lo * 1e8)) return `거래대금 ${f((x.amt || 0) / 1e8)}억 (하한 ${lo}억)`;
  if (P && P.maTrend) {
    if (!(x.ma60 > 0 && x.ma120 > 0)) return '정배열 확인 불가(60·120일선 자료 없음)';
    if (!(x.price > x.ma60 && x.ma60 > x.ma120)) return `정배열 아님(현재가 ${f(x.price)} · 60일선 ${f(x.ma60)} · 120일선 ${f(x.ma120)})`;
  }
  return null;
}
/* 데이터 점검: 직전 거래대금 이력이 거의 없으면(계산 전) null */
function histOk(hist, rows) {
  if (!rows.length) return false;
  const k = rows.filter(r => { const h = hist.get(r.code); return h && n(h.c20) === 20; }).length;
  return k >= rows.length * 0.5;
}
function score(x) {
  return { total: Math.round((50 + Math.min(40, x.tags.length * 20) + Math.min(10, x.amt / 1e11)) * 10) / 10, parts: { tags: x.tags.length }, ratio: 0 };
}
function reasons(x) {
  const r = [`오늘의 종목: ${x.tags.join(' · ')}`, `거래대금 ${Math.round(x.amt / 1e8).toLocaleString('ko-KR')}억`];
  if (x.H > 0 && x.tags.some(t => t.startsWith('52주 신고가'))) r.push(`52주 최고 종가 ${Math.round(x.H).toLocaleString('ko-KR')}원 이상`);
  return r;
}
module.exports = { LISTS, TOP, LABEL, tables, picksOf, gate, histOk, score, reasons };
