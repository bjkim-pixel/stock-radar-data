'use strict';
/* 가상매매 관심종목(2026-12-13 고도화 2단계): 주문 화면의 관심종목 표를 휴대폰·PC가 같이 쓰도록 서버에 한 줄로 저장.
   저장: auto_config 'paper_watch' = { codes: ['005930', ...], at } — 새 표를 만들지 않음.
   my_watchlist(사이트 "내 종목")와는 따로 둔다: AI 브리핑이 my_watchlist 를 전부 읽기 때문.
   saved=false 는 "한 번도 저장한 적 없음" — 화면이 이 브라우저의 예전 대기 목록을 한 번 올리는 데 씀. */
const MAX = 20;
const CODE = /^[0-9A-Z]{6}$/;

function clean(codes, max = MAX) {
  const out = [];
  for (const c of Array.isArray(codes) ? codes : []) {
    const s = String(c || '').trim().toUpperCase();
    if (CODE.test(s) && !out.includes(s)) out.push(s);
    if (out.length >= max) break;
  }
  return out;
}

function createWatch({ sbGet, sbWrite, now = Date.now, key = 'paper_watch', max = MAX } = {}) {
  let cache = null;   // { codes, at, saved, t }
  async function get() {
    if (!sbGet) return { ok: false, status: 503, error: 'watch unavailable' };
    if (cache && now() - cache.t < 30000) return { ok: true, codes: cache.codes, at: cache.at, saved: cache.saved, max };
    try {
      const r = await sbGet(`auto_config?select=value,updated_at&key=eq.${key}&limit=1`);
      const v = r && r[0] && r[0].value;
      cache = { codes: clean(v && v.codes, max), at: (v && v.at) || null, saved: !!v, t: now() };
      return { ok: true, codes: cache.codes, at: cache.at, saved: cache.saved, max };
    } catch (e) { return { ok: false, status: 502, error: 'watch read failed' }; }
  }
  async function set(codes) {
    if (!sbWrite) return { ok: false, status: 503, error: 'watch unavailable' };
    if (!Array.isArray(codes)) return { ok: false, status: 400, error: 'codes required' };
    const list = clean(codes, max), at = now();
    try {
      await sbWrite('auto_config?on_conflict=key', 'POST', [{ key, value: { codes: list, at }, updated_at: new Date(at).toISOString() }]);
    } catch (e) { cache = null; return { ok: false, status: 502, error: 'watch save failed' }; }
    cache = { codes: list, at, saved: true, t: now() };
    return { ok: true, codes: list, at, saved: true, max, cut: Math.max(0, clean(codes, 1000).length - list.length) };
  }
  return { get, set, max };
}

module.exports = { createWatch, clean, MAX };
