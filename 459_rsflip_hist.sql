-- 2026-12-30 자동매매 "R/S Flip 저항의 지지 전환 추종" 장중 판정용(rsflip_hist).
-- 기준일 d 이전(오늘 제외) 일봉으로, 종목별 "가장 최근 돌파" 하나를 골라 돌려줌:
--   돌파 = 최근 20거래일 안(2~20거래일 전)의 어떤 날 b 가 그 앞 60거래일 최고 종가(L)를 종가로 넘은 날(60거래일이 모두 있어야 함).
--   bdate = b, brn = d 의 어제를 1 로 센 b 의 순번, flip_lvl = L, mlow = b 다음 날부터 어제까지의 최저 저가, nlow = 그 일수.
-- scan_today(d) 의 rs_flip 과 같은 창 · 같은 조건(주말 제외 · close>0 · 가장 최근 돌파 하나만 · 60거래일 완비)이고,
-- 오늘 종가(d 의 close)와 오늘 저가(d 의 low)는 부르는 쪽(릴레이 엔진)이 현재 시세로 넣는다:
--   rs_flip = 오늘 종가 ≥ L  그리고  0.97×L ≤ min(mlow, 오늘 저가) ≤ 1.03×L
--   flip_pct = 오늘 종가 ÷ L − 1(%), flip_date = bdate
create or replace function public.rsflip_hist(d date)
returns table(code text, bdate date, brn int, flip_lvl numeric, mlow numeric, nlow int)
language sql stable security invoker set search_path = public as $$
  with r as materialized (
    select * from (
      select code, trade_date, close, low,
        row_number() over (partition by code order by trade_date desc) rn
      from daily_price
      where trade_date < d and trade_date > d - 140 and extract(dow from trade_date) not in (0,6) and close > 0
    ) x where rn <= 100
  ), bk as (
    select distinct on (b.code) b.code, b.rn brn, b.trade_date b, max(z.close) lvl
    from r b join r z on z.code = b.code and z.rn between b.rn + 1 and b.rn + 60
    where b.rn between 2 and 20
    group by b.code, b.rn, b.trade_date, b.close
    having count(*) = 60 and b.close > max(z.close)
    order by b.code, b.rn
  )
  select bk.code, bk.b::date, bk.brn::int, bk.lvl::numeric, min(x.low)::numeric, count(x.low)::int
  from bk join r x on x.code = bk.code and x.rn < bk.brn
  group by bk.code, bk.b, bk.brn, bk.lvl
$$;
grant execute on function public.rsflip_hist(date) to anon, authenticated;
