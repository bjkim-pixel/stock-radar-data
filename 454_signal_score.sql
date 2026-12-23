-- 신호 화면의 "최근 성적"(2026-12-23 bj 승인) — 하루 한 번 마감 후처리(post_compute)에서 refresh_signal_score() 로 전부 다시 계산.
-- 공통 규칙(모든 신호 같음): 신호가 난 다음 거래일 시가에 사서 20거래일 뒤 종가까지. 수수료·세금은 빼지 않음.
--   비교 대상 = 같은 날 산 것으로 본 우리 DB 보통주(시총 1천억 이상) 전체의 평균. 그날 우리 DB에 등록돼 있던 종목만(나중에 추가한 종목으로 부풀지 않게).
--   기간 중 하루 31% 넘게 움직인 기록(거래정지 재개·권리락 등 가격 단절)이 있으면 뺌.
-- 신호는 모두 "그날까지 아는 값"으로만 고름(화면의 역대 1·2위는 나중 날짜까지 보고 정하므로 그대로 쓰면 성적이 부풀려짐).
--   acc  매집 종목   : 계좌수를 넣은 날(기준일 400종목 이상)마다 가장 최근 8월 기준일(8월 마지막 기록, 2026년은 8/14) 대비 비율이 가장 낮은 20종목
--   pe   사모 추종   : 5거래일마다 최근 120거래일 사모 순매수 ÷ 시총 상위 20종목(우선주·리츠·스팩 제외)
--   maup 정배열      : 5거래일마다 종가>5>20>60>120일선인 종목 전부
--   wt   주식무게수  : 무게/주식수가 그날까지 역대 1·2위인 날(이력 60거래일 이상)
--   gap  종가베팅    : 전일 종가보다 시가가 5% 이상 높았던 날
-- 구간: r = 결과가 나온 최근 60거래일 신호, p = 그 전 신호, o = 아직 20거래일이 안 지난 신호(최근 종가까지)
create table if not exists public.signal_score (
  key text not null, per text not null, n int not null, days int not null, d_from date, d_to date,
  ret numeric, ex numeric, ex_med numeric, win numeric, win_all numeric, as_of date not null, updated_at timestamptz not null default now(),
  primary key (key, per));
alter table public.signal_score add column if not exists win_all numeric;   -- 같은 날들에 아무 종목이나 샀을 때 평균을 이긴 비율(소수가 크게 올라 평균을 끌어올려서 보통 50%보다 낮음)
alter table public.signal_score enable row level security;
do $$ begin
  if not exists (select 1 from pg_policies where tablename = 'signal_score' and policyname = 'read_owner') then
    create policy read_owner on public.signal_score for select to authenticated using ((select public.is_owner()));
  end if;
end $$;
revoke all on public.signal_score from anon, authenticated;
grant select on public.signal_score to authenticated;
insert into public._anon_lock_list values ('signal_score','r') on conflict (relname) do nothing;

