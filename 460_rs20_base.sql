-- 2026-12-30 자동매매 "RS20 상위 추종" 장중 판정용(rs20_base).
-- 기준일 d 이전(오늘 제외) 일봉에서 종목별 "20거래일 전 종가"(close_20)를 돌려줌.
-- 05_metrics.sql daily_metrics 의 개별RS20 과 같은 창:
--   security_type='STOCK' · close>0 · trade_date < d, 종목별 최근 거래일부터 세어 20번째 행(20거래일 전)의 close.
--   (daily_metrics 는 d 행까지 포함해 lag(close,20) — d 를 뺀 목록에서는 최근에서 20번째가 그 행이다)
--   (daily_metrics: lag(close,20) over (partition by code order by trade_date) → ret20 = (close / close_20 - 1) * 100)
-- 오늘 종가(d 의 close)는 부르는 쪽(릴레이 엔진)이 현재 시세로 넣는다:
--   ret20 = (오늘 현재가 / close_20 - 1) * 100 → 유니버스 평균(mkt_ret20) 차감 → round(…, 2) = rs20_vs_mkt
--   → percent_rank() (rs20_vs_mkt 오름차순, 동점은 rank 동일) → round(100 * pctl, 1) = rs20_pctl
create or replace function public.rs20_base(d date)
returns table(code text, base_date date, close_20 numeric)
language sql stable security invoker set search_path = public as $$
  with r as (
    select p.code, p.trade_date, p.close,
      row_number() over (partition by p.code order by p.trade_date desc) rn
    from daily_price p
    join stocks s on s.code = p.code and s.security_type = 'STOCK'
    where p.trade_date < d and p.trade_date > d - 140 and p.close > 0
  )
  select r.code, r.trade_date::date, r.close::numeric
  from r where r.rn = 20
$$;
grant execute on function public.rs20_base(date) to anon, authenticated;
