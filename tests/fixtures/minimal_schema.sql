-- STOCK RADAR · 05_metrics.sql 회귀 테스트용 최소 스키마
-- 운영 스키마(01_schema.sql + 마이그레이션 55/56/63/72)에서
-- 05_metrics.sql 이 읽고 쓰는 테이블·컬럼·뷰만 옮긴 것. PGlite(PostgreSQL 17 WASM)에서 실행된다.
-- RLS·트리거·auth.users 의존성은 계산 로직과 무관하므로 제외.

create table stocks (
  code            text primary key,
  name            text not null,
  market          text,
  security_type   text not null default 'STOCK',
  sector_krx      text,
  sector_kis      text,
  sector_kis_lcls text,
  listed_shares   bigint,
  is_admin_issue  boolean default false,
  is_trade_halt   boolean default false,
  market_warn     text,
  is_active       boolean default true,
  first_seen      date,
  last_seen       date,
  updated_at      timestamptz default now()
);

create table sector_override (
  code             text primary key references stocks(code),
  sector_override  text not null,
  note             text,
  created_at       timestamptz not null default now()
);

create view v_stock_sector as
select s.code, coalesce(so.sector_override, s.sector_krx) as sector
from stocks s
left join sector_override so on so.code = s.code;

create table daily_price (
  trade_date      date   not null,
  code            text   not null references stocks(code) on delete cascade,
  open            bigint,
  high            bigint,
  low             bigint,
  close           bigint,
  change          bigint,
  change_pct      numeric(10,4),
  volume          bigint,
  trade_amount    bigint,
  market_cap      bigint,
  listed_shares   bigint,
  source          text default 'KIS',
  is_partial      boolean default false,
  weight_per_share numeric(18,10)
    generated always as (
      case when listed_shares > 0 then change_pct * volume::numeric / listed_shares end
    ) stored,
  primary key (trade_date, code)
);

create table daily_flow (
  trade_date        date not null,
  code              text not null references stocks(code) on delete cascade,
  foreign_net       bigint,
  inst_net          bigint,
  fin_inv_net       bigint,
  inv_trust_net     bigint,
  pension_net       bigint,
  pe_net            bigint,
  individual_net    bigint,
  source            text default 'KIS',
  is_partial        boolean default false,
  smart_net         bigint generated always as (
                      coalesce(foreign_net,0) + coalesce(inst_net,0)
                    ) stored,
  primary key (trade_date, code)
);

create table market_daily (
  trade_date       date not null,
  market           text not null,
  index_close      numeric(14,2),
  index_change     numeric(14,2),
  index_change_pct numeric(10,4),
  index_ma20       numeric(14,2),
  total_amount     bigint,
  foreign_net      bigint,
  inst_net         bigint,
  individual_net   bigint,
  regime           text,
  primary key (trade_date, market)
);

create table sector_daily (
  trade_date      date not null,
  sector          text not null,
  market          text not null default 'ALL',
  avg_change_pct  numeric(10,4),
  total_amount    bigint,
  foreign_net     bigint,
  inst_net        bigint,
  smart_net       bigint,
  stock_count     integer,
  rs20            numeric(14,6),
  rs_rank         integer,
  rs5             numeric(14,6),
  rs5_rank        integer,
  rs5_top5_streak smallint,
  primary key (trade_date, sector, market)
);

create table daily_metrics (
  trade_date            date not null,
  code                  text not null references stocks(code) on delete cascade,
  ma5                   numeric(14,2),
  ma10                  numeric(14,2),
  ma20                  numeric(14,2),
  ma60                  numeric(14,2),
  ma120                 numeric(14,2),
  above_ma20            boolean,
  ma_aligned            boolean,
  amt_avg20             bigint,
  amt_ratio20           numeric(10,2),
  vol_avg20             bigint,
  vol_ratio20           numeric(10,2),
  quarter_amt           bigint,
  high_period           bigint,
  high_period_date      date,
  pct_from_high         numeric(10,2),
  is_new_high           boolean,
  near_high             boolean,
  high_60d              bigint,
  data_span_days        integer,
  high_label            text,
  foreign_cum5          bigint,
  foreign_cum20         bigint,
  inst_cum5             bigint,
  inst_cum20            bigint,
  smart_cum5            bigint,
  smart_cum20           bigint,
  smart_cum5_prev       bigint,
  smart_cum5_cap_pct    numeric(12,6),
  smart_cum20_cap_pct   numeric(12,6),
  foreign_slope         numeric(14,6),
  inst_slope            numeric(14,6),
  flow_lead             text,
  consec_both_buy       integer default 0,
  consec_both_sell      integer default 0,
  inst_lead_field       text,
  inst_lead_value       bigint,
  vol_avg20_prev        bigint,
  vol_ratio20_prev      numeric(12,2),
  high_all_prev         bigint,
  is_new_high_all       boolean,
  nonpersonal_net       bigint,
  weight_rank           integer,
  cap_rank              integer,
  pick_score            numeric(10,2),
  rs20_vs_mkt           numeric(10,2),
  rs5_vs_mkt            numeric(10,2),
  rs20_pctl             numeric(5,2),
  rs5_pctl              numeric(5,2),
  above_high_supply_eok numeric(14,2),
  computed_at           timestamptz default now(),
  primary key (trade_date, code)
);

create table ingest_log (
  id          bigserial primary key,
  job         text not null,
  trade_date  date,
  status      text not null,
  row_count   integer,
  duration_ms integer,
  message     text,
  ran_at      timestamptz default now()
);