create or replace function public.refresh_signal_score() returns integer
language plpgsql security definer set search_path = public, pg_temp as $$
declare li int; ld date; cnt int;
begin
  drop table if exists _sd, _px, _sg, _tr;
  create temp table _sd as select d, row_number() over (order by d)::int i from (select trade_date d from daily_price
    where close > 0 and not coalesce(is_partial,false) and extract(isodow from trade_date) < 6 group by 1 having count(*) >= 200) t;
  select max(i), max(d) into li, ld from _sd;
  -- 종목×날짜 판: 다음 날 시가, 20거래일 뒤(또는 최근) 종가, 그 사이 가격 단절 여부
  create temp table _px as
  with b as (
    select p.code, x.i, p.trade_date d, p.open::float8 o, p.close::float8 c, p.market_cap::float8 cap, p.weight_per_share::float8 w, p.volume v,
           lag(p.close) over q::float8 pc,
           s.name, (s.first_seen is null or s.first_seen <= p.trade_date) reg
      from daily_price p join _sd x on x.d = p.trade_date join stocks s on s.code = p.code
     where s.security_type = 'STOCK' and p.close > 0
    window q as (partition by p.code order by p.trade_date)),
  j as (select *, sum(case when abs(c / pc - 1) > .31 then 1 else 0 end) over (partition by code order by i) brk, count(*) over (partition by code order by i) hist from b)
  select * from j;
  create unique index on _px (code, i);
  analyze _px;

  create temp table _sg (key text, code text, i int);
  -- 매집 종목
  insert into _sg
  with sn as (select snap_date from kiwoom_accounts group by 1 having count(*) >= 400),
  g as (select a.code, x.i, row_number() over (partition by a.snap_date order by a.accounts::float8 / b.accounts, a.code) rn
          from sn join kiwoom_accounts a using (snap_date)
          join lateral (select max(d) d from _sd where d <= a.snap_date) t on true join _sd x on x.d = t.d
          join lateral (select max(snap_date) d from sn s2 where extract(month from s2.snap_date) = 8 and s2.snap_date < date_trunc('month', a.snap_date) and s2.snap_date > a.snap_date - 366) m on m.d < a.snap_date
          join kiwoom_accounts b on b.code = a.code and b.snap_date = m.d and b.accounts > 0
          join _px p on p.code = a.code and p.i = x.i and p.reg and p.cap >= 1e11
         where a.accounts > 0)
  select 'acc', code, i from g where rn <= 20;
  -- 사모 추종
  insert into _sg
  with f as (select f.code, x.i, sum(f.pe_net) over (partition by f.code order by x.i range between 119 preceding and current row)::float8 s
               from daily_flow f join _sd x on x.d = f.trade_date),
  g as (select f.code, f.i, row_number() over (partition by f.i order by f.s / p.cap desc, f.code) rn
          from f join _px p using (code, i)
         where f.i % 5 = 0 and f.i >= 120 and f.s > 0 and p.reg and p.cap >= 1e11 and p.name !~ '(우[A-C]?|우\(전환\))$|리츠|스팩|기업인수목적')
  select 'pe', code, i from g where rn <= 20;
  -- 정배열 전체
  insert into _sg
  select 'maup', m.code, p.i from daily_metrics m join _sd x on x.d = m.trade_date join _px p on p.code = m.code and p.i = x.i
   where x.i % 5 = 0 and p.reg and p.cap >= 1e11 and p.c > m.ma5 and m.ma5 > m.ma20 and m.ma20 > m.ma60 and m.ma60 > m.ma120;
  -- 주식무게수 그날까지 역대 1·2위
  insert into _sg
  select 'wt', a.code, a.i from _px a
   where a.w > 0 and a.hist > 60 and a.reg and a.cap >= 1e11
     and (select count(*) from (select 1 from _px z where z.code = a.code and z.i < a.i and z.w > a.w limit 2) t) < 2;
  -- 시가갭 5% 이상
  insert into _sg
  select 'gap', a.code, a.i from _px a where a.reg and a.cap >= 1e11 and a.v > 0 and a.o >= a.pc * 1.05 and a.o <= a.pc * 1.3;

  -- 모든 대상 종목의 수익(비교용 평균 포함): 산 날 = i+1 시가, 판 날 = min(i+20, 최근) 종가
  create temp table _tr as
  select a.code, a.i, (z.c / n.o - 1) * 100 r, a.i + 20 <= li done
    from _px a join _px n on n.code = a.code and n.i = a.i + 1 and n.o > 0 and n.v > 0
    join _px z on z.code = a.code and z.i = least(a.i + 20, li)
   where a.reg and a.cap >= 1e11 and z.brk = a.brk and a.i in (select i from _sg);
  create unique index on _tr (code, i);

  delete from signal_score;
  insert into signal_score (key, per, n, days, d_from, d_to, ret, ex, ex_med, win, win_all, as_of)
  with m as (select i, m, avg((r > m)::int) * 100 w from (select i, r, avg(r) over (partition by i) m from _tr) z group by 1, 2),
  t as (select s.key, case when not r.done then 'o' when s.i > li - 80 then 'r' else 'p' end per, s.i, r.r, r.r - m.m ex, m.w
          from _sg s join _tr r using (code, i) join m using (i))
  select key, per, count(*), count(distinct t.i), min(x.d), max(x.d), round(avg(r)::numeric, 2), round(avg(ex)::numeric, 2),
         round((percentile_cont(.5) within group (order by ex))::numeric, 2), round((avg((ex > 0)::int) * 100)::numeric, 1), round(avg(w)::numeric, 1), ld
    from t join _sd x on x.i = t.i group by 1, 2;
  get diagnostics cnt = row_count;
  drop table _sd, _px, _sg, _tr;
  return cnt;
end $$;
revoke all on function public.refresh_signal_score() from public, anon, authenticated;
