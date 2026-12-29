-- 456: [상시1] 정시 예약 중복 실행 방지 (2026-12-29) — 선택 적용, Supabase SQL Editor에서 1회 실행
--
-- 왜: 444_page_refresh.sql 의 page_refresh 는 gh_dispatch_log(자기 요청 기록)만 보고 3분/60분 안의 같은 워크플로 요청을 막습니다.
--     GitHub 에서 실제로 실행 중/대기 중인 daily_collect 는 보지 못하고, 432 의 정시 예약(ghd_daily — 평일 16:05·18:05)은 조건 없이 발사합니다.
--     그래서 15:40~16:05 사이에 사이트 [↻ 업데이트]나 [수시] 장중 업데이트로 이미 [상시1]을 띄우면, 16:05 예약이 같은 실행을 한 번 더
--     줄 세워 두 번 돌았습니다(같은 concurrency 그룹이라 대기 후 순차 실행 → 수집·계산을 두 번).
-- 바꾸는 것: ghd_daily 가 최근 15분 안에 정상 접수(HTTP 204)된 daily_collect.yml 요청을 보면 그 슬롯은 건너뜁니다.
--           (나머지 예약은 그대로. 재실행해도 안전 — cron.schedule 이 같은 이름을 바꿔 넣습니다.)
-- 주의: 이 파일은 준비만 한 것이며 아직 Supabase 에 적용되지 않았습니다. 적용 여부는 사용자가 정합니다.
--       화면(↻ 업데이트) 쪽 중복은 2026-12-29 배포로 공개 GitHub API 확인(client-side)이 먼저 막습니다.

select cron.schedule('ghd_daily', '5 7,9 * * 1-5', $$
  select public.gh_dispatch('daily_collect.yml')
   where not exists (
     select 1
       from public.gh_dispatch_log l
       left join net._http_response r on r.id = l.request_id
      where l.workflow = 'daily_collect.yml'
        and l.at > now() - interval '15 minutes'
        and coalesce(l.status, r.status_code, 0) = 204)
$$);
