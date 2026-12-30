'use strict';
/* RS20 상위 추종(2026-12-30, 사용자 지정): 오늘의 종목 페이지의 "RS20 상위" 표(#tdTopBody13)와 같은 계산으로 표에 든 상위 10종목을 산다.
   표(웹 · 05_metrics.sql daily_metrics):
     ret20     = (오늘 가격 / 20거래일 전 종가 − 1) × 100
     mkt_ret20 = 그날 유니버스(STOCK · close>0 · 20거래일 이력 있음) 평균 ret20
     rs20_vs_mkt = round(ret20 − mkt_ret20, 2)            ← 시장 대비 20일 상대강도(%p)
     rs20_pctl   = round(100 × percent_rank() over (order by rs20_vs_mkt), 1)   ← 유니버스 안 백분위(0~100)
   유동성 풀(웹 todayLiqOk): 전일 v_screener 시총 1,000억 이상 & 오늘 누적 거래대금 10억 이상.
   표 정렬: rs20_pctl 내림차순 → (동점) rs20_vs_mkt 내림차순 → (그래도 동점) 코드 순, 상위 10.
   장중(15:10)은 현재가·오늘 누적 거래대금으로, 저녁(NXT)은 그 시각 현재가로 같은 계산을 한다.
   20거래일 전 종가는 SQL rs20_base(d)(460_rs20_base.sql · 오늘 제외 · daily_metrics 와 같은 창)에서 읽는다. */
const TOP = 10;              // 웹 표 표시 개수(n:10)
const LIQ_CAP = 1e11;        // 유동성 하한: 시총 1,000억 (웹 TODAY_LIQ_CAP)
const LIQ_AMT = 1e9;         // 유동성 하한: 거래대금 10억 (웹 TODAY_LIQ_AMT)
const n = x => (x == null || x === '' || isNaN(+x) ? null : +x);
/* Postgres round(numeric) = 0에서 먼 쪽 반올림. JS Math.round(음수)와 다르므로 부호를 떼고 반올림(+ 이진 오차 보정) */
const pgRound = (v, k) => { if (v == null || !isFinite(v)) return null; const p = Math.pow(10, k); return Math.sign(v) * Math.floor(Math.abs(v) * p + 0.5 + 1e-9) / p || 0; };
const r2 = v => pgRound(v, 2);
const r1 = v => pgRound(v, 1);

/* 오늘의 종목 풀(유동성 필터) — 웹 todayLiqOk 와 같음: 시총 1,000억 이상(전일 v_screener) & 오늘 거래대금 10억 이상(지금 시세) */
function poolOk(r, q) {
  return n(r && r.market_cap) >= LIQ_CAP && n(q && q.amt) >= LIQ_AMT;
}

/* 유니버스 전체의 RS20 계산.
   rows = 전일 v_screener(code,name,sector,market_cap,ma60,ma120) · qm = Map(code → 시세 {price,amt,changePct,name}) · base = Map(code → rs20_base 행 {close_20,base_date})
   → { map: Map(code → { ret20, vs, pctl }), mkt, n }  (현재가>0 & close_20>0 인 종목만 유니버스)
   vs = round(ret20 − mkt, 2) · pctl = round(100 × (rank−1)/(N−1), 1) — rank 는 vs 오름차순(동점은 같은 순위) */
function scores(rows, qm, base) {
  const vals = [];
  for (const r of rows) {
    const q = qm.get(r.code), b = base.get(r.code);
    if (!q || !b) continue;
    const price = n(q.price), c20 = n(b.close_20);
    if (!(price > 0) || !(c20 > 0)) continue;
    vals.push({ code: r.code, ret20: (price / c20 - 1) * 100 });
  }
  const map = new Map();
  if (!vals.length) return { map, mkt: null, n: 0 };
  const mkt = vals.reduce((s, x) => s + x.ret20, 0) / vals.length;
  const vs = vals.map(x => ({ code: x.code, ret20: x.ret20, vs: r2(x.ret20 - mkt) }));
  const sorted = vs.slice().sort((a, b) => a.vs - b.vs || (a.code < b.code ? -1 : 1));
  const N = sorted.length;
  let i = 0;
  while (i < N) {
    let j = i; while (j + 1 < N && sorted[j + 1].vs === sorted[i].vs) j++;
    const pctl = N > 1 ? r1(100 * i / (N - 1)) : 0;   // rank = i+1 이므로 rank−1 = i
    for (let k = i; k <= j; k++) map.set(sorted[k].code, { ret20: sorted[k].ret20, vs: sorted[k].vs, pctl });
    i = j + 1;
  }
  return { map, mkt, n: N };
}

/* 표에 드는 종목: 유동성 풀 통과 & rs20_pctl 있음 → rs20_pctl 내림차순, 동점은 rs20_vs_mkt 내림차순, 그래도 동점은 코드 순 상위 TOP(10) */
function table(rows, qm, base, S) {
  const sc = S || scores(rows, qm, base), out = [];
  for (const r of rows) {
    const q = qm.get(r.code), s = sc.map.get(r.code), b = base.get(r.code) || {};
    if (!q || !s || !poolOk(r, q)) continue;
    out.push({ code: r.code, name: q.name || r.name || r.code, sector: r.sector || '', price: n(q.price), amt: n(q.amt) || 0, chg: n(q.changePct),
      market_cap: n(r.market_cap), ma60: n(r.ma60), ma120: n(r.ma120), H: null,
      rs20_pctl: s.pctl, rs20_vs_mkt: s.vs, ret20: s.ret20, close_20: n(b.close_20), base_date: String(b.base_date || '').slice(0, 10) });
  }
  return out.sort((a, b) => b.rs20_pctl - a.rs20_pctl || b.rs20_vs_mkt - a.rs20_vs_mkt || (a.code < b.code ? -1 : 1)).slice(0, TOP);
}

/* 표에 든 종목을 이 전략이 사도 되는지: null = 통과, 아니면 이유. 표에 없던 추가 조건(기본은 모두 꺼짐 — F 52주 신고가와 같음) */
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

const pctlTop = v => (v == null ? null : Math.round((100 - v) * 10) / 10);   // 백분위 → 상위 %(웹 표는 반올림 정수 "상위 000%", 알림에는 소수 한 자리)
function score(x) {
  return { total: Math.round((60 + (x.rs20_pctl || 0) * 0.3 + Math.min(10, x.amt / 1e11)) * 10) / 10, parts: { rs20_pctl: x.rs20_pctl, rs20_vs_mkt: x.rs20_vs_mkt }, ratio: 0 };
}
function reasons(x) {
  const f = v => Math.round(v).toLocaleString('ko-KR');
  return [`RS20 상위 ${pctlTop(x.rs20_pctl).toFixed(1)}% (백분위 ${x.rs20_pctl.toFixed(1)}) · 시장 대비 ${x.rs20_vs_mkt >= 0 ? '+' : ''}${x.rs20_vs_mkt.toFixed(2)}%p (20일 ${x.ret20 >= 0 ? '+' : ''}${x.ret20.toFixed(1)}%)`,
    `20거래일 전 종가 ${f(x.close_20)}원${x.base_date ? ' (' + x.base_date.slice(5).replace('-', '/') + ')' : ''} → 현재가 ${f(x.price)}원`,
    `거래대금 ${f(x.amt / 1e8)}억 · 시총 ${f((x.market_cap || 0) / 1e8)}억`];
}
module.exports = { TOP, LIQ_CAP, LIQ_AMT, pgRound, poolOk, scores, table, gate, score, reasons, pctlTop };
