#!/usr/bin/env node
/* web/index.html → docs/ 배포본 만들기 (2026-12-23 로딩 속도 개선)
   · 고치는 곳은 예전처럼 web/index.html 하나. 고친 뒤 `node tools/build_web.mjs` 를 돌리면 docs/ 가 만들어진다(예전의 cp 대신).
   · 하는 일: ① 큰 스크립트를 app.js, 큰 스타일을 app.css 로 떼어 냄 → 브라우저가 따로 저장하고, 자바스크립트를 미리 번역해 둔 것(코드 캐시)도 다시 씀
              ② 주석·빈칸을 빼고 지역 이름을 줄임(esbuild). 전역 이름은 그대로라 동작은 같음
   · 주소에 ?v=내용해시 를 붙여, 바뀌었을 때만 새로 받음. docs/index.html 첫머리에 원본 해시를 적어 두고 시험(desk-parity)이 확인함
   · 2026-12-30 ⑦ 지연 로딩: <script data-chunk="이름">…</script> 블록은 docs/chunks/이름.js 로 따로 압축하고
     본문 스크립트의 ?v=__SR_CHUNK_이름__ 자리표시자를 내용 해시로 채운다. 배포본 index.html 에는 그 블록을 남기지 않는다(필요할 때 앱이 받음) */
import fs from 'node:fs'; import path from 'node:path'; import crypto from 'node:crypto'; import { execFileSync } from 'node:child_process'; import { fileURLToPath } from 'node:url';
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..'), W = path.join(ROOT, 'web'), D = path.join(ROOT, 'docs');
const sha = (s, n = 64) => crypto.createHash('sha256').update(s).digest('hex').slice(0, n);
const esb = (code, loader) => execFileSync('npx', ['-y', 'esbuild@0.25.9', `--loader=${loader}`, '--minify', '--charset=utf8', '--target=es2022,chrome100,safari15.4', '--log-level=error'], { input: code, maxBuffer: 64 * 1048576, encoding: 'utf8' }).trim();
const src = fs.readFileSync(path.join(W, 'index.html'), 'utf8');
const BIG = 60 * 1024; let out = src, nJ = 0, nC = 0;
const tags = [];
/* ⑦ 지연 청크 분리(2026-12-30): <script data-chunk="이름">…</script> → docs/chunks/이름.js (압축) + 자리표시자 ?v=해시 */
const chunkHashes = {};
out = out.replace(/<script\s+data-chunk="([a-z][\w-]*)">([\s\S]*?)<\/script>\n?/g, (m, name, js) => {
  const min = esb(js, 'js');
  fs.mkdirSync(path.join(D, 'chunks'), { recursive: true });
  fs.writeFileSync(path.join(D, 'chunks', name + '.js'), min);
  chunkHashes[name] = sha(min, 12);
  tags.push([`chunks/${name}.js`, Buffer.byteLength(min)]);
  return '';   // 배포본 index.html 에는 남기지 않음 — 앱이 그 화면에 들어갈 때 받는다
});
for (const [name, h] of Object.entries(chunkHashes)) {
  const ph = `__SR_CHUNK_${name.toUpperCase().replace(/[^A-Z0-9]/g, '_')}__`;
  if (!out.includes(ph)) throw new Error(`지연 청크 자리표시자가 없음: ${ph}`);
  out = out.split(ph).join(h);
}
out = out.replace(/<style([^>]*)>([\s\S]*?)<\/style>/g, (m, a, css) => {
  if (Buffer.byteLength(css) < 1500) return m;
  const min = esb(css, 'css'); if (Buffer.byteLength(css) < BIG) return `<style${a}>${min}</style>`;
  if (nC++) throw new Error('큰 <style> 이 둘 이상 — build_web.mjs 를 고쳐야 함');
  fs.writeFileSync(path.join(D, 'app.css'), min); tags.push(['app.css', min.length]);
  return `<link rel="stylesheet" href="app.css?v=${sha(min, 12)}"${a}>`;
});
let jsV = '';
out = out.replace(/<script([^>]*)>([\s\S]*?)<\/script>/g, (m, a, js) => {
  if (!js.trim() || /src=/.test(a)) return m;
  const min = esb(js, 'js'); if (Buffer.byteLength(js) < BIG) return `<script${a}>${min.replace(/<\/script/gi, '<\\/script')}</script>`;
  if (nJ++) throw new Error('큰 <script> 가 둘 이상 — build_web.mjs 를 고쳐야 함');
  fs.writeFileSync(path.join(D, 'app.js'), min); jsV = sha(min, 12); tags.push(['app.js', min.length]);
  return `<script src="app.js?v=${jsV}"${a} onerror="if(!sessionStorage.srR){sessionStorage.srR=1;location.reload()}"></script>`;   // 배포 도중이라 못 받으면 한 번만 다시 열기
});
if (nJ !== 1 || nC !== 1) throw new Error(`app.js ${nJ}개 · app.css ${nC}개 — 원본 구조가 바뀜`);
out = out.replace('<head>', `<head>\n<!-- 자동 생성(tools/build_web.mjs) — 고치지 말 것. src-sha256:${sha(src)} -->`)
  .replace('<title>', `<link rel="preload" as="script" href="app.js?v=${jsV}">\n<title>`);
fs.writeFileSync(path.join(D, 'index.html'), out);
for (const f of ['sw.js', 'manifest.json']) fs.copyFileSync(path.join(W, f), path.join(D, f));
fs.mkdirSync(path.join(D, 'fonts'), { recursive: true });
for (const f of fs.readdirSync(path.join(W, 'fonts'))) { const t = path.join(D, 'fonts', f), b = fs.readFileSync(path.join(W, 'fonts', f)); if (!fs.existsSync(t) || !b.equals(fs.readFileSync(t))) fs.writeFileSync(t, b); }
console.log(`docs/index.html ${(out.length / 1024) | 0}KB · ` + tags.map(([n, l]) => `${n} ${(l / 1024) | 0}KB`).join(' · ') + ` (원본 ${(src.length / 1024) | 0}KB)`);
