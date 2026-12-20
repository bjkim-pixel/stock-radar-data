'use strict';
/* 2026-12-20 전송량 절감 — 관찰 목록용 이력 캐시가 예전 조회와 똑같은 결과를 내면서 새 날짜만 읽는지 */
const test = require('node:test');
const assert = require('node:assert/strict');
const { createHistCache, TABLES, weekOf } = require('../hist-cache');

const addDays = (d, n) => { const x = new Date(`${d}T00:00:00Z`); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };

/* 가짜 DB: PostgREST 처럼 select·code=in·trade_date 범위·order·limit/offset 을 해석한다 */
function fakeDb() {
  const db = { daily_price: [], daily_flow: [] };
  const calls = [];
  let rowsOut = 0;
  function query(path) {
    const [tbl, qs] = path.split('?');
    const p = new URLSearchParams(qs.replace(/\(/g, '%28').replace(/\)/g, '%29'));
    const sel = p.get('select').split(',');
    const codes = new Set(p.get('code').replace(/^in\.\(|\)$/g, '').split(','));
    let rows = db[tbl].filter(r => codes.has(r.code));
    for (const v of p.getAll('trade_date')) {
      const [op, d] = [v.slice(0, v.indexOf('.')), v.slice(v.indexOf('.') + 1)];
      rows = rows.filter(r => op === 'gte' ? r.trade_date >= d : op === 'lte' ? r.trade_date <= d : op === 'lt' ? r.trade_date < d : op === 'eq' ? r.trade_date === d : true);
    }
    const close = p.get('close'); if (close === 'gt.0') rows = rows.filter(r => r.close != null && r.close > 0);
    rows = rows.slice().sort((a, b) => (a.code < b.code ? -1 : a.code > b.code ? 1 : a.trade_date < b.trade_date ? -1 : a.trade_date > b.trade_date ? 1 : 0));
    const lim = +p.get('limit') || 1e9, off = +p.get('offset') || 0;
    return rows.slice(off, off + lim).map(r => { const o = {}; for (const k of sel) o[k] = r[k] === undefined ? null : r[k]; return o; });
  }
  async function pages(path, max = 12) {
    const out = [];
    for (let off = 0; off < max * 1000; off += 1000) {
      const part = query(`${path}&limit=1000&offset=${off}`);
      calls.push(path); rowsOut += part.length;
      out.push(...part);
      if (part.length < 1000) break;
    }
    return out;
  }
  return { db, pages, query, calls, rowsOut: () => rowsOut, reset: () => { calls.length = 0; rowsOut = 0; } };
}

// 평일만 이어지는 일봉. 일부러 빈 값(null)·주말 중복 행도 섞는다
function seed(f, codes, from, to) {
  let d = from, k = 0;
  while (d <= to) {
    const dow = new Date(`${d}T00:00:00Z`).getUTCDay();
    if (dow !== 0 && dow !== 6) for (const c of codes) addDay(f, c, d, k);
    if (dow === 0 && k % 3 === 0) addDay(f, codes[0], d, k);   // 일요일 중복 행(소비 쪽이 버림)
    d = addDays(d, 1); k++;
  }
}
function addDay(f, c, d, k) {
  const base = 1000 + (+c.slice(-2)) * 10 + k;
  f.db.daily_price.push({ code: c, trade_date: d, open: base, high: base + 5, low: base - 5, close: k % 17 === 0 ? null : base + 1, volume: k % 11 === 0 ? 0 : 1000 + k,
    trade_amount: (base + 1) * 1e6, weight_per_share: k % 13 === 0 ? null : 0.3 + (k % 7) / 10, market_cap: 1e12 + k * 1e9 });
  f.db.daily_flow.push({ code: c, trade_date: d, individual_net: k % 9 === 0 ? null : (k % 2 ? -1 : 1) * k * 1e6 });
}
const ref = (f, table, codes, histD, endD) => f.query(`${table}?select=code,trade_date,${TABLES[table].join(',')}&code=in.(${codes.join(',')})&trade_date=gte.${histD}&trade_date=lte.${endD}&order=code.asc,trade_date.asc&limit=1000000&offset=0`);

const CODES = ['000010', '000020', '000030', '000040', '000050'];

test('첫 호출은 예전 조회와 똑같은 결과(값·빈 값·순서)', async () => {
  const f = fakeDb(); seed(f, CODES, '2026-05-01', '2026-12-18');
  let today = '2026-12-21';
  const hc = createHistCache({ pages: f.pages, kstDate: () => today });
  for (const t of ['daily_price', 'daily_flow']) {
    const got = await hc.rows(t, CODES, '2026-06-20', '2026-12-18');
    assert.deepEqual(got, ref(f, t, CODES, '2026-06-20', '2026-12-18'));
  }
});

