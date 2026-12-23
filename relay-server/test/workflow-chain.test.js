'use strict';
// late-guard(예약 실행일 때만 도는 잡) 뒤에 이어지는 잡은 if 에 !cancelled()·always() 가 있어야 한다.
// 없으면 정시·수동 실행에서 GitHub이 조용히 건너뛴다(2026-12-17~22 장 마감 계산·후처리가 빠졌던 사고).
const test = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path');
const DIR = path.join(__dirname, '..', '..', '.github', 'workflows');
function jobs(txt) {
  const i = txt.search(/^jobs:\s*$/m); if (i < 0) return {};
  const J = {}; let cur = null;
  for (const l of txt.slice(i).split('\n').slice(1)) {
    const h = /^ {2}([\w-]+):\s*(#.*)?$/.exec(l); if (h) { J[cur = h[1]] = { needs: [], cond: '' }; continue; }
    if (!cur) continue;
    const n = /^ {4}needs:\s*(.+?)\s*(#.*)?$/.exec(l); if (n) J[cur].needs = n[1].replace(/[[\]\s]/g, '').split(',').filter(Boolean);
    const c = /^ {4}if:\s*(.+)$/.exec(l); if (c) J[cur].cond = c[1];
  }
  return J;
}
test('late-guard 뒤 잡은 건너뛰어지지 않게 조건에 상태 함수를 쓴다', () => {
  let seen = 0;
  for (const f of fs.readdirSync(DIR).filter(x => x.endsWith('.yml'))) {
    const J = jobs(fs.readFileSync(path.join(DIR, f), 'utf8')); if (!J['late-guard']) continue;
    const anc = (n, s = new Set()) => { for (const x of (J[n] || { needs: [] }).needs) if (!s.has(x)) { s.add(x); anc(x, s); } return s; };
    for (const n in J) if (anc(n).has('late-guard')) { seen++; assert.match(J[n].cond, /cancelled\(\)|always\(\)/, `${f} 의 ${n} 잡`); }
  }
  // 2026-12-23 late-guard 제거 — 지운 잡을 가리키는 needs 가 남지 않았는지
  for (const f of fs.readdirSync(DIR).filter(x => x.endsWith('.yml'))) { const J = jobs(fs.readFileSync(path.join(DIR, f), 'utf8')); for (const n in J) for (const x of J[n].needs) assert.ok(J[x], `${f}: ${n} 이 없는 잡 ${x} 를 기다림`); }
});
