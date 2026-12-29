-- 457: ghd_daily 정시 예약에 20:05(저녁 마감 확인) 슬롯 추가 (2026-12-29) — Supabase SQL Editor에서 1회 실행
--
-- 왜: 사이트 [↻ 업데이트]의 [상시1](daily_collect) 수동 버튼을 20:00 이후 비활성화하는 대신,
--     평일 20:05 에 마감 확인용 [상시1]을 한 번 더 정시 예약으로 돌립니다(16:05·18:05·20:05).
-- 바꾸는 것: ghd_daily = '5 7,9,11 * * 1-5' (UTC 07:05·09:05·11:05 = KST 16:05·18:05·20:05, 평일).
--          456_dedupe_daily_collect.sql 의 중복 방지 가드(최근 15분 안 정상 접수 204인 daily_collect.yml 요청이 있으면 그 슬롯 건너뜀)를 그대로 유지합니다.
--          456 을 따로 적용하지 않았어도 이 파일 하나로 cron.schedule 이 같은 이름(ghd_daily)을 바꿔 넣습니다. 재실행해도 안전.
-- 주의: 20:05 에는 시간봉 수집(ghd_hourly, hourly_collect.yml — 18~19시 봉)이 같은 시각에 출발합니다.
--       서로 다른 워크플로라 동시에 돌며, KIS 호출 차례표(kis-turn)로 순서를 지킵니다.

select cron.schedule('ghd_daily', '5 7,9,11 * * 1-5', $$
  select public.gh_dispatch('daily_collect.yml')
   where not exists (
     select 1
       from public.gh_dispatch_log l
       left join net._http_response r on r.id = l.request_id
      where l.workflow = 'daily_collect.yml'
        and l.at > now() - interval '15 minutes'
        and coalesce(l.status, r.status_code, 0) = 204)
$$);