test('다음 날부터는 새 날짜 + 최근 10일만 읽고, 결과는 예전과 같다', async () => {
  const f = fakeDb(); seed(f, CODES, '2026-05-01', '2026-12-18');
  let today = '2026-12-21';   // 월요일
  const hc = createHistCache({ pages: f.pages, kstDate: () => today });
  await hc.rows('daily_price', CODES, '2026-06-20', '2026-12-18');
  const fullRows = f.rowsOut();
  let lastEnd = '2026-12-18';
  for (const [t, prev] of [['2026-12-22', '2026-12-21'], ['2026-12-23', '2026-12-22'], ['2026-12-24', '2026-12-23']]) {
    seed(f, CODES, prev, prev); today = t;
    f.reset();
    const histD = addDays(t, -184);
    const got = await hc.rows('daily_price', CODES, histD, prev);
    assert.deepEqual(got, ref(f, 'daily_price', CODES, histD, prev), `${t} 결과가 예전과 다름`);
    assert.equal(f.calls.length, 1, '한 번만 조회');
    assert.match(f.calls[0], new RegExp(`trade_date=gte\\.${addDays(lastEnd, -10)}&trade_date=lte\\.${prev}`), '직전 끝 날짜의 10일 전부터 겹쳐 읽기');
    lastEnd = prev;
    assert.ok(f.rowsOut() < fullRows / 10, `읽은 줄 ${f.rowsOut()} — 전체 ${fullRows}의 10% 미만이어야`);
  }
});

test('같은 날 다시 부르면 DB를 읽지 않는다(30분 캐시가 풀려도)', async () => {
  const f = fakeDb(); seed(f, CODES, '2026-05-01', '2026-12-18');
  const hc = createHistCache({ pages: f.pages, kstDate: () => '2026-12-21' });
  await hc.rows('daily_price', CODES, '2026-06-20', '2026-12-18');
  f.reset();
  const got = await hc.rows('daily_price', CODES, '2026-06-20', '2026-12-18');
  assert.equal(f.calls.length, 0);
  assert.deepEqual(got, ref(f, 'daily_price', CODES, '2026-06-20', '2026-12-18'));
});

test('최근 10일 안의 정정·삭제는 다음 날 반영된다', async () => {
  const f = fakeDb(); seed(f, CODES, '2026-05-01', '2026-12-18');
  let today = '2026-12-21';
  const hc = createHistCache({ pages: f.pages, kstDate: () => today });
  await hc.rows('daily_price', CODES, '2026-06-20', '2026-12-18');
  const r = f.db.daily_price.find(x => x.code === '000030' && x.trade_date === '2026-12-16'); r.close = 77777; r.volume = null;   // 종가 정정
  f.db.daily_price = f.db.daily_price.filter(x => !(x.code === '000040' && x.trade_date === '2026-12-17'));   // 잘못 들어간 행 삭제
  seed(f, CODES, '2026-12-21', '2026-12-21'); today = '2026-12-22';
  const got = await hc.rows('daily_price', CODES, '2026-06-21', '2026-12-21');
  assert.deepEqual(got, ref(f, 'daily_price', CODES, '2026-06-21', '2026-12-21'));
  assert.equal(got.find(x => x.code === '000030' && x.trade_date === '2026-12-16').close, 77777);
});

test('더 오래된 이력이 필요하면 앞쪽 모자란 구간만 읽는다', async () => {
  const f = fakeDb(); seed(f, CODES, '2026-03-01', '2026-12-18');
  const hc = createHistCache({ pages: f.pages, kstDate: () => '2026-12-21' });
  await hc.rows('daily_price', CODES, '2026-08-01', '2026-12-18');   // 눌림목(짧은 이력) 먼저
  f.reset();
  const got = await hc.rows('daily_price', CODES, '2026-06-01', '2026-12-18');   // 매물대 공백(긴 이력)
  assert.deepEqual(got, ref(f, 'daily_price', CODES, '2026-06-01', '2026-12-18'));
  assert.equal(f.calls.length, 1);
  assert.match(f.calls[0], /trade_date=gte\.2026-06-01&trade_date=lt\.2026-08-01/);
});

