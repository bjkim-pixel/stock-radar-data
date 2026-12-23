'use strict';
/* 전략 "외국인 매집 바스켓"(2026-12-23, 사용자 승인 · 국면 전략 ④를 자동매매로 옮김) — 순수 계산
   ① 종목: 시총 2조 이하 · 20일 평균 거래대금 30억 이상 중 외국인 20거래일 누적 순매수 ÷ 시총 상위 15 (저녁 계산 sw_basket, 어제까지 수급)
   ② 교체: 5거래일마다 15:10 에 새로 든 종목 매수 → 15:15 에 순위에서 빠진 종목 매도. 남은 종목은 그대로 둠(금액 재조정 없음)
      교체일이 아니어도 주문 실패 등으로 15종목이 안 되면 모자란 만큼만 다음 거래일 15:10 에 채움
   ③ 인버스: 코스피200이 60일선 아래면 KODEX 인버스를 바스켓과 같은 금액으로 보유, 위로 올라오면 15:15 정리(매일 확인)
   ④ 손절·익절 없음 — 엔진용 안전선 −30%(종가 마감)만
   모의 계산(주문 방식 그대로, 비용 0.25%, 최대 투입액 대비, 시작일 5가지 평균):
     2025-09~2026-07 +42%(최대 하락 −20%) · 2026-08-03~11-09 +17%(−8%, 이 구간에서 고른 규칙) · 2026-11-10~12-23 +7.5%(−3%) */
const DEF = { fbN: 15, fbEvery: 5, fbHedge: true, fbChgMax: 28, fbMaDays: 60, fbSafetyPct: 30, fbHedgeCode: '114800', fbHedgeMax: 4800000 };   // 인버스 한 번 주문 상한: 엔진의 1회 주문 한도(500만원) 안쪽
/* 교체일인가: 마지막 교체 뒤 every 거래일이 지났거나(없으면 처음), 바스켓이 비어 있으면 */
function due({ last, date, held, every = DEF.fbEvery, between }) {
  if (!last || !held) return { due: true, left: 0 };
  const n = between(last, date);
  return { due: n >= every, left: Math.max(0, every - n) };
}
/* list = 순위순 [{c,n,...}] · mine = 이 전략이 든 코드 · other = 다른 전략이 든 코드 · chg(code) = 오늘 등락률(시세 없으면 null)
   → keep(계속 보유) · buy(새로 매수, 순위순) · out(건너뛴 종목과 이유) */
function choose({ list, mine, other, chg, price = () => 0, perStock = Infinity, n = DEF.fbN, chgMax = DEF.fbChgMax }) {
  const keep = [], buy = [], out = [];
  for (const x of list || []) {
    if (keep.length + buy.length >= n) break;
    if (mine.has(x.c)) { keep.push(x.c); continue; }
    const g = chg(x.c), why = other.has(x.c) ? '다른 전략이 보유 중' : g == null ? '시세 없음' : g >= chgMax ? `오늘 +${g.toFixed(1)}%(상한가 근처)` : price(x.c) > perStock * 0.99 ? '1주 값이 종목당 금액보다 큼' : null;
    if (why) out.push({ x, why }); else buy.push(x);
  }
  return { keep, buy, out };
}
/* 빈자리 채우기(2026-12-23): 교체일이 아니어도 보유가 n 개보다 적으면 모자란 만큼만 순위순으로 산다(팔지는 않음).
   skip = 지난 교체 뒤 들고 있다가 없어진 종목(직접 팔았거나 안전선에 닿음) — 같은 종목을 되사지 않음 */
function refill({ list, mine, skip, n = DEF.fbN, ...rest }) {
  const need = n - mine.size; if (!(need > 0)) return { buy: [], out: [] };
  const r = choose({ ...rest, list: (list || []).filter(x => !mine.has(x.c) && !skip.has(x.c)), mine: new Set(), n: need });
  return { buy: r.buy, out: r.out };
}
/* 지난 교체일 기록 → 되사지 않을 종목: 보유하기로 한 종목(keep) 중 지금 없는 것에서, 그날 주문이 실패해 한 번도 못 산 것은 뺀다 */
const NOT_BOUGHT = ['skipped', 'failed', 'rejected', 'cancelled', 'intent'];
function goneOf({ keep, buy, orders }, held) {
  const miss = c => (buy || []).includes(c) && (!(orders || {})[c] || NOT_BOUGHT.includes(orders[c].st));
  return new Set((keep || []).filter(c => !held.has(c) && !miss(c)));
}
module.exports = { DEF, due, choose, refill, goneOf };
