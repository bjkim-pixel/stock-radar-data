-- 화면 조회 속도(2026-12-23): 매번 새로 계산하던 무거운 뷰를 미리 계산한 표(vc_*)에서 읽는다
--  · 신선도: 원본 표의 변경 횟수(view_src_key)가 계산 때와 같을 때만 저장본을 쓰고, 다르면 예전처럼 바로 계산 → 옛 값이 보일 일이 없음
--  · 갱신: pg_cron 5분마다 바뀐 것만 다시 계산(refresh_view_caches). data_version 에서 vc_* 는 빼서 브라우저 캐시를 헛되이 지우지 않음
create table if not exists public.vc_meta (name text primary key, src_key text, at timestamptz default now());
create or replace function public.view_src_key(t text[]) returns text language sql stable security definer set search_path = public, pg_catalog as $$
  select string_agg(relname || ':' || (n_tup_ins + n_tup_upd + n_tup_del), ',' order by relname) from pg_stat_user_tables where schemaname = 'public' and relname = any (t) $$;
create table if not exists public.vc_etf_screener as select * from public.v_etf_screener limit 0;
create table if not exists public.vc_global_ret as select * from public.v_global_ret limit 0;
create table if not exists public.vc_lead_now as select * from public.v_lead_now limit 0;
do $$ declare r text; begin
  foreach r in array array['vc_meta','vc_etf_screener','vc_global_ret','vc_lead_now'] loop
    execute format('alter table public.%I enable row level security', r);
    if not exists (select 1 from pg_policies where tablename = r and policyname = 'read_owner') then
      execute format('create policy read_owner on public.%I for select to authenticated using ((select public.is_owner()))', r);
    end if;
    execute format('revoke all on public.%I from anon, authenticated', r);
    execute format('grant select on public.%I to authenticated', r);
  end loop;
  if to_regclass('public.v_global_ret_live') is null then alter view public.v_global_ret rename to v_global_ret_live; end if;
  if to_regclass('public.v_lead_now_live') is null then alter view public.v_lead_now rename to v_lead_now_live; end if;
end $$;
create or replace function public.vc_src(n text) returns text[] language sql immutable as $$
  select case n when 'etf' then array['etf_daily','etf_master','daily_price']
                when 'grk' then array['daily_price','etf_daily','us_daily','us_master','stocks','etf_master','sector_override']
                when 'lead' then array['daily_price','daily_flow'] end $$;
-- ETF 이평·신고가: 최신 거래일만. 저장본이 낡았으면 0행 → 화면이 v_etf_screener 로 다시 물음
create or replace view public.v_etf_screener_now with (security_invoker = on) as
  select c.* from public.vc_etf_screener c where (select src_key from public.vc_meta where name = 'etf') = (select public.view_src_key(public.vc_src('etf')));
create or replace view public.v_global_ret with (security_invoker = on) as
  select c.* from public.vc_global_ret c where (select src_key from public.vc_meta where name = 'grk') = (select public.view_src_key(public.vc_src('grk')))
  union all
  select l.* from public.v_global_ret_live l where (select src_key from public.vc_meta where name = 'grk') is distinct from (select public.view_src_key(public.vc_src('grk')));
create or replace view public.v_lead_now with (security_invoker = on) as
  select c.* from public.vc_lead_now c where (select src_key from public.vc_meta where name = 'lead') = (select public.view_src_key(public.vc_src('lead')))
  union all
  select l.* from public.v_lead_now_live l where (select src_key from public.vc_meta where name = 'lead') is distinct from (select public.view_src_key(public.vc_src('lead')));
revoke all on public.v_etf_screener_now, public.v_global_ret, public.v_lead_now, public.v_global_ret_live, public.v_lead_now_live from anon;
grant select on public.v_etf_screener_now, public.v_global_ret, public.v_lead_now, public.v_global_ret_live, public.v_lead_now_live to authenticated;
create or replace function public.refresh_view_caches() returns text language plpgsql set search_path = public as $$
declare n text; k text; res text := '';
begin
  foreach n in array array['lead','etf','grk'] loop
    k := view_src_key(vc_src(n));
    if exists (select 1 from vc_meta where name = n and src_key = k) then continue; end if;
    if n = 'lead' then delete from vc_lead_now where true; insert into vc_lead_now select * from v_lead_now_live;
    elsif n = 'etf' then delete from vc_etf_screener where true; insert into vc_etf_screener select * from v_etf_screener where trade_date = (select max(trade_date) from etf_daily);
    else delete from vc_global_ret where true; insert into vc_global_ret select * from v_global_ret_live; end if;
    insert into vc_meta values (n, k, now()) on conflict (name) do update set src_key = excluded.src_key, at = now();
    res := res || n || ' ';
  end loop;
  return res;
