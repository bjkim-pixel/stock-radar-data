-- 코스피·코스닥 시장 전체 시가총액(일별, KRX Open API 지수 일별시세의 MKTCAP) + 한국 분기 명목 GDP(OECD)
create table if not exists market_cap_daily (
  trade_date date not null,
  market text not null,              -- KOSPI | KOSDAQ
  mktcap numeric not null,           -- 원
  idx_close numeric,
  updated_at timestamptz not null default now(),
  primary key (trade_date, market)
);
create table if not exists gdp_quarterly (
  period text primary key,           -- 2025-Q4
  gdp_krw numeric not null,          -- 원, 분기 명목 GDP(계절조정, 현재가)
  src text not null default 'oecd',
  updated_at timestamptz not null default now()
);
alter table market_cap_daily enable row level security;
alter table gdp_quarterly enable row level security;
drop policy if exists market_cap_daily_read on market_cap_daily;
drop policy if exists gdp_quarterly_read on gdp_quarterly;
create policy market_cap_daily_read on market_cap_daily for select using (true);
create policy gdp_quarterly_read on gdp_quarterly for select using (true);
grant select on public.market_cap_daily, public.gdp_quarterly to anon, authenticated;
