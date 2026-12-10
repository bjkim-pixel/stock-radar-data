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
-- 주봉용: 매주 마지막 거래일 값(주 시작 = 월요일). PostgREST 1회 1,000행 제한 때문에 시장별 868주(17년)로 줄임
create or replace view market_cap_weekly with (security_invoker=true) as
  select distinct on (date_trunc('week', trade_date), market)
    (date_trunc('week', trade_date))::date as wk, market, trade_date, mktcap, idx_close
  from market_cap_daily
  order by date_trunc('week', trade_date), market, trade_date desc;
grant select on public.market_cap_weekly to anon, authenticated;
-- World Bank: 상장 국내기업 시가총액 ÷ GDP(%), 연간(한국·미국·일본·중국)
create table if not exists wb_mcap_gdp (
  country text not null,             -- KOR | USA | JPN | CHN
  year int not null,
  pct numeric not null,
  updated_at timestamptz not null default now(),
  primary key (country, year)
);
alter table wb_mcap_gdp enable row level security;
drop policy if exists wb_mcap_gdp_read on wb_mcap_gdp;
create policy wb_mcap_gdp_read on wb_mcap_gdp for select using (true);
grant select on public.wb_mcap_gdp to anon, authenticated;
