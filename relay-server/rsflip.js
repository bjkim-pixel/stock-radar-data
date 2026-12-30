'use strict';
/* R/S Flip 저항의 지지 전환 추종(2026-12-30, 사용자 지정): 오늘의 종목 페이지의 "R/S Flip" 표(#tdTopBody12)와 같은 계산으로 표에 든 종목을 산다.
   표(웹 · 424_scan_today.sql): 오늘의 종목 풀(시총 1,000억 이상 & 거래대금 10억 이상)에서 rs_flip 인 종목을 flip_pct 내림차순 상위 15.
     rs_flip = 최근 20거래일(어제까지) 안에 그 앞 60거래일 최고 종가(저항선 L)를 종가로 넘은 날이 있고(가장 최근 돌파 하나만),
               돌파 뒤 저가가 L×1.03 이하까지 눌렸으나 L×0.97 아래로는 내려가지 않았으며 오늘 종가 ≥ L (저항 → 지지 전환).
     flip_pct = 오늘 종가 ÷ L − 1(%), flip_lvl = L, flip_date = 돌파일.
   장중(15:10)은 현재가·당일 저가·오늘 누적 거래대금으로, 저녁(NXT)은 그 시각 현재가로 같은 계산을 한다.
   돌파 이력(돌파일 · L · 돌파 다음 날부터 어제까지의 최저 저가)은 SQL rsflip_hist(d)(459_rsflip_hist.sql · 오늘 제외 · scan_today 와 같은 창)에서 읽는다.
   시총은 전일 v_screener 값, 거래대금은 오늘 지금 시세(누적)로 본다. */
const TOP = 15;              // 웹 표 표시 개수(n:15)
const LIQ_CAP = 1e11;        // 유동성 하한: 시총 1,000억 (웹 TODAY_LIQ_CAP)
const LIQ_AMT = 1e9;         // 유동성 하한: 거래대금 10억 (웹 TODAY_LIQ_AMT)
const DIP_HI = 1.03;         // 돌파 뒤 눌림 허용: L×1.03 이하까지는 눌려야 함
const DIP_LO = 0.97;         // 지지 붕괴: L×0.97 아래로는 안 내려가야 함
const n = x => (x == null || x === '' || isNaN(+x) ? null : +x);
const r1 = v => Math.round(v * 10) / 10;

/* 오늘의 종목 풀(유동성 필터) — 웹 todayLiqOk 와 같음: 시총 1,000억 이상(전일 v_screener) & 오늘 거래대금 10억 이상(지금 시세) */
function poolOk(r, q) {
  return n(r && r.market_cap) >= LIQ_CAP && n(q && q.amt) >= LIQ_AMT;
}

/* 지금 시세(q={price,low})와 돌파 이력(h={bdate,brn,flip_lvl,mlow,nlow})이 R/S Flip 조건에 맞는지 → { flipPct, lvl, bdate } | null
   오늘 종가(장중은 현재가) ≥ L 이고, 0.97×L ≤ min(돌파 뒤 최저 저가, 오늘 저가) ≤ 1.03×L */
function flipOf(q, h) {
  if (!q || !(n(q.price) > 0) || !h) return null;
  const L = n(h.flip_lvl), mlow = n(h.mlow);
  if (!(L > 0) || !(mlow > 0)) return null;
  if (!(n(q.price) >= L)) return null;
  const low = n(q.low) > 0 ? Math.min(mlow, n(q.low)) : mlow;
  if (!(low <= L * DIP_HI) || !(low >= L * DIP_LO)) return null;
  return { flipPct: r1((n(q.price) / L - 1) * 100), lvl: L, bdate: String(h.bdate || '').slice(0, 10) };
}

/* 표에 드는 종목: rows = 전일 v_screener 행(code,name,sector,market_cap,ma60,ma120) · qm = Map(code → 시세 {price,low,amt,changePct,name})
   · hist = Map(code → rsflip_hist 행). flip_pct 큰 순 상위 TOP(15). 웹 표와 같이 flip_pct(0.1% 반올림) 내림차순, 같으면 코드 순 */
function table(rows, qm, hist) {
  const out = [];
  for (const r of rows) {
    const q = qm.get(r.code), h = hist.get(r.code);
    if (!q || !h || !poolOk(r, q)) continue;
    const f = flipOf(q, h);
    if (!f) continue;
    out.push({ code: r.code, name: q.name || r.name || r.code, sector: r.sector || '', price: n(q.price), low: n(q.low), amt: n(q.amt) || 0, chg: n(q.changePct),
      market_cap: n(r.market_cap), ma60: n(r.ma60), ma120: n(r.ma120), H: null, flipPct: f.flipPct, lvl: f.lvl, bdate: f.bdate, mlow: n(h.mlow) });
  }
  return out.sort((a, b) => b.flipPct - a.flipPct || (a.code < b.code ? -1 : 1)).slice(0, TOP);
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

function score(x) {
  return { total: Math.round((60 + Math.min(30, Math.max(0, x.flipPct)) + Math.min(10, x.amt / 1e11)) * 10) / 10, parts: { flipPct: x.flipPct }, ratio: 0 };
}
function reasons(x) {
  const f = v => Math.round(v).toLocaleString('ko-KR');
  return [`R/S Flip +${x.flipPct.toFixed(1)}% · 저항 ${f(x.lvl)} · ${x.bdate.slice(5).replace('-', '/')} 돌파`,
    `돌파 뒤 최저 저가 ${f(x.mlow)}원(저항선 ${x.mlow >= x.lvl ? '+' : ''}${((x.mlow / x.lvl - 1) * 100).toFixed(1)}%) · 오늘 저가 ${f(x.low)}원 — 저항선 지지`,
    `거래대금 ${f(x.amt / 1e8)}억 · 시총 ${f((x.market_cap || 0) / 1e8)}억`];
}
module.exports = { TOP, LIQ_CAP, LIQ_AMT, DIP_HI, DIP_LO, poolOk, flipOf, table, gate, score, reasons };
