'use strict';
/* 일봉·개인 순매수 이력 메모리 캐시 (2026-12-20 · Supabase 전송량 절감, bj 승인 "1·2·3 모두 진행"의 3번)

   자동매매 관찰 목록(눌림목 pb · 매물대 공백 oh · 컵앤핸들 chc)은 아침마다 후보 종목의 과거 130~190일 일봉을
   통째로 다시 읽었다(거래일마다 daily_price 약 26만 줄 + daily_flow 약 18만 줄).
   이 모듈은 한 번 읽은 이력을 종목별로 메모리에 두고, 다음 날부터는
     - 새 날짜까지 늘어난 부분 + 최근 OVERLAP_DAYS(10일)만 다시 읽고(늦은 정정·재수집 반영),
     - 더 오래된 이력이 필요하면 모자란 앞쪽 구간만 읽는다.
   결과는 예전 조회(`${table}?select=code,trade_date,...&code=in.(...)&trade_date=gte.&trade_date=lte.&order=code.asc,trade_date.asc`)와
   같은 모양·같은 값·같은 순서(종목 안 날짜 오름차순)의 객체 배열이다. 값은 숫자로, 빈 값은 null 그대로 돌려준다.

   전체를 다시 읽는 때: 서버 재시작(배포·휴면 뒤 깨어남), 주가 바뀜(KST 월요일 기준 새 주), 처음 보는 종목.
   메모리: 종목당 날짜 1개 = 작은 숫자 배열 1개(daily_price 약 0.1KB) → 2천 종목 × 130일 ≈ 25~30MB.
*/
const OVERLAP_DAYS = 10;

const TABLES = Object.freeze({
  daily_price: ['open', 'high', 'low', 'close', 'volume', 'trade_amount', 'weight_per_share', 'market_cap'],
  daily_flow: ['individual_net'],
});

const addDays = (d, n) => { const x = new Date(`${d}T00:00:00Z`); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };
const d2i = d => +String(d).slice(0, 10).replace(/-/g, '');
const i2d = i => { const s = String(i); return `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}`; };
const weekOf = date => { const x = new Date(`${date}T00:00:00Z`); const dow = (x.getUTCDay() + 6) % 7; x.setUTCDate(x.getUTCDate() - dow); return x.toISOString().slice(0, 10); };   // 그 주 월요일
const toNum = v => (v == null || v === '' ? NaN : +v);
const fromNum = v => (Number.isNaN(v) ? null : v);

