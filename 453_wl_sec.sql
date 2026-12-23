-- 당일 주도주 업종 조건(2026-12-23 bj 승인): 업종별 최근 19거래일(d 당일 제외) 평균 등락률의 로그 합. 서버가 오늘 평균을 더해 20일 순위를 매김
-- 업종 = sector_override 우선, 없으면 stocks.sector_krx(v_screener.sector 와 같음). 우선주·ETF·스팩 제외 = 검증실(448_lab.py)과 같은 범위
create or replace function public.wl_sec(d date)
returns table(sector text, s numeric, days int, last_d date)
language sql stable security invoker set search_path = public as $$
  with m as (select st.code, coalesce(o.sector_override, st.sector_krx) sec from stocks st left join sector_override o on o.code = st.code
             where st.security_type = 'STOCK' and st.name !~ '우[A-C]?$|\d우[A-C]?\(|우선주' and st.name !~ '스팩|ETN|KODEX|TIGER|인버스|레버리지'),
  td as (select p.trade_date from daily_price p where p.trade_date < d and p.trade_date > d - 45 and extract(isodow from p.trade_date) < 6 and p.close > 0
         group by 1 having count(*) >= 200 order by 1 desc limit 19),
  x as (select m.sec, p.trade_date, avg(p.change_pct) r from daily_price p join td using (trade_date) join m on m.code = p.code
        where p.close > 0 and abs(p.change_pct) < 31 and m.sec is not null group by 1, 2)
  select sec, sum(ln(1 + r / 100))::numeric, count(*)::int, max(trade_date) from x group by 1
$$;
revoke all on function public.wl_sec(date) from public, anon;
grant execute on function public.wl_sec(date) to authenticated, service_role;
