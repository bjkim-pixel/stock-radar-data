-- 446: 매매 서버(Render kis-relay-server) 평일 장 전 깨우기 (2026-12-23, bj 승인 "1번 진행")
-- 셀프 핑이 평일만 돌아서 주말에 잠든 서버가 월요일 아침 스스로 못 깨어남(12-21 09:55 기동, 장 시작 놓침).
-- cron-job.org 호출로는 잠든 서버가 깨지 않음(503). 그래서 Supabase 가 직접 부르고, 깃허브 작업(wake_relay.yml)도 함께 부름.
-- 이미 깨어 있으면 /health 가 200 만 돌려줌 → 재시작 없음. 요청은 1KB 미만(Supabase 전송량 영향 거의 없음).
-- 이름은 relay_wake_* : 432_gh_dispatch.sql 은 다시 실행할 때 ghd_* 를 모두 지우므로 다른 이름을 씀.
-- 시각은 UTC. '* * 0-4' = UTC 일~목 = KST 월~금.
do $$
declare j record;
begin
  for j in select jobname from cron.job where jobname like 'relay_wake_%' loop
    perform cron.unschedule(j.jobname);
  end loop;
end $$;

select cron.schedule('relay_wake_0730',    '30 22 * * 0-4', $$select net.http_get(url := 'https://kis-relay-server.onrender.com/health', timeout_milliseconds := 30000)$$);  -- 평일 07:30 직접
select cron.schedule('relay_wake_gh_0730', '30 22 * * 0-4', $$select public.gh_dispatch('wake_relay.yml')$$);                                                                -- 평일 07:30 깃허브 작업
select cron.schedule('relay_wake_0745',    '45 22 * * 0-4', $$select net.http_get(url := 'https://kis-relay-server.onrender.com/health', timeout_milliseconds := 30000)$$);  -- 평일 07:45 직접
