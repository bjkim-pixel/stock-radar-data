-- 잠정실적(영업(잠정)실적 공정공시) — 정기보고서보다 먼저 나오는 분기 실적. 단위 억원. 확정(stock_earnings src='dart')이 들어오면 화면은 확정 값을 씀.
create table if not exists public.stock_earnings_prelim (
  rcept_no text primary key, code text not null, rcept_dt date not null, report_nm text,
  period text,            -- 'YYYYMM' 분기말
  cons boolean,           -- true = 연결 기준, false = 별도
  sales numeric, op numeric, ni numeric, ni_parent numeric,          -- 당해 분기(3개월)
  sales_cum numeric, op_cum numeric, ni_cum numeric,                 -- 누계
  unit text, parsed boolean not null default false,
  updated_at timestamptz not null default now());
create index if not exists stock_earnings_prelim_code on public.stock_earnings_prelim(code, period);
alter table public.stock_earnings_prelim enable row level security;
drop policy if exists "public read" on public.stock_earnings_prelim;
create policy "public read" on public.stock_earnings_prelim for select using (true);
do $$ begin
  revoke insert, update, delete, truncate, trigger, references on public.stock_earnings_prelim from anon, authenticated;
  grant select on public.stock_earnings_prelim to anon, authenticated;
exception when undefined_object then null; end $$;
