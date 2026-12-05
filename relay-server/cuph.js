'use strict';
/* 주도주 컵앤핸들(전략 H, 2026-12-05 · 337~340 백테스트) — 순수 계산(네트워크·DB 없음)
   대기업이 아니라 "시장이 몰리는 종목"을 노린다: 거래대금·무게/주식수가 아주 큰 기준봉(시장의 관심이 폭발한 날)이 나온 뒤,
   세력이 일부러 가격을 눌러 개인을 털어내는 가짜하락(기준봉 종가 아래로 chDipPct% 이상) → 다시 기준봉 종가 위로 회복하면서
   무게/주식수·거래대금이 다시 붙는 날(컵의 오른쪽 입술·손잡이 돌파) 15:10 에 산다.
   기준봉 = 양봉 · 몸통(시가 대비) ≥ chBodyPct% · 종가가 고저폭 위쪽 50% 이상 · 무게/주식수 ≥ chWMin · 거래대금 ≥ chAmtEok억이면서 직전 20일 평균의 chAmtX배 이상
   무장   = 기준봉 뒤 chWin 거래일 안 · 종가가 기준봉 종가 −chDipPct% 아래로 내려간 적 있음 · 저가가 −chDipMax% 밑으로 깨진 적 없음 · 아직 신호가 안 난 상태
   매수   = 오늘 현재가 > 기준봉 종가(+chChasePct% 이내) · 오늘 무게/주식수 ≥ chW2 · 오늘 거래대금 ≥ chA2Eok억 · 시장 상태 점수 ≥ chMrMin(전날)
   매도   = 손절: 가짜하락 저점 −2%(매수가 −chStopCap% 보다 깊으면 그 값) · +10% 도달 뒤 고점 대비 10% 내리면 전량(트레일링) · chHoldDays 거래일 시간 청산
   백테스트(2025-09~2026-12, 15:10 진입, 시장 점수 40↑): 36건 · 승률 50% · 평균 +23% · 손익비 4.9 — 다만 큰 수익 몇 건이 성과를 끌고(상위 5건 제외 시 손익비 1.4),
   하락장(2026-06~)에는 신호가 거의 없거나 손실. 그래서 시장 점수로 쉬고, 신호가 적은 대신 한 번 크게 먹는 구조다. */

const DEF = Object.freeze({ chWMin: 3, chAmtEok: 1000, chBodyPct: 5, chClosePos: 50, chAmtX: 2.5, chWin: 40, chDipPct: 8, chDipMax: 40,
  chW2: 0.3, chA2Eok: 300, chChasePct: 15, chStopCap: 15, chHoldDays: 60, chMrMin: 40 });
const EOK = 1e8;

/* hist[i] 가 기준봉인지. hist = 한 종목 일봉 오름차순 [{d,o,h,l,c,a,w}] */
function isBar(hist, i, P = {}) {
  const o = { ...DEF, ...P }, x = hist[i];
  if (!x || !(x.o > 0 && x.c > x.o && x.h > x.l)) return false;
  if (!(x.w >= o.chWMin && x.a >= o.chAmtEok * EOK)) return false;
  if ((x.c / x.o - 1) * 100 < o.chBodyPct || (x.c - x.l) / (x.h - x.l) * 100 < o.chClosePos) return false;
  const pv = hist.slice(Math.max(0, i - 20), i);
  if (pv.length < 10) return false;
  return x.a >= o.chAmtX * pv.reduce((s, y) => s + (+y.a || 0), 0) / pv.length;
}

/* 하루 일봉이 "회복 + 무게 재돌파" 신호인지(백테스트와 같은 판정, 종가 기준) */
const sigDay = (x, R, o) => x.c > R && x.w >= o.chW2 && x.a >= o.chA2Eok * EOK;

/* 어제까지 일봉으로 본 관찰 상태. 반환: 기준봉마다 { i, d, R(기준봉 종가), w, aEok, body, age(오늘 = 기준봉 + age 거래일), dipped, dipLow, minGapPct, stage }
   stage: 'dip'(가짜하락 중) · 'near'(기준가 −5% 이내까지 회복) · 'wait'(아직 −chDipPct% 눌림 전) — 무효(너무 깊음·이미 신호·기간 지남)는 빼고 반환 */
function setups(hist, P = {}) {
  const o = { ...DEF, ...P }, n = (hist || []).length, out = [];
  for (let i = Math.max(0, n - o.chWin); i < n; i++) {
    if (!isBar(hist, i, o)) continue;
    const b = hist[i], R = b.c;
    let minL = Infinity, dipped = false, dead = false;
    for (let j = i + 1; j < n; j++) {
      const x = hist[j];
      minL = Math.min(minL, x.l > 0 ? x.l : x.c);
      if (minL < R * (1 - o.chDipMax / 100)) { dead = true; break; }
      if (x.c <= R * (1 - o.chDipPct / 100)) dipped = true;
      if (dipped && sigDay(x, R, o)) { dead = true; break; }   // 이미 신호가 났던 기준봉(그날 못 샀으면 끝)
    }
    if (dead) continue;
    const age = n - i;   // 오늘이 기준봉 다음 age 번째 거래일
    if (age < 2 || age > o.chWin) continue;
    const last = hist[n - 1].c, gap = (last / R - 1) * 100;
    out.push({ i, d: b.d, R, o: b.o, w: b.w, aEok: b.a / EOK, body: (b.c / b.o - 1) * 100, age, dipped, dipLow: minL === Infinity ? null : minL,
      minGapPct: minL === Infinity ? null : (minL / R - 1) * 100, lastGapPct: gap, stage: !dipped ? 'wait' : gap >= -5 ? 'near' : 'dip' });
  }
  return out;
}

