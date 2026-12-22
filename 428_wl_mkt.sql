-- 당일 주도주(2026-12-22): 전체 종목(STOCK) 평균 등락률 — 시장 조건(평균 지수가 20일선 위) 계산용. d 당일은 빼고 최근 약 50거래일
create or replace function public.wl_mkt(d date)
returns table(trade_date date, r numeric, n int)
language sql stable security invoker set search_path = public as $$
  select p.trade_date, avg(p.change_pct)::numeric, count(*)::int
  from daily_price p join stocks s on s.code = p.code and s.security_type = 'STOCK'
  where p.trade_date < d and p.trade_date > d - 75 and extract(isodow from p.trade_date) < 6 and p.close > 0 and p.volume > 0 and abs(p.change_pct) < 31
  group by 1 having count(*) >= 200 order by 1
$$;
grant execute on function public.wl_mkt(date) to anon, authenticated, service_role;
