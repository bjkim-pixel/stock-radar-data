# STOCK RADAR 저장소 작업 규칙
- 화면은 `web/index.html` 하나만 고친다. 고친 뒤 **`node tools/build_web.mjs`** 로 `docs/`(GitHub Pages 배포본)를 만든다. `cp web/index.html docs/index.html` 은 쓰지 않는다(2026-12-23부터, 로딩 속도 때문에 스크립트 분리·압축).
- `web/sw.js`·`web/fonts/`·`web/manifest.json` 도 같은 명령이 docs/ 로 복사한다. `docs/app.js`·`docs/app.css`·`docs/index.html` 은 자동 생성물이라 직접 고치지 않는다.
- 커밋 전 `cd relay-server && npm test` — docs/ 가 최신 배포본인지도 여기서 확인한다.
- 다른 세션도 main 에 올리므로 작업 전 `git pull --rebase`. docs/ 가 충돌하면 web/index.html 만 합친 뒤 다시 만든다.
- 매번 새로 계산하던 무거운 뷰는 `vc_*` 표에 미리 계산해 둔다(449_view_fast.sql, 5분마다 바뀐 것만).
