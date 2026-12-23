-- 종목 목록의 "주도" 줄(2026-12-23 bj: 1개월·1주일로): 기간 순매수 합계가 가장 큰 주체 — 종목상세 '주도세력'(web detLead)과 같은 계산
--  · 1개월 = 최근 21거래일(시세 기준), 1주일 = 수급이 있는 최근 5거래일. 장중에 오늘 주체별 수급이 아직 전부 0이면 전날까지를 기준으로 삼음
--  · m1_r5·m1_r20 = 1개월 1위 주체의 최근 5·20거래일 순매수(억원, 추세 이름은 화면에서 붙임), w1_days = 1주일 1위가 순매수한 날 수, m1_sum·w1_sum = 외국인+기관 합계(억원)
create or replace view public.v_lead_now with (security_invoker = on) as
with px as (
  select p.code, p.trade_date, row_number() over (partition by p.code order by p.trade_date desc) rn
  from public.daily_price p
  where p.close > 0 and p.trade_date > (select max(trade_date) from public.daily_price where code = '005930') - 50
), j as materialized (
  select px.code, px.rn, coalesce(f.foreign_net,0) fo, coalesce(f.inst_net,0) ins, coalesce(f.individual_net,0) ind,
         coalesce(f.fin_inv_net,0) fi, coalesce(f.inv_trust_net,0) it, coalesce(f.pension_net,0) pn, coalesce(f.pe_net,0) pe
  from px left join public.daily_flow f on f.code = px.code and f.trade_date = px.trade_date
  where px.rn <= 26
), l as (select code, case when fo = 0 and ins = 0 and ind = 0 then 2 else 1 end k from j where rn = 1
), s as (
  select j.code, u.o, u.nm,
         sum(u.v) filter (where j.rn between l.k and 21)::numeric / 1e8 m1,
         sum(u.v) filter (where j.rn between l.k and l.k + 4)::numeric / 1e8 w1,
         sum(u.v) filter (where j.rn between l.k and l.k + 19)::numeric / 1e8 d20,
         count(*) filter (where j.rn between l.k and l.k + 4 and u.v > 0) days
  from j join l using (code)
  cross join lateral (values (1,'외국인',j.fo),(2,'금융투자',j.fi),(3,'투신',j.it),(4,'연기금',j.pn),(5,'사모',j.pe),
                             (6,'기타기관',j.ins - j.fi - j.it - j.pn - j.pe)) u(o,nm,v)
  group by 1,2,3
), m as (select distinct on (code) * from s where m1 >= 0.5 order by code, m1 desc, o
), w as (select distinct on (code) * from s where w1 >= 0.5 order by code, w1 desc, o
), t as (select code, sum(m1) m1, sum(w1) w1 from s group by 1)
select l.code, m.nm m1_nm, round(m.m1,1) m1_eok, round(m.w1,1) m1_r5, round(m.d20,1) m1_r20,
       w.nm w1_nm, round(w.w1,1) w1_eok, w.days::int w1_days, round(t.m1,1) m1_sum, round(t.w1,1) w1_sum
from l left join m using (code) left join w using (code) left join t using (code);
revoke all on public.v_lead_now from anon;
grant select on public.v_lead_now to authenticated;
insert into public._anon_lock_list values ('v_lead_now','v') on conflict (relname) do nothing;
notify pgrst, 'reload schema';
