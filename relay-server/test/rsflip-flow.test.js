'use strict';
/* R/S Flip 저항의 지지 전환 추종(2026-12-30): 오늘의 종목 "R/S Flip" 표(상위 15)에 드는 종목을 15:10 시장가 매수(기본 매도계획 K · 손절 −5%),
   19:40 다시 보고 NXT 거래 종목만 추가 · 이미 보유한 종목은 겹쳐 사지 않음 · 이력(rsflip_hist)을 못 읽으면 사지 않음 */
const test = require('node:test');
const assert = require('node:assert/strict');
const ST = require('../auto-strategy');
const { createAuto } = require('../auto');
const { fakeDb, boot } = require('./paper-harness');
const MIN = 60e3, DAY = 86400e3;

const L = 9000;   // 저항선(60일 최고 종가) — 돌파 뒤 0.97L=8730 ~ 1.03L=9270 안에서 눌렸어야 함
async function rig({ histFail = false } = {}) {
  const db = fakeDb();
  const codes = ['111111', '222222', '333333', '444444', '555555', '666666', '777777', '888888'];
  for (const c of codes) db.t.stocks.set(c, { code: c, nxt_ok: c !== '333333', security_type: 'STOCK' });
  const c = await boot(db, {});
  const runs = {}, cfg = { main: { on: true, liveOn: true, perStockKrw: 1000000 } }, sent = [];
  const kst = () => { const d = new Date(c.st.clock + 9 * 3600e3); return { date: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() }; };
  const mkI = id => { const b = ST.BUILTIN.find(x => x.id === id); const v = ST.validate('intraday', { ...ST.defaults('intraday'), ...b.preset }); assert.ok(v.val, JSON.stringify(v.errs)); return { id, name: b.name, kind: 'intraday', version: 1, enabled: true, params: v.val, letter: 'R' }; };
  const I = mkI('rsflip-default');
  const C = { id: 'closing-default', version: 1, enabled: false, params: ST.defaults('closing') };
  I.T = ST.timesOf(I.params, C.params);
  const strategies = { pair: async () => ({ I, C, T: I.T }), actives: async () => ({ Is: I.enabled ? [I] : [], C }), list: async () => [I, C], byId: async id => (id === I.id ? I : null), isMissing: () => false };
  const date0 = kst().date, isWk = d => { const w = new Date(`${d}T00:00:00Z`).getUTCDay(); return w !== 0 && w !== 6; };
  const prevTD = d => { let x = Date.parse(d + 'T00:00:00Z') - DAY; while (!isWk(new Date(x).toISOString().slice(0, 10))) x -= DAY; return new Date(x).toISOString().slice(0, 10); };
  // 시세: [현재가, 오늘 저가, 거래대금]
  const Q = {
    '111111': [10000, 9300, 50e9],   // 통과: 돌파 12/15 · L 9000 · 눌림 저점 9100 → flip +11.1%
    '222222': [8950, 9100, 20e9],    // 15:10 에는 저항선 아래 → 저녁에 9300 으로 오르면 통과(+3.3%) · NXT 가능
    '333333': [8950, 9100, 20e9],    // 저녁에 9400 으로 오르면 표에 들지만 NXT 불가 → 저녁에 못 삼
    '444444': [10000, 9500, 5e8],    // 거래대금 5억(10억 미만) → 풀에서 빠짐
    '555555': [10000, 9500, 30e9],   // 돌파 뒤 저가가 0.97L 아래(8000) → 지지 붕괴로 탈락
    '666666': [10000, 9500, 30e9],   // 시총 500억(1,000억 미만) → 풀에서 빠짐
    '777777': [10000, 9500, 30e9],   // 돌파 이력 없음 → 탈락
    '888888': [10000, 9500, 30e9],   // 저항선 10000 인데 오늘 저가 9500 이 0.97L 아래 → 탈락
  };
  const cap = { '666666': 5e10 };
  const hist = codes.filter(x => x !== '777777').map(code => ({ code, bdate: '2026-12-15', brn: 3, flip_lvl: code === '888888' ? 10000 : L, mlow: code === '555555' ? 8000 : (code === '888888' ? 10000 : 9100), nlow: 2 }));
  const A = createAuto({
    strategies,
    sbGet: async p => {
      if (p.startsWith('auto_config')) { const k = (p.match(/key=eq\.(\w+)/) || [])[1]; return cfg[k] ? [{ key: k, value: JSON.parse(JSON.stringify(cfg[k])) }] : []; }
      if (p.startsWith('auto_runs')) return runs.r ? [JSON.parse(JSON.stringify(runs.r))] : [];
      if (p.startsWith('v_screener?select=code,name,sector,high_period')) return p.includes('offset=0') ? codes.map(code => ({ code, name: 'N' + code, sector: 'IT', high_period: 99999, market_cap: cap[code] || 2e11, ma60: 9000, ma120: 8000 })) : [];
      if (p.startsWith('rpc/rsflip_hist')) { if (histFail) throw new Error('rpc/rsflip_hist 404 PGRST202'); return hist; }
      if (p.startsWith('stocks?select=code,nxt_ok')) return [...db.t.stocks.values()].map(s => ({ code: s.code, nxt_ok: s.nxt_ok }));
      if (p.startsWith('daily_price?select=trade_date')) return [{ trade_date: prevTD(kst().date) }];
      return [];
    },
    sbWrite: async (p, m, b) => { b.forEach(x => { if (p.startsWith('auto_runs')) runs.r = JSON.parse(JSON.stringify(x)); else if (x && x.key) cfg[x.key] = JSON.parse(JSON.stringify(x.value)); }); },
    sendTelegram: async t => sent.push(t), kstNow: kst, isTradingDay: () => true, now: () => c.st.clock, prevTradingDay: prevTD,
    paper: c.t.paper, getQuote: async code => ({ ...(await c.t.getQuote(code, true)), strength: 50 }), loadChart: async () => Array.from({ length: 30 }, (_, i) => ({ close: 9000 + i * 30, high: 9100 + i * 30, low: 8900 + i * 30, trade_amount: 5e10, individual_net: 0 })),
    pbQuotes: async list => list.map(code => ({ code, name: 'N' + code, price: Q[code][0], open: Q[code][0] - 100, high: Q[code][0] + 100, low: Q[code][1], changePct: 1, vol: 1e5, amt: Q[code][2] })),
    livePool: async () => [], fetchFlow: async () => ({ fq: -100, oq: -100 }), fetchPower: async () => ({ pgQty: -1 }), fetchCttr: async () => ({ cttr: 50 }), marketState: async () => null, marketIdx: async () => ({ 코스피: 0.2, 코스닥: 0.1 }),
  });
  const at = (hh, mm) => { c.st.clock = Date.parse(`${date0}T00:00:00+09:00`) + (hh * 60 + mm) * MIN; };
  const quote = p => { const st = c.st; st.price = p; st.asks = Array.from({ length: 10 }, (_, i) => [p + 10 * (i + 1), 100]); st.bids = Array.from({ length: 10 }, (_, i) => [p - 10 * i, 100]); st.low = Math.min(st.low, p); st.high = Math.max(st.high, p); };
  return { c, A, runs, sent, at, quote, Q, I };
}

