-- 463: 장중 '시세·수급만' 초고속 버튼 (2027-01-01 bj 요청 — 12-30 제안)
--
-- 왜: 444_page_refresh.sql 의 page_refresh(p_key) 는 정해진 key 만 받아 깃허브 액션을 실행합니다.
--     장중 버튼(intraday)은 daily_collect.yml 을 intraday=true 로 띄워 03_daily_collect.py --partial(PARTIAL_WITH_FLOW=1) 수집 뒤
--     계산(2: 05_compute.py — MA·RS·신호·순위)까지 이어서 돌아 실측 4분 31초(2026-12-30 09:40) 걸립니다.
--     daily_collect.yml 에는 이미 skip_compute 입력이 있어서 intraday=true + skip_compute=true 로 띄우면
--     수집 잡(시세·종목별 투자자 수급·프로그램 + 시장 지수/프로그램 종합)만 돌고 계산(2)·후처리(4)·가상매매·요약은 건너뜁니다.
--     그런데 화면은 owner 토큰으로 page_refresh 만 부를 수 있고(gh_dispatch 는 authenticated 에서 회수됨),
--     page_refresh 목록에는 이 조합을 보내는 key 가 없었습니다. 그래서 key 'intraday_quick' 하나만 더합니다.
--
-- 바꾸는 것: public.page_refresh 함수 본문에
--     when 'intraday_quick' then wf := 'daily_collect.yml'; inp := '{"intraday":"true","skip_compute":"true"}';
--     (장중 시간대 평일 09:05~15:40 KST 에만 허용 — intraday 와 같은 창)
--   한 갈래를 추가할 뿐입니다. 테이블·컬럼·정책·권한 변경 없음. 이미 실행 중인 daily_collect.yml 요청이 있으면
--   기존 3분/60분 중복 방지 검사(workflow = 'daily_collect.yml')가 그대로 걸려 두 번 띄우지 않습니다.
-- 주의: 이 파일은 준비만 한 것이며, Supabase SQL Editor 에서 실행하기 전까지는 화면의 버튼이
--       '업데이트할 수 없는 작업입니다' 로 실패합니다. 프론트(web/index.html)는 이 SQL 을 적용한 뒤 배포합니다.

create or replace function public.page_refresh(p_key text) returns jsonb language plpgsql security definer set search_path = '' as $$
declare k timestamp := now() at time zone 'Asia/Seoul'; m int; wd boolean; wf text; inp jsonb; prev record; rid bigint; lid bigint;
begin
  if not public.is_owner() then raise exception 'owner only' using errcode = '42501'; end if;
  m := extract(hour from k)::int * 60 + extract(minute from k)::int; wd := extract(isodow from k) <= 5;
  wf := p_key || '.yml';
  case p_key
    when 'intraday_quick' then wf := 'daily_collect.yml'; inp := '{"intraday":"true","skip_compute":"true"}';
      if not wd or m < 545 or m >= 940 then return jsonb_build_object('ok', false, 'msg', '장중 시세·수급만은 평일 09:05~15:40에만 받을 수 있습니다'); end if;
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
        'hourly_collect','semi_collect','semi_short','smx_state','sw_engine','surge_news','market_regime','market_warn','vkospi_daily','mcap_gdp','kiwoom_accounts',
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
