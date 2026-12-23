'use strict';
// 서버 배포 누락 감시(2026-12-23 bj 승인)
// 여러 채팅이 거의 동시에 main 에 올리면, 뒤 커밋이 relay-server 를 안 건드렸을 때 Render 자동 배포가 앞 커밋까지 건너뛰는 일이 있었다(2026-12-23 d9dc58a).
// 지금 돌고 있는 커밋(RENDER_GIT_COMMIT)에 "relay-server 를 고친 마지막 커밋"이 들어 있는지 5분마다 보고, 20분이 지나도 빠져 있으면 텔레그램으로 한 번 알린다. 배포는 하지 않는다.
// 평일 9:00~15:30 에 올린 커밋은 15:30 까지 일부러 미루므로(deploy_gate.yml) 그때부터 20분을 센다. [긴급배포] 는 바로 센다.
const KST = 9 * 3600e3, MIN = 60e3, GRACE = 20 * MIN;
/* 커밋 시각(ms) → 이때까지는 배포돼 있어야 하는 시각(ms) */
function dueAt(ms, msg = '') {
  const k = new Date(ms + KST), m = k.getUTCHours() * 60 + k.getUTCMinutes(), dow = k.getUTCDay();
  const held = dow >= 1 && dow <= 5 && m >= 540 && m < 930 && !String(msg).includes('[긴급배포]');
  return (held ? Date.UTC(k.getUTCFullYear(), k.getUTCMonth(), k.getUTCDate(), 15, 30) - KST : ms) + GRACE;
}
function createDeployWatch({ commit, token = '', repo = 'bjkim-pixel/stock-radar-data', fetch: F = globalThis.fetch, now = Date.now, log = console.log, notify = null } = {}) {
  const H = { Accept: 'application/vnd.github+json', 'User-Agent': 'stock-radar-relay', ...(token ? { Authorization: `Bearer ${token}` } : {}) };
  let fine = null, told = null, errs = 0, off = false;
  const get = async p => { const r = await F(`https://api.github.com/repos/${repo}/${p}`, { headers: H }); if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); };
  async function tick() {
    if (!commit) { if (!off) { off = true; log('[배포감시] RENDER_GIT_COMMIT 없음 — 꺼짐'); } return 'off'; }
    try {
      const L = (await get('commits?sha=main&path=relay-server&per_page=1'))[0];
      if (!L || !L.sha) throw new Error('커밋 목록이 비어 있음');
      let st = 'ok';
      if (L.sha !== commit && L.sha !== fine) {
        const c = await get(`compare/${L.sha}...${commit}?per_page=1`);
        if (c.status !== 'ahead' && c.status !== 'identical') st = now() < dueAt(Date.parse(L.commit.committer.date), L.commit.message) ? 'wait' : 'missed';
      }
      errs = 0;
      if (st === 'ok') fine = L.sha;
      if (st === 'missed' && told !== L.sha) {
        if (notify) await notify(`⚠️ 서버 배포가 빠졌습니다\n고친 내용: ${String(L.commit.message).split('\n')[0].slice(0, 120)} (${L.sha.slice(0, 7)})\n지금 서버: ${commit.slice(0, 7)} — 이 내용이 아직 없습니다.\nRender → kis-relay-server → Manual Deploy → Deploy latest commit 을 누르거나, Claude 에게 "서버 배포해줘"라고 하세요.`);
        told = L.sha; log(`[배포감시] 배포 누락 ${L.sha.slice(0, 7)} (지금 ${commit.slice(0, 7)})`);
      }
      return st;
    } catch (e) {
      if (++errs === 1 || errs === 24) log(`[배포감시] 확인 실패 ${errs}회: ${e.message}`);
      if (errs === 24 && notify) try { await notify(`⚠️ 서버 배포 감시가 2시간째 GitHub 를 확인하지 못하고 있습니다(${e.message})`); } catch (_) {}
      return 'error';
    }
  }
  return { tick };
}
module.exports = { createDeployWatch, dueAt };