test('15:10 R/S Flip 표에 든 종목만 시장가 매수 · K 매도계획(태그 RF · 손절 −5% · 분할) → 19:40 NXT 종목만 추가', async () => {
  const { c, A, runs, sent, at, quote, Q } = await rig();
  try {
    at(15, 10); quote(10000);
    await A.tick();
    let P = runs.r && runs.r.payload;
    assert.ok(P, '오늘 기록');
    assert.deepEqual(P.picks.map(p => p.code), ['111111'], JSON.stringify(P.stat));
    assert.equal(P.stat.rsflip, true); assert.equal(P.stat.pool, 8); assert.equal(P.stat.base, 1); assert.equal(P.stat.hist, 7);
    assert.ok(P.picks[0].reasons[0].includes('R/S Flip +11.1%'), P.picks[0].reasons.join('|'));
    assert.ok(P.picks[0].reasons[0].includes('저항 9,000'), P.picks[0].reasons.join('|'));
    assert.equal(P.picks[0].rs.flipPct, 11.1); assert.equal(P.picks[0].rs.lvl, 9000); assert.equal(P.picks[0].rs.bdate, '2026-12-15');
    const o = P.orders && P.orders['111111'];
    assert.ok(o && o.plan, JSON.stringify({ o: P.orders, log: (P.log || []).map(x => x.text) }).slice(0, 1500));
    assert.equal(o.plan.tag, 'RF');
    assert.equal(o.plan.stopPct, 5);
    assert.ok(o.plan.steps.length >= 2, 'K 매도계획(새 방식) 분할 익절');
    // 텔레그램 알림에 R/S Flip 기준값이 들어감
    assert.ok(sent.some(t => /R\/S Flip \+11\.1% \(저항 9,000 · 12\/15 돌파\)/.test(t)), sent.join('\n').slice(0, 800));
    assert.ok(runs.r.payload.noticeSent, '알림 전송');
    // 저녁: 222222·333333 이 표에 새로 들어오지만 333333 은 NXT 불가 · 111111 은 이미 보유(겹쳐 안 삼)
    Q['222222'][0] = 9300; Q['333333'][0] = 9400;
    at(19, 41); quote(10000);
    await A.tick();
    P = runs.r.payload;
    assert.ok(P.orders['222222'], JSON.stringify({ picks: P.picks.map(p => p.code), log: (P.log || []).map(x => x.text) }));
    assert.ok(!P.orders['333333'], 'NXT 불가 종목은 저녁에 사지 않음');
    assert.ok(P.picks.find(p => p.code === '222222').rs.eve, '저녁 후보 표시');
    assert.ok(!P.picks.some(p => p.code === '111111' && !p.closed), '이미 보유한 종목은 다시 후보에 없음');
  } finally { await c.close(); }
});

