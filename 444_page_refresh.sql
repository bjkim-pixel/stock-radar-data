-- 444: 모든 페이지 우상단 [↻ 업데이트] 버튼 (2026-12-23 bj 요청)
-- 로그인한 주인만, 아래 목록에 있는 작업만, 정해진 입력값으로만 깃허브 액션을 실행 요청할 수 있음(토큰은 금고에만 있고 화면에 내려가지 않음).
-- 같은 작업은 3분 안에 다시 부르지 않고 이미 시작한 실행을 이어서 보여 줌.
alter table public.gh_dispatch_log
  add column if not exists run_id bigint, add column if not exists run_status text, add column if not exists run_result text,
  add column if not exists chk_req bigint, add column if not exists chk_at timestamptz;

create or replace function public.page_refresh(p_key text) returns jsonb language plpgsql security definer set search_path = '' as $$
declare k timestamp := now() at time zone 'Asia/Seoul'; m int; wd boolean; wf text; inp jsonb; prev record; rid bigint; lid bigint;
begin
  if not public.is_owner() then raise exception 'owner only' using errcode = '42501'; end if;
  m := extract(hour from k)::int * 60 + extract(minute from k)::int; wd := extract(isodow from k) <= 5;
  wf := p_key || '.yml';
  case p_key
    when 'intraday' then wf := 'daily_collect.yml'; inp := '{"intraday":"true"}';
      if not wd or m < 545 or m >= 940 then return jsonb_build_object('ok', false, 'msg', '장중(평일 09:05~15:40)에만 받을 수 있습니다'); end if;
    when 'daily' then wf := 'daily_collect.yml';
      if not wd or m < 940 then return jsonb_build_object('ok', false, 'msg', '장마감 수집은 평일 15:40 뒤에 할 수 있습니다'); end if;
    when 'global_collect' then if wd and m < 545 then inp := '{"etf":"false"}'; end if;   -- 장 시작 전에는 국내 ETF 를 받지 않음(거래량 0 행 방지)
    when 'etf_investor_collect' then
      if wd and m < 545 then return jsonb_build_object('ok', false, 'msg', '국내 ETF 는 평일 09:05 뒤에 받을 수 있습니다'); end if;
    when 'monthly_collect' then inp := '{"mode":"all","dry":"false"}';
    when 'lt_collect'      then inp := '{"mode":"prices","limit":"0"}';
    when 'f13_collect'     then inp := '{"step":"collect"}';
    when 'liquidity'       then inp := '{"dry":"false"}';
    when 'market_events'   then inp := '{"days":"3"}';
    else
      if p_key is null or p_key not in ('post_compute','us_collect','asia_collect','ovs_earnings','earnings_est','kis_est27','dart_collect','gov_collect','dividend_collect',
        'hourly_collect','semi_collect','semi_hold','semi_short','smx_state','sw_engine','surge_news','market_regime','market_warn','vkospi_daily','mcap_gdp','kiwoom_accounts',
        'auto_scorecard','security_summary','daily_summary_trigger') then
        return jsonb_build_object('ok', false, 'msg', '업데이트할 수 없는 작업입니다');
      end if;
  end case;
  perform pg_advisory_xact_lock(444444);
  select * into prev from public.gh_dispatch_log where workflow = wf and request_id is not null and (status is null or status = 204) and coalesce(run_status, '') <> 'completed'
     and (at > now() - interval '3 minutes' or (run_status is not null and at > now() - interval '60 minutes')) order by at desc limit 1;
  if found then return jsonb_build_object('ok', true, 'already', true, 'id', prev.id, 'at', prev.at); end if;
  rid := public.gh_dispatch(wf, inp);
  if rid is null then return jsonb_build_object('ok', false, 'msg', '실행 토큰을 찾지 못했습니다'); end if;
  select id into lid from public.gh_dispatch_log where request_id = rid and workflow = wf order by id desc limit 1;
  return jsonb_build_object('ok', true, 'already', false, 'id', lid, 'at', now());
end $$;
revoke execute on function public.page_refresh(text) from public, anon;
grant execute on function public.page_refresh(text) to authenticated;

-- 진행 상태: 깃허브에 물어보고(비동기) 다음 호출 때 답을 읽음. 화면은 10초쯤마다 부름
create or replace function public.page_refresh_status(p_ids bigint[]) returns jsonb language plpgsql security definer set search_path = '' as $$
declare l record; r record; j jsonb; tok text; u text; b text := 'https://api.github.com/repos/bjkim-pixel/stock-radar-data/actions/'; o jsonb := '[]';
begin
  if not public.is_owner() then raise exception 'owner only' using errcode = '42501'; end if;
  for l in select * from public.gh_dispatch_log where id = any(p_ids[1:12]) for update loop
    if l.status is null and l.request_id is not null then
      select status_code, error_msg into r from net._http_response where id = l.request_id;
      if found then l.status := coalesce(r.status_code, 0); end if;
    end if;
    if l.chk_req is not null then
      select status_code, content into r from net._http_response where id = l.chk_req;
      if found then
        l.chk_req := null;
        if r.status_code = 200 then
          j := r.content::jsonb;
          if j ? 'workflow_runs' then j := (select x from jsonb_array_elements(j->'workflow_runs') x order by x->>'created_at' limit 1); end if;
          if j ? 'id' then l.run_id := (j->>'id')::bigint; l.run_status := j->>'status'; l.run_result := j->>'conclusion'; end if;
        end if;
      elsif l.chk_at < now() - interval '30 seconds' then l.chk_req := null;
      end if;
    end if;
    if l.chk_req is null and l.status = 204 and coalesce(l.run_status, '') <> 'completed' and l.at > now() - interval '3 hours'
       and (l.chk_at is null or l.chk_at < now() - interval '7 seconds') then
      if tok is null then select decrypted_secret into tok from vault.decrypted_secrets where name = 'gh_dispatch_token' limit 1; end if;
      u := case when l.run_id is not null then b || 'runs/' || l.run_id
                else b || 'workflows/' || l.workflow || '/runs?event=workflow_dispatch&per_page=5&created=%3E%3D' || to_char((l.at - interval '5 seconds') at time zone 'utc', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') end;
      select net.http_get(url := u, headers := jsonb_build_object('Authorization', 'Bearer ' || tok, 'Accept', 'application/vnd.github+json', 'User-Agent', 'stock-radar-supabase-cron', 'X-GitHub-Api-Version', '2022-11-28'), timeout_milliseconds := 15000) into l.chk_req;
      l.chk_at := now();
    end if;
    update public.gh_dispatch_log set status = l.status, run_id = l.run_id, run_status = l.run_status, run_result = l.run_result, chk_req = l.chk_req, chk_at = l.chk_at where id = l.id;
    o := o || jsonb_build_object('id', l.id, 'http', l.status, 'run', l.run_id, 'status', l.run_status, 'result', l.run_result);
  end loop;
  return o;
end $$;
revoke execute on function public.page_refresh_status(bigint[]) from public, anon;
grant execute on function public.page_refresh_status(bigint[]) to authenticated;