/* 한 종목에서 오늘 매수 판단에 쓸 기준봉 하나: 눌림이 끝난(dipped) 것 중 무게가 가장 큰 것 */
function bestSetup(list) {
  const a = (list || []).filter(x => x.dipped);
  return a.length ? a.reduce((m, x) => (x.w > m.w ? x : m)) : null;
}

/* 오늘 장중 시세로 매수 조건 확인. q = {price, open, changePct, vol, amt} · shares = 상장주식수(어제 시총÷종가) */
function evaluate(s, q, shares, P = {}) {
  const o = { ...DEF, ...P }, fails = [];
  if (!s || !q || !(q.price > 0)) return { pass: false, fails: ['시세 없음'], m: {} };
  const gap = (q.price / s.R - 1) * 100, wNow = shares > 0 && q.vol > 0 ? (+q.changePct || 0) * q.vol / shares : null;
  const m = { gap, wNow, amtEok: (q.amt || 0) / EOK, R: s.R };
  if (!s.dipped) fails.push(`아직 가짜하락 전(기준봉 종가 −${o.chDipPct}% 아래로 내려간 적 없음)`);
  if (!(q.price > s.R)) fails.push(`기준봉 종가 ${Math.round(s.R).toLocaleString('ko-KR')}원 아직 못 되찾음(${gap >= 0 ? '+' : ''}${gap.toFixed(1)}%)`);
  else if (gap > o.chChasePct) fails.push(`이미 기준봉 종가 +${gap.toFixed(1)}%(추격 한도 +${o.chChasePct}%)`);
  if (s.dipLow > 0 && q.low > 0 && q.low < s.R * (1 - o.chDipMax / 100)) fails.push(`오늘 저가가 기준봉 종가 −${o.chDipMax}% 밑`);
  if (wNow == null) fails.push('무게/주식수 계산 불가(상장주식수·거래량 없음)');
  else if (wNow < o.chW2) fails.push(`오늘 무게/주식수 ${(wNow * 100).toFixed(0)}% (기준 ${(o.chW2 * 100).toFixed(0)}%↑)`);
  if (!((q.amt || 0) >= o.chA2Eok * EOK)) fails.push(`오늘 거래대금 ${Math.round((q.amt || 0) / EOK)}억 (기준 ${o.chA2Eok}억↑)`);
  return { pass: !fails.length, fails, m };
}

/* 손절가: 가짜하락 저점 −2%, 단 매수가 −chStopCap% 보다 깊으면 그 값 */
function stopOf(s, price, P = {}) {
  const o = { ...DEF, ...P };
  const a = s && s.dipLow > 0 ? s.dipLow * 0.98 : 0, cap = price * (1 - o.chStopCap / 100);
  return Math.max(a, cap);
}

/* 점수: 기준봉 무게(로그) · 기준봉 거래대금 · 오늘 무게 · 기준가 근처일수록(추격 적을수록) */
function score(s, m) {
  const lw = Math.log10(Math.max(1, s.w * 100)), la = Math.log10(Math.max(1, s.aEok)), ln = Math.log10(Math.max(1, (m.wNow || 0) * 100));
  const total = Math.round((lw * 30 + la * 20 + ln * 15 + Math.max(0, 10 - (m.gap || 0)) * 2) * 10) / 10;
  return { total, ratio: 0, parts: { lw, la, ln } };
}

function reasons(s, m, P = {}) {
  const o = { ...DEF, ...P }, f = v => Math.round(v).toLocaleString('ko-KR');
  return [
    `기준봉 ${s.d.slice(5)}: 무게/주식수 ${f(s.w * 100)}% · 거래대금 ${f(s.aEok)}억 · 양봉 +${s.body.toFixed(1)}% (시장의 관심이 몰린 날)`,
    `가짜하락: 기준봉 종가 ${f(s.R)}원 → 저점 ${s.dipLow ? f(s.dipLow) : '–'}원(${s.minGapPct != null ? s.minGapPct.toFixed(1) : '–'}%) · ${s.age}거래일째`,
    `오늘 회복 돌파: 기준봉 종가 대비 ${m.gap >= 0 ? '+' : ''}${(m.gap || 0).toFixed(1)}% · 무게/주식수 ${f((m.wNow || 0) * 100)}% · 거래대금 ${f(m.amtEok || 0)}억`,
    `매도: 손절 = 가짜하락 저점 −2%(최대 −${o.chStopCap}%) · +10% 뒤 고점 대비 10% 내리면 전량 · ${o.chHoldDays}거래일 시간 청산`,
  ];
}

module.exports = { DEF, isBar, sigDay, setups, bestSetup, evaluate, stopOf, score, reasons };