test('R/S Flip 이력(rsflip_hist)을 읽지 못하면 아무것도 사지 않고 이유를 남긴다', async () => {
  const { c, A, runs, at, quote } = await rig({ histFail: true });
  try {
    at(15, 10); quote(10000);
    await A.tick();
    const P = runs.r && runs.r.payload;
    assert.ok(P, '기록은 남음');
    assert.deepEqual(P.picks, []);
    assert.match(P.stat.scanErr || '', /rsflip_hist/);
    assert.ok(!Object.keys(P.orders || {}).length, '주문 없음');
  } finally { await c.close(); }
});

test('R/S Flip 기본 프리셋은 F(52주 신고가)처럼 표만 따르고, 전략을 꺼도 보유 종목 손절 계획은 남는다', async () => {
  const { c, A, runs, at, quote, I } = await rig();
  try {
    at(15, 10); quote(10000); await A.tick();
    assert.ok(runs.r.payload.orders['111111']);
    I.enabled = false; delete runs.r;
    c.st.clock += DAY - 6 * 3600e3; quote(10000); await A.tick();   // 다음 날 오전
    assert.ok(!runs.r || !Object.keys(runs.r.payload.orders || {}).length, '끈 전략은 새로 사지 않음');
    const v = await A.uiState(null, 'paper'), p = (v.positions || []).find(x => x.code === '111111');
    assert.ok(p, '끈 전략의 보유 종목이 목록에 남음'); assert.equal(p.sid, 'rsflip-default');
    const st = await c.t.paper.state(); const q = (st.positions || []).find(x => x.code === '111111');
    assert.ok(q && q.plan.stop > 0 && q.plan.stopPct === 5, '손절 계획 유지');
  } finally { await c.close(); }
});
