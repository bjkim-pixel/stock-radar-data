-- 2026-12-21 자동매매 "오늘의 종목 추종"(52주 신고가 · 거래대금 신기록) 장중 판정용.
-- 기준일 d 이전(오늘 제외) 일봉으로 종목별 직전 250거래일·20거래일 최고 거래대금과 일수를 돌려줌.
-- scan_today(d) 의 amt_hi52(직전 250일 최고 초과 · 120일 이상)·amt_hi20(직전 20일 최고 초과 · 20일) 과 같은 창.
create or replace function public.tf_hist(d date)
returns table(code text, a250 numeric, c250 int, a20 numeric, c20 int)
language sql stable security invoker set search_path = public as $$
  with r as (
    select code, trade_amount, row_number() over (partition by code order by trade_date desc) rn
    from daily_price
    where trade_date < d and trade_date > d - 380 and extract(dow from trade_date) not in (0,6) and close > 0
  )
  select code,
    max(trade_amount) filter (where rn <= 250)::numeric, (count(*) filter (where rn <= 250))::int,
    max(trade_amount) filter (where rn <= 20)::numeric, (count(*) filter (where rn <= 20))::int
  from r group by code
$$;
grant execute on function public.tf_hist(date) to anon, authenticated;
