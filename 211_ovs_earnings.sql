-- 해외 종목(us_master, ETF 제외) 실적 — 2026-12-17. 쓰기는 Actions(211_ovs_earnings_collect.py)만.
-- 단위: 금액은 보고 통화(ccy) 백만 단위(네이버 해외 재무 그대로), EPS·BPS는 보고 통화 1주당, ROA·ROE %, PER·PBR 배.
-- freq: A=연간, Q=분기. period: 'YYYYMM'(회계 기간 끝 달), end_date: 회계 기간 끝 날짜. op_profit = EBIT(영업이익).
-- 국내 stock_earnings 와 따로 둠(다른 화면이 stock_earnings 를 전 종목으로 한꺼번에 읽기 때문). 여러 번 실행해도 안전.
create table if not exists public.ovs_earnings (
  code        text not null,          -- us_master.code
  freq        text not null,
  period      text not null,
  end_date    date,
  ccy         text,                   -- 보고 통화(USD CNY JPY TWD …, 거래 통화와 다를 수 있음)
  sales numeric, op_profit numeric, net_income numeric, ebitda numeric, pretax numeric,
  eps numeric, bps numeric, roe numeric, roa numeric, per numeric, pbr numeric,
  ocf numeric, capex numeric,         -- 영업활동현금흐름·유형자산 취득(미국 SEC 보강용, 비어 있을 수 있음)
  is_est      boolean not null default false,
  src         text,                   -- naver / sec / naver+sec
  ncode       text,                   -- 네이버 해외 종목코드(CRWD.O, BRKb …)
  updated_at  timestamptz not null default now(),
  primary key (code, freq, period)
);
do $$
declare t text := 'ovs_earnings';
begin
  execute format('alter table public.%I enable row level security', t);
  execute format('revoke insert, update, delete, truncate, trigger, references on public.%I from anon, authenticated', t);
  execute format('drop policy if exists "public read" on public.%I', t);
  execute format('drop policy if exists "read_owner" on public.%I', t);
  if to_regprocedure('public.is_owner()') is not null and exists (select 1 from pg_class where relname = '_anon_lock_list' and relnamespace = 'public'::regnamespace) then
    execute format('revoke select on public.%I from anon', t);
    execute format('grant select on public.%I to authenticated', t);
    execute format('create policy "read_owner" on public.%I for select to authenticated using ((select public.is_owner()))', t);
    execute format('insert into public._anon_lock_list values (%L, %L) on conflict (relname) do nothing', t, 'r');
  else
    execute format('grant select on public.%I to anon, authenticated', t);
    execute format('create policy "public read" on public.%I for select using (true)', t);
  end if;
end $$;
notify pgrst, 'reload schema';
