-- 주도주 종가 진입 G 규칙 기록용(주문 없음) 4주 추적 — 2026-12-11 승인(bj "4주 기록해 봐")
-- 규칙: 시총 1000억·거래대금 10억 이상, 상승률 29% 미만, 20일 +100% 미만 중 주식무게수 상위 10종목을 종가에 사서 5일 보유(매일 1/5씩)
--       시총 1000억 이상 동일가중 지수가 20일 평균 아래면 다음 날은 주식 대신 KODEX 인버스(114800)
-- 412_g_shadow.py 가 매 평일 저녁 처음부터 다시 계산해 덮어씀(데이터 정정 반영). 자동매매 엔진과 무관.
create table if not exists public.g_shadow (
  trade_date  date primary key,
  mode        text,            -- 이날 들고 있던 것(전날 종가에 정함): stock | inverse
  next_mode   text,            -- 이날 종가에 정한 다음 날 포지션
  ew_above    boolean,         -- 동일가중 지수 > 20일 평균
  picks       jsonb,           -- 이날 종가 선정 10종목 [{code,name,wps,chg}]
  raw_ret     numeric,         -- 주식 쪽 수익(5개 묶음 평균, 진입 비용 0.25%/5 차감)
  inv_ret     numeric,         -- 인버스 수익
  ret         numeric,         -- 실제 적용 수익(전환 시 0.1% 차감)
  eq          numeric,         -- 누적(시작 1)
  kospi_ret   numeric, kospi_eq numeric, inv_eq numeric, ew_ret numeric, ew_eq numeric,
  updated_at  timestamptz default now()
);
alter table public.g_shadow enable row level security;