test('처음 보는 종목만 전체로 읽고, 섞여 있어도 결과는 같다', async () => {
  const f = fakeDb(); seed(f, [...CODES, '000060', '000070'], '2026-05-01', '2026-12-18');
  const hc = createHistCache({ pages: f.pages, kstDate: () => '2026-12-21' });
  await hc.rows('daily_price', CODES.slice(0, 3), '2026-06-20', '2026-12-18');
  f.reset();
  const cs = ['000020', '000060', '000070'];
  const got = await hc.rows('daily_price', cs, '2026-06-20', '2026-12-18');
  assert.deepEqual(got, ref(f, 'daily_price', cs, '2026-06-20', '2026-12-18'));
  assert.equal(f.calls.length, 1);
  assert.match(f.calls[0], /code=in\.\(000060,000070\)/);
});

test('새 주(월요일)가 되면 전체를 다시 읽는다', async () => {
  const f = fakeDb(); seed(f, CODES, '2026-05-01', '2026-12-25');
  let today = '2026-12-25';   // 금요일
  const hc = createHistCache({ pages: f.pages, kstDate: () => today });
  await hc.rows('daily_price', CODES, '2026-06-20', '2026-12-24');
  const old = f.db.daily_price.find(x => x.code === '000010' && x.trade_date === '2026-07-01'); old.close = 1;   // 10일보다 오래된 정정
  today = '2026-12-28'; f.reset();
  const got = await hc.rows('daily_price', CODES, '2026-06-27', '2026-12-25');
  assert.deepEqual(got, ref(f, 'daily_price', CODES, '2026-06-27', '2026-12-25'));
  assert.match(f.calls[0], /trade_date=gte\.2026-06-27&trade_date=lte\.2026-12-25/);
  assert.equal(weekOf('2026-12-28'), '2026-12-28'); assert.equal(weekOf('2027-01-03'), '2026-12-28');
});

test('매물대 공백처럼 close=gt.0 으로 거른 결과도 예전 조회와 같다', async () => {
  const f = fakeDb(); seed(f, CODES, '2026-05-01', '2026-12-18');
  const hc = createHistCache({ pages: f.pages, kstDate: () => '2026-12-21' });
  const got = (await hc.rows('daily_price', CODES, '2026-06-14', '2026-12-18')).filter(r => r.close != null && +r.close > 0);
  const old = f.query(`daily_price?select=code,trade_date,high,close,trade_amount,market_cap&code=in.(${CODES.join(',')})&trade_date=gte.2026-06-14&trade_date=lte.2026-12-18&close=gt.0&order=code.asc,trade_date.asc&limit=1000000&offset=0`);
  assert.deepEqual(got.map(r => ({ code: r.code, trade_date: r.trade_date, high: r.high, close: r.close, trade_amount: r.trade_amount, market_cap: r.market_cap })), old);
});

test('같은 종목을 동시에 여러 번 불러도 결과가 깨지지 않는다', async () => {
  const f = fakeDb(); seed(f, CODES, '2026-05-01', '2026-12-18');
  let today = '2026-12-21';
  const slow = async (p, m) => { await new Promise(r => setTimeout(r, Math.random() * 5)); return f.pages(p, m); };
  const hc = createHistCache({ pages: slow, kstDate: () => today });
  await Promise.all([hc.rows('daily_price', CODES, '2026-06-20', '2026-12-18'), hc.rows('daily_price', CODES.slice(2), '2026-05-10', '2026-12-18'), hc.rows('daily_price', CODES, '2026-07-01', '2026-12-18')]);
  seed(f, CODES, '2026-12-21', '2026-12-21'); today = '2026-12-22';
  const rs = await Promise.all([hc.rows('daily_price', CODES, '2026-06-21', '2026-12-21'), hc.rows('daily_price', CODES, '2026-05-10', '2026-12-21')]);
  assert.deepEqual(rs[0], ref(f, 'daily_price', CODES, '2026-06-21', '2026-12-21'));
  assert.deepEqual(rs[1], ref(f, 'daily_price', CODES, '2026-05-10', '2026-12-21'));
});

test('조회 실패는 그대로 던지고 캐시를 망가뜨리지 않는다', async () => {
  const f = fakeDb(); seed(f, CODES, '2026-05-01', '2026-12-18');
  let fail = true;
  const hc = createHistCache({ pages: async (p, m) => { if (fail) throw new Error('net'); return f.pages(p, m); }, kstDate: () => '2026-12-21' });
  await assert.rejects(hc.rows('daily_flow', CODES, '2026-06-20', '2026-12-18'), /net/);
  fail = false;
  assert.deepEqual(await hc.rows('daily_flow', CODES, '2026-06-20', '2026-12-18'), ref(f, 'daily_flow', CODES, '2026-06-20', '2026-12-18'));
});
