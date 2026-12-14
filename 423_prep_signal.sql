-- 준비 신호(주식무게수 신기록, 시총 1000억~2조) 기록용 가상 추적(주문 없음) — 2026-12-14 bj 승인(기록과 화면)
-- 423_prep_signal.py 가 매 평일 저녁 2026-06-01 이후 전체를 다시 계산해 덮어씀. 자동매매 엔진과 무관. 행 수는 수백 개 수준.
create table if not exists public.prep_signal (
  signal_date   date not null,
  code          text not null,
  name          text,
  sector        text,            -- v_stock_sector(업종 분류)
  cap           numeric,         -- 신호일 시가총액(원)
  wps           numeric,         -- 신호일 주식무게수
  prev_max_wps  numeric,         -- 그 전까지 최고 주식무게수(2025-09 이후)
  sec_peers     int,             -- 업종 동반: 최근 5거래일 같은 업종 다른 종목 신기록 수
  fromhi120     numeric,         -- 120일 고점 대비(종가)
  aligned       boolean,         -- 정배열(종가 > 20일선 > 60일선)
  entry_date    date,            -- 가상 진입일(다음 거래일)
  entry_open    numeric,         -- 가상 진입가(다음 거래일 시가)
  days_held     int,             -- 신호 뒤 지난 거래일
  r_5 numeric, exm_5 numeric, exs_5 numeric,       -- 5거래일 수익 · 시장 대비 · 업종 대비(소수)
  r_10 numeric, exm_10 numeric, exs_10 numeric,
  r_20 numeric, exm_20 numeric, exs_20 numeric,
  r_now numeric, exm_now numeric, exs_now numeric, -- 최근 종가 기준
  updated_at    timestamptz default now(),
  primary key (signal_date, code)
);
alter table public.prep_signal enable row level security;
revoke all on public.prep_signal from anon; grant select on public.prep_signal to authenticated;
drop policy if exists "read_owner" on public.prep_signal; create policy "read_owner" on public.prep_signal for select to authenticated using ((select public.is_owner()));
drop policy if exists "owner_only" on public.prep_signal; create policy "owner_only" on public.prep_signal as restrictive for select to authenticated using ((select public.is_owner()));
