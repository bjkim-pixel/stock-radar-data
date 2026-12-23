-- 432: Supabase 정시 실행기 (2026-12-17)
-- 깃허브 예약(schedule)이 12월 들어 10~18시간씩 늦게 와서, 정시 실행기(Render gh-cron·통합 실행)가
-- 맡지 않던 예약을 Supabase pg_cron 이 정시에 workflow_dispatch 로 대신 부릅니다.
-- 2026-12-23: 깃허브 예약은 뺐음(분기·월 1회짜리만 남음). 놓친 실행은 Render(gh-cron.js)와 저녁 안전망이 맡음
-- 토큰: Supabase 금고(Vault) 이름 gh_dispatch_token (stock-radar-data 저장소 Actions 읽기·쓰기 전용, bj가 직접 넣음).
-- 토큰이 없으면 아무것도 부르지 않고 기록만 남깁니다. 시각은 모두 UTC(한국 = +9시간).

create extension if not exists pg_cron;
create extension if not exists pg_net;

create table if not exists public.gh_dispatch_log (
  id          bigserial primary key,
  at          timestamptz not null default now(),
  workflow    text not null,
  inputs      jsonb,
  request_id  bigint,
  status      int,          -- 깃허브 응답(204 = 정상 접수)
  note        text
);
alter table public.gh_dispatch_log enable row level security;   -- 정책 없음 = 웹·앱 키로는 못 읽고 못 씀
revoke all on public.gh_dispatch_log from anon, authenticated;
create index if not exists gh_dispatch_log_at on public.gh_dispatch_log (at desc);

create or replace function public.gh_dispatch(p_wf text, p_inputs jsonb default null, p_until date default null)
returns bigint
language plpgsql
security definer
set search_path = ''
as $$
declare
  tok  text;
  rid  bigint;
  body jsonb;
begin
  if p_until is not null and (now() at time zone 'Asia/Seoul')::date > p_until then
    insert into public.gh_dispatch_log (workflow, inputs, note) values (p_wf, p_inputs, 'skip: 종료일 지남');
    return null;
  end if;
  select decrypted_secret into tok from vault.decrypted_secrets where name = 'gh_dispatch_token' limit 1;
  if tok is null or tok = '' then
    insert into public.gh_dispatch_log (workflow, inputs, note) values (p_wf, p_inputs, 'skip: 금고에 토큰 없음');
    return null;
  end if;
  body := jsonb_build_object('ref', 'main')
          || case when p_inputs is null then '{}'::jsonb else jsonb_build_object('inputs', p_inputs) end;
  select net.http_post(
           url     := 'https://api.github.com/repos/bjkim-pixel/stock-radar-data/actions/workflows/' || p_wf || '/dispatches',
           body    := body,
           headers := jsonb_build_object(
                        'Authorization',        'Bearer ' || tok,
                        'Accept',               'application/vnd.github+json',
                        'Content-Type',         'application/json',
                        'User-Agent',           'stock-radar-supabase-cron',
                        'X-GitHub-Api-Version', '2022-11-28'),
           timeout_milliseconds := 15000)
    into rid;
  insert into public.gh_dispatch_log (workflow, inputs, request_id) values (p_wf, p_inputs, rid);
  return rid;
end
$$;
revoke execute on function public.gh_dispatch(text, jsonb, date) from public, anon, authenticated;

-- 응답 코드 옮겨 적기(pg_net 응답은 몇 시간 뒤 지워짐)
create or replace function public.gh_dispatch_check()
returns void
language sql
security definer
set search_path = ''
as $$
  update public.gh_dispatch_log l
     set status = r.status_code,
         note   = coalesce(l.note, case when r.status_code = 204 then null
                                        else left(coalesce(r.error_msg, r.content::text, ''), 300) end)
    from net._http_response r
   where r.id = l.request_id and l.status is null;
$$;
revoke execute on function public.gh_dispatch_check() from public, anon, authenticated;

-- 같은 이름이 있으면 바꿔 넣기(다시 실행해도 안전)
do $$
declare j record;
begin
  for j in select jobname from cron.job where jobname like 'ghd_%' loop
    perform cron.unschedule(j.jobname);
  end loop;
end $$;

-- 관리
select cron.schedule('ghd_check',   '*/10 * * * *', $$select public.gh_dispatch_check()$$);
select cron.schedule('ghd_cleanup', '0 19 * * 0',   $$delete from cron.job_run_details where end_time < now() - interval '14 days';
                                                      delete from public.gh_dispatch_log where at < now() - interval '90 days'$$);