end $$;
revoke all on function public.refresh_view_caches() from public, anon, authenticated;
grant execute on function public.view_src_key(text[]), public.vc_src(text) to authenticated;
insert into public._anon_lock_list values ('vc_meta','r'),('vc_etf_screener','r'),('vc_global_ret','r'),('vc_lead_now','r'),('v_etf_screener_now','v'),('v_lead_now_live','v'),('v_global_ret_live','v'),('v_global_ret','v') on conflict (relname) do nothing;
select cron.schedule('view_caches', '*/5 * * * *', 'select public.refresh_view_caches()');
-- data_version: vc_* 제외 / v_sector_rank: 최근 70일만 읽음(20일 창 계산이라 결과 동일, 다르면 중단)
do $$ declare d text; h1 text; h2 text; f text; begin
  select md5(string_agg(row_to_json(x)::text,'|' order by sector)) into h1 from v_sector_rank x;
  select pg_get_viewdef('public.v_sector_rank'::regclass) into d;
  if d not like '%- 70%' then
    d := replace(d, 'WHERE (sector_daily.market = ''ALL''::text)', 'WHERE sector_daily.market = ''ALL''::text AND sector_daily.trade_date >= (( SELECT max(m.trade_date) FROM sector_daily m) - 70)');
    if d not like '%- 70%' then raise exception 'not replaced'; end if;
    execute 'create or replace view public.v_sector_rank with (security_invoker = true) as ' || d;
  end if;
  select md5(string_agg(row_to_json(x)::text,'|' order by sector)) into h2 from v_sector_rank x;
  if h1 is distinct from h2 then raise exception 'v_sector_rank 값이 달라짐'; end if;
  select pg_get_functiondef('public.data_version'::regproc) into f;
  if f not like '%vc\\\_%' then f := replace(f, 'and relname not like ''auto\_%''', 'and relname not like ''auto\_%'' and relname not like ''vc\_%'''); execute f; end if;
end $$;
select public.refresh_view_caches();
notify pgrst, 'reload schema';
-- 매집 비율(최근 ÷ 8월·10월 기준일): 날짜별 계좌수 전체(480KB·3번 조회) 대신 비율만 한 번에. 기준일 기록이 없으면 null → 화면이 예전 방식으로 계산
create or replace function public.kw_ratio(b1 date, b2 date) returns jsonb language sql stable security invoker set search_path = public as $$
  with l as (select max(snap_date) d from kiwoom_accounts),
  x as (select code, max(accounts) filter (where snap_date = l.d) c, max(accounts) filter (where snap_date = b1) a, max(accounts) filter (where snap_date = b2) b
        from kiwoom_accounts, l where snap_date in (l.d, b1, b2) group by code)
  select case when exists (select 1 from kiwoom_accounts where snap_date = b1) and exists (select 1 from kiwoom_accounts where snap_date = b2)
         then (select jsonb_object_agg(code, jsonb_build_array(round(c::numeric / nullif(a,0), 4), round(c::numeric / nullif(b,0), 4))) from x where c > 0) end $$;
revoke all on function public.kw_ratio(date, date) from public, anon;
grant execute on function public.kw_ratio(date, date) to authenticated;
notify pgrst, 'reload schema';
-- ETF 상세(2026-12-23): v_etf_chart 는 모든 ETF 의 순위까지 계산한 뒤 한 종목만 꺼내 1.4~6.7초 → 그 종목 일봉만 읽음. v_etf_summary 는 저장본(vc_etf_screener)에서. 적용 때 전체 49,624행이 이전과 같음을 확인
do $$ declare c text; begin
  if to_regclass('public.v_etf_summary_live') is null then alter view public.v_etf_summary rename to v_etf_summary_live; end if;
  execute $v$create or replace view public.v_etf_chart with (security_invoker = true) as
   select e.code, e.trade_date, e.close, e.open, e.high, e.low, e.volume, e.change_pct, e.ma5, e.ma20, e.ma60, e.ma120 from (
    select d.code, d.trade_date, d.close, d.open, d.high, d.low, d.volume,
      round(((d.close / nullif(lag(d.close, 1) over w, 0::numeric)) - 1::numeric) * 100::numeric, 2) as change_pct,
      case when count(*) over (w rows between 4 preceding and current row) >= 5 then round(avg(d.close) over (w rows between 4 preceding and current row), 2) end as ma5,
      case when count(*) over (w rows between 19 preceding and current row) >= 20 then round(avg(d.close) over (w rows between 19 preceding and current row), 2) end as ma20,
      case when count(*) over (w rows between 59 preceding and current row) >= 60 then round(avg(d.close) over (w rows between 59 preceding and current row), 2) end as ma60,
      case when count(*) over (w rows between 119 preceding and current row) >= 120 then round(avg(d.close) over (w rows between 119 preceding and current row), 2) end as ma120
    from public.etf_daily d window w as (partition by d.code order by d.trade_date)) e
   where e.close > 0::numeric and exists (select 1 from public.etf_master m where m.code = e.code)$v$;
  select string_agg(quote_ident(column_name), ',' order by ordinal_position) into c from information_schema.columns where table_schema='public' and table_name = 'v_etf_summary_live';
  execute format($v$create or replace view public.v_etf_summary with (security_invoker = true) as
    select %1$s from public.vc_etf_screener c where (select src_key from public.vc_meta where name = 'etf') = (select public.view_src_key(public.vc_src('etf')))
    union all
    select %1$s from public.v_etf_summary_live l where (select src_key from public.vc_meta where name = 'etf') is distinct from (select public.view_src_key(public.vc_src('etf')))$v$, c);
  revoke all on public.v_etf_summary, public.v_etf_summary_live from anon;
  grant select on public.v_etf_summary, public.v_etf_summary_live to authenticated;
  insert into public._anon_lock_list values ('v_etf_summary_live','v') on conflict (relname) do nothing;
end $$;
notify pgrst, 'reload schema';
