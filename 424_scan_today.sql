-- 오늘의 종목 "스캔" 표용: 기준일 d 에 아래 조건을 만족하는 종목만 돌려줌(일봉 daily_price 기준, 토·일 행 제외).
--  · amt_hi52  : 오늘 거래대금이 직전 250거래일 최고를 넘음(직전 120거래일 이상 있는 종목만)
--  · amt_hi20  : 오늘 거래대금이 직전 20거래일 최고를 넘음
--  · ma20_brk  : 어제 종가 ≤ 어제 20일선 이고 오늘 종가 > 오늘 20일선, 오늘 거래량 ≥ 직전 5일 평균의 100% (v5_pct = 그 비율 %)
--  · rs_flip   : 최근 20거래일(어제까지) 안에 직전 60일 최고 종가(저항선 L)를 종가로 돌파했고, 돌파 후 저가가 L×1.03 이하까지 눌렸으나
--                L×0.97 아래로는 안 내려갔으며 오늘 종가 ≥ L (저항→지지 전환). flip_lvl=L, flip_pct=오늘 종가÷L−1(%)
create or replace function scan_today(d date)
returns table(code text, amt_hi52 boolean, amt_hi20 boolean, ma20_brk boolean, v5_pct numeric, rs_flip boolean, flip_lvl numeric, flip_pct numeric, flip_date date)
language sql stable security invoker set search_path = public as $$
  with r as materialized (
    select * from (
      select code, trade_date, close, low, volume, trade_amount,
        row_number() over (partition by code order by trade_date desc) rn
      from daily_price
      where trade_date <= d and trade_date > d - 380 and extract(dow from trade_date) not in (0,6) and close > 0
    ) x where rn <= 262
  ), a as (
    select code,
      max(trade_date) filter (where rn = 1) td,
      max(trade_amount) filter (where rn = 1) amt, max(volume) filter (where rn = 1) vol, max(close) filter (where rn = 1) cl,
      max(close) filter (where rn = 2) pc,
      max(trade_amount) filter (where rn between 2 and 251) a250, count(*) filter (where rn between 2 and 251) c250,
      max(trade_amount) filter (where rn between 2 and 21) a20, count(*) filter (where rn between 2 and 21) c20,
      avg(volume) filter (where rn between 2 and 6) v5,
      avg(close) filter (where rn <= 20) ma20, avg(close) filter (where rn between 2 and 21) pma20,
      count(*) filter (where rn <= 20) cm, count(*) filter (where rn between 2 and 21) cpm
    from r group by code
  ), bk as (
    select distinct on (b.code) b.code, b.rn brn, b.trade_date b, max(z.close) lvl
    from r b join r z on z.code = b.code and z.rn between b.rn + 1 and b.rn + 60
    where b.rn between 3 and 21
    group by b.code, b.rn, b.trade_date, b.close
    having count(*) = 60 and b.close > max(z.close)
    order by b.code, b.rn
  ), fl as (
    select bk.code, bk.b, bk.lvl, min(x.low) mlow
    from bk join a on a.code = bk.code and a.td = d and a.cl >= bk.lvl
    join r x on x.code = bk.code and x.rn < bk.brn
    group by bk.code, bk.b, bk.lvl
  )
  select a.code,
    (a.c250 >= 120 and a.amt > a.a250) as amt_hi52,
    (a.c20 = 20 and a.amt > a.a20) as amt_hi20,
    (a.cm = 20 and a.cpm = 20 and a.pc <= a.pma20 and a.cl > a.ma20 and a.v5 > 0 and a.vol >= a.v5) as ma20_brk,
    case when a.v5 > 0 then round((a.vol / a.v5 * 100)::numeric, 0) end as v5_pct,
    (fl.code is not null and fl.mlow <= fl.lvl * 1.03 and fl.mlow >= fl.lvl * 0.97) as rs_flip,
    fl.lvl::numeric,
    case when fl.code is not null then round(((a.cl::numeric / fl.lvl - 1) * 100), 1) end,
    fl.b
  from a left join fl on fl.code = a.code
  where a.td = d and (
       (a.c250 >= 120 and a.amt > a.a250) or (a.c20 = 20 and a.amt > a.a20)
    or (a.cm = 20 and a.cpm = 20 and a.pc <= a.pma20 and a.cl > a.ma20 and a.v5 > 0 and a.vol >= a.v5)
    or (fl.code is not null and fl.mlow <= fl.lvl * 1.03 and fl.mlow >= fl.lvl * 0.97))
$$;
grant execute on function scan_today(date) to anon, authenticated;

create table if not exists public.scan_daily (
  trade_date date not null, code text not null,
  amt_hi52 boolean, amt_hi20 boolean, ma20_brk boolean, v5_pct numeric, rs_flip boolean, flip_lvl numeric, flip_pct numeric, flip_date date,
  computed_at timestamptz not null default now(), primary key (trade_date, code)
);
alter table public.scan_daily enable row level security;
drop policy if exists "public read" on public.scan_daily;
create policy "public read" on public.scan_daily for select using (true);
revoke insert, update, delete, truncate, trigger, references on public.scan_daily from anon, authenticated;
grant select on public.scan_daily to anon, authenticated;

-- 최근 거래일 하루치를 통째로 교체. 서비스 키·DB 직접 연결로만 실행.
create or replace function public.refresh_scan_daily() returns integer
language plpgsql security definer set search_path = public as $$
declare d date; n int;
begin
  select max(trade_date) into d from daily_price where extract(dow from trade_date) not in (0,6);
  if d is null then return 0; end if;
  drop table if exists pg_temp._sc;
  create temp table _sc on commit drop as select * from public.scan_today(d);
  select count(*) into n from _sc;
  delete from public.scan_daily;
  insert into public.scan_daily (trade_date, code, amt_hi52, amt_hi20, ma20_brk, v5_pct, rs_flip, flip_lvl, flip_pct, flip_date)
  select d, code, amt_hi52, amt_hi20, ma20_brk, v5_pct, rs_flip, flip_lvl, flip_pct, flip_date from _sc;
  return n;
end $$;
revoke all on function public.refresh_scan_daily() from public, anon, authenticated;