-- 정시 실행 (깃허브 예약과 같은 시각)
-- ghd_g_shadow_1(18:40)은 2026-12-20 뺌: 하루 1번(20:40)만, Supabase 전송량 절감 (435_records_once_daily.sql)
-- ghd_prep_signal_1(18:50)은 2026-12-20 뺌: 하루 1번(20:50)만, Supabase 전송량 절감
select cron.schedule('ghd_lt_all',         '30 12 * * 6',   $$select public.gh_dispatch('lt_collect.yml', '{"mode":"all","limit":"0"}')$$);         -- 토 21:30
select cron.schedule('ghd_kis_safety_net', '30 12 * * 1-5', $$select public.gh_dispatch('kis_safety_net.yml', '{"dry":"false"}')$$);                -- 21:30
select cron.schedule('ghd_kis_safety_net2','35 13 * * 1-5', $$select public.gh_dispatch('kis_safety_net.yml', '{"dry":"false"}')$$);                -- 22:35 한 번 더(2026-12-23): 1차 재실행도 KIS 에 접속 못 하는 러너에 걸린 경우 대비, 이미 성공한 것은 건너뜀
select cron.schedule('ghd_market_events_1','0 1 * * 1-5',   $$select public.gh_dispatch('market_events.yml', '{"days":"3"}')$$);                     -- 10:00
select cron.schedule('ghd_security',       '30 22 * * *',   $$select public.gh_dispatch('security_summary.yml')$$);                                  -- 매일 07:30
select cron.schedule('ghd_scorecard',      '40 7 * * 5',    $$select public.gh_dispatch('auto_scorecard.yml')$$);                                    -- 금 16:40
select cron.schedule('ghd_maintenance',    '0 20 * * 5',    $$select public.gh_dispatch('maintenance.yml', '{"task":"vacuum"}')$$);                  -- 토 05:00
select cron.schedule('ghd_f13',            '40 22 * * *',   $$select public.gh_dispatch('f13_collect.yml', '{"step":"collect"}')
                                                       where (extract(month from now() at time zone 'utc') in (2,5,8,11) and extract(day from now() at time zone 'utc') <= 20)
                                                          or extract(isodow from now() at time zone 'utc') = 5$$);   -- 공시철(2·5·8·11월 1~20일) 매일 + 토 07:40, 겹쳐도 한 번
select cron.schedule('ghd_seasons',        '0 23 * * 5',    $$select public.gh_dispatch('seasons_collect.yml', '{"mode":"weekly+calc","dry":"false"}')$$);  -- 토 08:00
select cron.schedule('ghd_backup',         '0 1 * * 6',     $$select public.gh_dispatch('backup_weekly.yml')$$);                                     -- 토 10:00
select cron.schedule('ghd_sector_refresh', '0 21 1 * *',    $$select public.gh_dispatch('sector_kis_refresh.yml', '{"mode":"refresh_export"}')$$);   -- 매월 2일 06:00

-- 2026-12-23: 통합·장마감·시간봉도 여기서 1차 실행(Render gh-cron.js 는 10분 뒤 예비). 월봉·장기투자 종가·저녁 시장이벤트·가상 추적 2종은 저녁 묶음(kr_evening) 안으로 옮김
select cron.schedule('ghd_pipe_overseas',  '40 21 * * 1-5', $$select public.gh_dispatch('run_pipeline.yml', '{"category":"overseas"}')$$);       -- 화~토 06:40
select cron.schedule('ghd_pipe_pre',       '15 23 * * 0-4', $$select public.gh_dispatch('run_pipeline.yml', '{"category":"kr_pre"}')$$);         -- 평일 08:15
select cron.schedule('ghd_pipe_evening',   '30 10 * * 1-5', $$select public.gh_dispatch('run_pipeline.yml', '{"category":"kr_evening"}')$$);     -- 평일 19:30
select cron.schedule('ghd_daily',          '5 7,9 * * 1-5', $$select public.gh_dispatch('daily_collect.yml')$$);                                 -- 평일 16:05·18:05
select cron.schedule('ghd_hourly',         '5 5,6,9,11 * * 1-5', $$select public.gh_dispatch('hourly_collect.yml')$$);                           -- 평일 14:05·15:05·18:05·20:05
select cron.schedule('ghd_ovs_earn',       '10 23 * * 0-5', $$select public.gh_dispatch('ovs_earnings.yml')$$);                                  -- 월~토 08:10
select cron.schedule('ghd_ovs_earn_all',   '10 23 * * 6',   $$select public.gh_dispatch('ovs_earnings.yml', '{"all":"true"}')$$);                -- 일 08:10 전체
select cron.schedule('ghd_surge_news_1',   '40 23 * * 0-4', $$select public.gh_dispatch('surge_news.yml')$$);                                    -- 평일 08:40
select cron.schedule('ghd_surge_news_2',   '40 3,7,11 * * 1-5', $$select public.gh_dispatch('surge_news.yml')$$);                                -- 평일 12:40·16:40·20:40
