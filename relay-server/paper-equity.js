'use strict';
/* 가상 계좌 자산 추이(2026-12-13, 가상매매 고도화 1단계 「한눈에 보는 계좌」)
   가상 원금(표시용) + 체결 장부 + 일별 종가로 날마다 장 마감 총자산을 다시 셈한다. 새 테이블 없이 계산만 하고 하루 단위로 캐시.
   - 예수금 = 원금 + Σ매도(금액−수수료) − Σ매수(금액+수수료)   (수수료는 체결 행의 fee: 매도는 거래세 포함 추정치)
   - 보유 평가 = 그날까지 체결로 남은 수량 × 그날(또는 그 전 가장 가까운) 종가. 종가는 주식(daily_price)·ETF(etf_daily)
   - 최대 낙폭(MDD) = 장 마감 총자산이 그때까지의 최고점에서 가장 많이 떨어진 비율
   - 코스피 비교는 첫 체결 전날 종가 기준 */

const DAY = ts => new Date(ts + 9 * 3600e3).toISOString().slice(0, 10);   // KST 날짜

/* 순수 계산: fills 는 { ts(ms), code, side, qty, amount, fee } · closes 는 { code, trade_date, close } · kospi 는 { trade_date, index_close } */
function computeEquity({ capital, fills, closes, kospi, today, live }) {
  const cap = +capital || 0;
  const fl = (fills || []).filter(f => f && f.qty > 0).slice().sort((a, b) => a.ts - b.ts);
  if (!cap) return { ok: false, error: 'no capital' };
  const startDay = fl.length ? DAY(fl[0].ts) : null;
  // 거래일: 코스피 일봉 날짜(첫 체결일 이후) + 오늘(장중 값, live 가 있을 때)
  const kp = (kospi || []).filter(r => r && r.trade_date && +r.index_close > 0).map(r => ({ d: String(r.trade_date).slice(0, 10), v: +r.index_close })).sort((a, b) => a.d < b.d ? -1 : 1);
  const days = kp.filter(r => startDay && r.d >= startDay).map(r => r.d);
  if (today && live && startDay && today >= startDay && !days.includes(today)) days.push(today);
  const base = startDay ? [...kp].reverse().find(r => r.d < startDay) : null;   // 코스피 비교 기준(첫 체결 전날 종가)
  const px = new Map();   // code -> [[d, close]] 날짜순
  for (const r of closes || []) {
    const c = +r.close; if (!(c > 0)) continue;
    const a = px.get(r.code) || []; a.push([String(r.trade_date).slice(0, 10), c]); px.set(r.code, a);
  }
  for (const a of px.values()) a.sort((x, y) => x[0] < y[0] ? -1 : 1);
  const closeOn = (code, d) => { const a = px.get(code); if (!a) return null; let v = null; for (const [k, c] of a) { if (k > d) break; v = c; } return v; };

  let cash = cap, fees = 0, i = 0, peak = cap, mdd = 0, mddDay = null;
  const qty = new Map(), last = new Map(), series = [], missing = new Set();
  for (const d of days) {
    for (; i < fl.length && DAY(fl[i].ts) <= d; i++) {
      const f = fl[i], fee = +f.fee || 0;
      fees += fee;
      if (f.side === 'buy') { cash -= f.amount + fee; qty.set(f.code, (qty.get(f.code) || 0) + f.qty); }
      else { cash += f.amount - fee; qty.set(f.code, (qty.get(f.code) || 0) - f.qty); }
      last.set(f.code, f.amount / f.qty);
    }
    let hold = 0;
    for (const [code, q] of qty) {
      if (q <= 0) continue;
      let p = d === today && live && live[code] > 0 ? live[code] : closeOn(code, d);
      if (!(p > 0)) { p = last.get(code) || 0; missing.add(code); }   // 종가가 없으면 마지막 체결가(표시만, missing 으로 알림)
      hold += q * p;
    }
    const eq = cash + hold;
    if (eq > peak) peak = eq;
    const dd = peak > 0 ? eq / peak - 1 : 0;
    if (dd < mdd) { mdd = dd; mddDay = d; }
    const k = kp.find(r => r.d === d);
    series.push({ d, equity: Math.round(eq), cash: Math.round(cash), hold: Math.round(hold), dd: +(dd * 100).toFixed(2), kospi: k ? k.v : null });
  }
  const lastRow = series[series.length - 1];
  const lastK = [...series].reverse().find(r => r.kospi != null);
  return {
    ok: true, capital: cap, startDay, days: series.length,
    equity: lastRow ? lastRow.equity : cap, ret: lastRow ? +((lastRow.equity / cap - 1) * 100).toFixed(2) : 0,
    mdd: +(mdd * 100).toFixed(2), mddDay, peak: Math.round(peak), fees: Math.round(fees),
    kospiBase: base ? base.v : null, kospiRet: base && lastK ? +((lastK.kospi / base.v - 1) * 100).toFixed(2) : null,
    missing: [...missing], series,
  };
}

/* 서버용: 장부·종가를 읽어 계산하고 (날짜·체결 수) 기준으로 캐시. 장중에는 보유 종목 현재가를 오늘 값으로 씀 */
function createEquity({ sbGet, now, capital, table = 'paper', livePx }) {
  let cache = null;
  return async function equity() {
    const t = now ? now() : Date.now(), today = DAY(t);
    try {
      const fl = await sbGet(`${table}_fills?select=ts,code,side,qty,amount,fee&order=ts.asc&limit=20000`);
      const fills = fl.map(r => ({ ts: Date.parse(r.ts), code: r.code, side: r.side, qty: +r.qty, amount: +r.amount, fee: +r.fee || 0 }));
      const live = livePx ? await livePx().catch(() => null) : null;
      const key = `${today}|${fills.length}|${fills.reduce((a, f) => a + f.fee, 0).toFixed(0)}`;
      if (cache && cache.key === key && t - cache.at < 60000) return cache.v;   // 같은 날·같은 장부면 1분 캐시(현재가 반영 주기)
      if (!fills.length) { const v = computeEquity({ capital, fills: [], closes: [], kospi: [], today }); cache = { key, at: t, v }; return v; }
      const start = DAY(fills[0].ts), from = new Date(Date.parse(start) - 14 * 86400e3).toISOString().slice(0, 10);
      const codes = [...new Set(fills.map(f => f.code))].filter(c => /^[0-9A-Z]{6}$/.test(c));
      const inList = `in.(${codes.join(',')})`;
      const [dp, etf, kospi] = await Promise.all([
        codes.length ? sbGet(`daily_price?select=code,trade_date,close&code=${inList}&trade_date=gte.${from}&order=trade_date.asc&limit=50000`).catch(() => []) : [],
        codes.length ? sbGet(`etf_daily?select=code,trade_date,close&code=${inList}&trade_date=gte.${from}&order=trade_date.asc&limit=50000`).catch(() => []) : [],
        sbGet(`market_daily?select=trade_date,index_close&market=eq.KOSPI&trade_date=gte.${from}&order=trade_date.asc&limit=2000`).catch(() => []),
      ]);
      const v = computeEquity({ capital, fills, closes: [...dp, ...etf], kospi, today, live });
      cache = { key, at: t, v };
      return v;
    } catch (e) { console.warn(`[${table}] 자산 추이 실패:`, e && e.message); return { ok: false, status: 502, error: '자산 추이를 만들지 못했습니다' }; }
  };
}

module.exports = { computeEquity, createEquity, DAY };
