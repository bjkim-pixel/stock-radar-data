'use strict';
/* 그림자 기록(2026-12-01) — 후보가 속한 "내 테마"·"업종"의 다른 종목이 지금 얼마나 오르고 있는지 센다. 점수·매수에는 영향 없음(기록만).
   themes = my_themes 묶음 [{name, codes}] · sectorRows = [{code, sector, market_cap}] · pct = Map(code → 현재 등락률%) */
const UP = 3, SEC_MAX = 25, SEC_CAP = 6;

/* 시세를 조회해야 할 종목: 후보가 속한 테마의 다른 종목 + 후보 업종(최대 SEC_CAP개)의 시총 상위 SEC_MAX 종목 */
function wanted(cands, themes, sectorRows) {
  const codes = new Set(), secs = [];
  const bySec = new Map();
  for (const r of sectorRows || []) { if (!r.sector) continue; if (!bySec.has(r.sector)) bySec.set(r.sector, []); bySec.get(r.sector).push(r); }
  for (const c of cands || []) {
    for (const t of themes || []) if ((t.codes || []).includes(c.code)) (t.codes || []).forEach(x => { if (x !== c.code) codes.add(x); });
    if (c.sector && bySec.has(c.sector) && !secs.includes(c.sector) && secs.length < SEC_CAP) secs.push(c.sector);
  }
  for (const s of secs) bySec.get(s).slice().sort((a, b) => (+b.market_cap || 0) - (+a.market_cap || 0)).slice(0, SEC_MAX).forEach(r => codes.add(r.code));
  return { codes: [...codes], secs };
}

/* 후보별 { th:[{n, up, tot}], sec:{n, up, tot, avg} } — up = 등락률 +3% 이상인 "다른" 종목 수, tot = 시세가 있는 다른 종목 수 */
function calc(cands, themes, sectorRows, pct, secs) {
  const out = new Map();
  const bySec = new Map();
  for (const r of sectorRows || []) { if (!bySec.has(r.sector)) bySec.set(r.sector, []); bySec.get(r.sector).push(r); }
  for (const c of cands || []) {
    const rec = {};
    const th = [];
    for (const t of themes || []) {
      if (!(t.codes || []).includes(c.code)) continue;
      const oth = (t.codes || []).filter(x => x !== c.code && pct.has(x));
      th.push({ n: t.name, up: oth.filter(x => pct.get(x) >= UP).length, tot: oth.length });
    }
    if (th.length) rec.th = th;
    if (c.sector && (secs || []).includes(c.sector)) {
      const mem = (bySec.get(c.sector) || []).slice().sort((a, b) => (+b.market_cap || 0) - (+a.market_cap || 0)).slice(0, SEC_MAX).map(r => r.code).filter(x => x !== c.code && pct.has(x));
      if (mem.length) rec.sec = { n: c.sector, up: mem.filter(x => pct.get(x) >= UP).length, tot: mem.length, avg: Math.round(mem.reduce((s, x) => s + pct.get(x), 0) / mem.length * 100) / 100 };
    }
    if (rec.th || rec.sec) out.set(c.code, rec);
  }
  return out;
}
module.exports = { wanted, calc, UP, SEC_MAX, SEC_CAP };
