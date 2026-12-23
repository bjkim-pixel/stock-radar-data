-- 화면 조회 속도(2026-12-23): 업종·테마 시장별 수급(v_sector_flow_market, 처음 열 때 1.5초)도 449 와 같은 방식으로 미리 계산
--  원본 표가 계산 때와 같으면 저장본(vc_sector_flow_market), 바뀌었으면 예전처럼 바로 계산(_live). 5분마다 refresh_view_caches 가 갱신
do $$ begin
  if to_regclass('public.v_sector_flow_market_live') is null then alter view public.v_sector_flow_market rename to v_sector_flow_market_live; end if;
end $$;
create table if not exists public.vc_sector_flow_market as select * from public.v_sector_flow_market_live limit 0;
alter table public.vc_sector_flow_market enable row level security;
do $$ begin
  if not exists (select 1 from pg_policies where tablename = 'vc_sector_flow_market' and policyname = 'read_owner') then
    create policy read_owner on public.vc_sector_flow_market for select to authenticated using ((select public.is_owner()));
  end if;
end $$;
create or replace function public.vc_src(n text) returns text[] language sql immutable as $$
  select case n when 'etf' then array['etf_daily','etf_master','daily_price']
                when 'grk' then array['daily_price','etf_daily','us_daily','us_master','stocks','etf_master','sector_override']
                when 'lead' then array['daily_price','daily_flow']
                when 'sfm' then array['daily_price','daily_flow','market_daily','stocks','sector_override'] end $$;
create or replace view public.v_sector_flow_market with (security_invoker = on) as
  select c.* from public.vc_sector_flow_market c where (select src_key from public.vc_meta where name = 'sfm') = (select public.view_src_key(public.vc_src('sfm')))
  union all
  select l.* from public.v_sector_flow_market_live l where (select src_key from public.vc_meta where name = 'sfm') is distinct from (select public.view_src_key(public.vc_src('sfm')));
revoke all on public.vc_sector_flow_market, public.v_sector_flow_market, public.v_sector_flow_market_live from anon, authenticated;
grant select on public.vc_sector_flow_market, public.v_sector_flow_market, public.v_sector_flow_market_live to authenticated;
create or replace function public.refresh_view_caches() returns text language plpgsql set search_path = public as $$
declare n text; k text; res text := '';
begin
  foreach n in array array['lead','etf','grk','sfm'] loop
    k := view_src_key(vc_src(n));
    if exists (select 1 from vc_meta where name = n and src_key = k) then continue; end if;
    if n = 'lead' then delete from vc_lead_now where true; insert into vc_lead_now select * from v_lead_now_live;
    elsif n = 'etf' then delete from vc_etf_screener where true; insert into vc_etf_screener select * from v_etf_screener where trade_date = (select max(trade_date) from etf_daily);
    elsif n = 'sfm' then delete from vc_sector_flow_market where true; insert into vc_sector_flow_market select * from v_sector_flow_market_live;
    else delete from vc_global_ret where true; insert into vc_global_ret select * from v_global_ret_live; end if;
    insert into vc_meta values (n, k, now()) on conflict (name) do update set src_key = excluded.src_key, at = now();
    res := res || n || ' ';
  end loop;
  return res;
end $$;
revoke all on function public.refresh_view_caches() from public, anon, authenticated;
insert into public._anon_lock_list values ('vc_sector_flow_market','r'),('v_sector_flow_market_live','v') on conflict (relname) do nothing;
select public.refresh_view_caches();
