-- 시장경보(투자주의·경고·위험)·단기과열·VI 상태 — 하루 1회/수동 수집(2026-12-01~). 과거 이력은 쌓지 않고 오늘부터.
create table if not exists market_warn (
  code        text not null,
  snap_date   date not null,
  name        text,
  warn_cls    text,            -- 00 없음 · 01 투자주의 · 02 투자경고 · 03 투자위험 (KIS mrkt_warn_cls_code)
  short_over  boolean,         -- 단기과열종목
  vi          text,            -- VI 발동 상태(KIS vi_cls_code, 수집 시점)
  stat_cls    text,            -- KIS iscd_stat_cls_code (51 관리, 58 거래정지 …)
  halted      boolean,         -- 거래정지(temp_stop_yn)
  caution_yn  boolean,         -- 투자유의/환기 등(invt_caful_yn)
  price       numeric,
  chg_pct     numeric,
  since       date,            -- 현재 단계가 시작된 날(이 수집기가 처음 본 날)
  since_known boolean default false,  -- false = 수집 시작 전부터 이미 그 단계였음(실제 지정일은 모름)
  forecast    jsonb,           -- 다음 단계 도달 가격·날짜 예상
  heat        jsonb,           -- 단기과열 근접도(가격·회전율·변동성 비율)
  updated_at  timestamptz default now(),
  primary key (code, snap_date)
);
create index if not exists market_warn_date on market_warn(snap_date);
alter table market_warn enable row level security;
do $$ begin
  if not exists (select 1 from pg_policies where tablename='market_warn' and policyname='market_warn_read') then
    create policy market_warn_read on market_warn for select using (true);
  end if;
end $$;
grant select on market_warn to anon, authenticated;
create or replace view v_market_warn_latest as
  select * from market_warn where snap_date=(select max(snap_date) from market_warn);
grant select on v_market_warn_latest to anon, authenticated;