function createHistCache({ pages, kstDate, log = () => {}, maxPages = 12 }) {
  // tables[table] = { week, codes: Map(code -> { from:int, to:int, rows: [[dateInt, v1, v2, ...], ...] }) }
  const tables = {};
  const stat = { full: 0, delta: 0, gap: 0, rowsFetched: 0, served: 0 };

  function store(table) {
    const wk = weekOf(kstDate());
    let t = tables[table];
    if (!t || t.week !== wk) { if (t) log(`[hist-cache] ${table}: 새 주(${wk}) — 이력 다시 읽기`); t = tables[table] = { week: wk, codes: new Map() }; }
    return t;
  }

  async function fetchRange(table, codes, a, b, lt) {
    const cols = TABLES[table];
    const range = lt ? `trade_date=gte.${a}&trade_date=lt.${b}` : `trade_date=gte.${a}&trade_date=lte.${b}`;
    const rows = await pages(`${table}?select=code,trade_date,${cols.join(',')}&code=in.(${codes.join(',')})&${range}&order=code.asc,trade_date.asc`, maxPages);
    stat.rowsFetched += rows.length;
    const by = new Map();
    for (const r of rows) {
      let arr = by.get(r.code); if (!arr) by.set(r.code, arr = []);
      const x = new Array(cols.length + 1); x[0] = d2i(r.trade_date);
      for (let j = 0; j < cols.length; j++) x[j + 1] = toNum(r[cols[j]]);
      arr.push(x);
    }
    return by;
  }

  // 받은 구간 [a, b](정수 날짜, 양끝 포함)의 행으로 그 구간을 갈아 끼움 — 같은 구간을 두 번 넣어도 결과가 같다(동시 호출 안전)
  function merge(c, a, b, fresh) {
    const keep = c.rows.filter(x => x[0] < a || x[0] > b);
    c.rows = keep.concat(fresh || []).sort((p, q) => p[0] - q[0]);
    c.from = c.from == null ? a : Math.min(c.from, a);
    c.to = c.to == null ? b : Math.max(c.to, b);
  }

  /* 예전 pbPages(`${table}?select=code,trade_date,<표의 열>&code=in.(codes)&trade_date=gte.histD&trade_date=lte.endD&order=code.asc,trade_date.asc`)와 같은 결과 */
  async function rows(table, codes, histD, endD) {
    if (!TABLES[table]) throw new Error(`hist-cache: 모르는 표 ${table}`);
    const t = store(table), H = d2i(histD), E = d2i(endD);
    const full = [], gap = [], delta = [];
    for (const code of codes) {
      const c = t.codes.get(code);
      if (!c) { full.push(code); continue; }
      if (c.from > H) gap.push(code);
      if (c.to < E) delta.push(code);
    }
    if (full.length) {
      const by = await fetchRange(table, full, histD, endD);
      stat.full++; log(`[hist-cache] ${table} 전체 읽기 ${full.length}종목 ${histD}~${endD}`);
      for (const code of full) { let c = t.codes.get(code); if (!c) t.codes.set(code, c = { from: null, to: null, rows: [] }); merge(c, H, E, by.get(code)); }
    }
    if (gap.length) {
      // 모자란 앞쪽 구간 [histD, 가장 이른 from) — 종목마다 from이 다를 수 있어 가장 늦은 from까지 한 번에 받고 각자 겹치는 만큼만 넣는다
      const upTo = Math.max(...gap.map(code => t.codes.get(code).from));
      const by = await fetchRange(table, gap, histD, i2d(upTo), true);
      stat.gap++; log(`[hist-cache] ${table} 앞쪽 이력 ${gap.length}종목 ${histD}~${i2d(upTo)} 전`);
      for (const code of gap) { const c = t.codes.get(code); const b = d2i(addDays(i2d(c.from), -1)); if (b >= H) merge(c, H, b, (by.get(code) || []).filter(x => x[0] <= b)); }
    }
    if (delta.length) {
      // 새 날짜까지 + 최근 10일 다시(정정 반영). 시작점은 가장 이른 to 기준
      const minTo = Math.min(...delta.map(code => t.codes.get(code).to));
      const a = d2i(addDays(i2d(minTo), -OVERLAP_DAYS)) > H ? addDays(i2d(minTo), -OVERLAP_DAYS) : histD;
      const by = await fetchRange(table, delta, a, endD);
      stat.delta++; log(`[hist-cache] ${table} 새 날짜만 ${delta.length}종목 ${a}~${endD}`);
      for (const code of delta) merge(t.codes.get(code), d2i(a), E, by.get(code));
    }
    const cols = TABLES[table], out = [];
    for (const code of codes) {   // 부르는 쪽이 넘긴 종목 순서(= 예전 조회의 code.asc 순서)
      const c = t.codes.get(code); if (!c) continue;
      for (const x of c.rows) {
        if (x[0] < H || x[0] > E) continue;
        const r = { code, trade_date: i2d(x[0]) };
        for (let j = 0; j < cols.length; j++) r[cols[j]] = fromNum(x[j + 1]);
        out.push(r);
      }
    }
    stat.served += out.length;
    return out;
  }

  function info() {
    const o = { ...stat, tables: {} };
    for (const [k, t] of Object.entries(tables)) { let n = 0; for (const c of t.codes.values()) n += c.rows.length; o.tables[k] = { week: t.week, codes: t.codes.size, rows: n }; }
    return o;
  }
  return { rows, info, _tables: tables };
}

module.exports = { createHistCache, TABLES, OVERLAP_DAYS, weekOf };
