-- 국면 전략 개편(2026-12-23): 성과를 그날 기록으로 고정(ver=2) · 외국인 매집 순위(sw_basket, 자동매매 P 전략이 다음 거래일 15:10 에 읽음)
alter table public.sw_daily add column if not exists ver integer not null default 1;
alter table public.sw_daily add column if not exists n_basket integer;
create table if not exists public.sw_basket (d date primary key, payload jsonb not null, updated_at timestamptz not null default now());
alter table public.sw_basket enable row level security;
do $$ begin
  if not exists (select 1 from pg_policies where tablename = 'sw_basket' and policyname = 'read_owner') then
    create policy read_owner on public.sw_basket for select to authenticated using ((select public.is_owner()));
  end if;
end $$;
revoke all on public.sw_basket from anon, authenticated;
grant select on public.sw_basket to authenticated;
insert into public._anon_lock_list values ('sw_basket','r') on conflict (relname) do nothing;
-- 짝꿍매매 "아직 안 오른 짝꿍": 종목별로 가장 비슷하게 움직이는 같은 업종 종목(최신 1행)
create table if not exists public.pair_map (d date primary key, payload jsonb not null, updated_at timestamptz not null default now());
alter table public.pair_map enable row level security;
do $$ begin
  if not exists (select 1 from pg_policies where tablename = 'pair_map' and policyname = 'read_owner') then
    create policy read_owner on public.pair_map for select to authenticated using ((select public.is_owner()));
  end if;
end $$;
revoke all on public.pair_map from anon, authenticated;
grant select on public.pair_map to authenticated;
insert into public._anon_lock_list values ('pair_map','r') on conflict (relname) do nothing;
