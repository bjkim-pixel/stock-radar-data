-- 전 종목 정보의 3·6개월 주도 세력(2026-12-23): 종목상세 detLead 와 같은 계산(63·126거래일). 447_lead_now.sql 의 긴 기간판 — 전 종목 정보를 열 때만 조회
create or replace view public.v_lead_long with (security_invoker = on) as
with d0 as materialized (select max(trade_date) - 210 d from public.daily_price where code = '005930'
), px as materialized (
  select p.code, p.trade_date, row_number() over (partition by p.code order by p.trade_date desc) rn
  from public.daily_price p where p.close > 0 and p.trade_date > (select d from d0)
), fl as materialized (
  select code, trade_date, coalesce(foreign_net,0) fo, coalesce(inst_net,0) ins, coalesce(individual_net,0) ind,
         coalesce(fin_inv_net,0) fi, coalesce(inv_trust_net,0) it, coalesce(pension_net,0) pn, coalesce(pe_net,0) pe
  from public.daily_flow where trade_date > (select d from d0)
), l as (
  select px.code, case when coalesce(fl.fo,0) = 0 and coalesce(fl.ins,0) = 0 and coalesce(fl.ind,0) = 0 then 2 else 1 end k
  from px left join fl using (code, trade_date) where px.rn = 1
), g as (
  select px.code, case when px.rn < l.k then 0 when px.rn <= l.k + 4 then 1 when px.rn <= l.k + 19 then 2 when px.rn <= 63 then 3 else 4 end b,
         sum(fo) fo, sum(fi) fi, sum(it) it, sum(pn) pn, sum(pe) pe, sum(ins - fi - it - pn - pe) ot
  from px join l using (code) join fl using (code, trade_date) where px.rn <= 126 group by 1, 2
), s as (
  select g.code, u.o, u.nm, sum(u.v)::numeric / 1e8 v6, coalesce(sum(u.v) filter (where g.b <= 3), 0)::numeric / 1e8 v3,
         coalesce(sum(u.v) filter (where g.b = 1), 0)::numeric / 1e8 r5, coalesce(sum(u.v) filter (where g.b in (1,2)), 0)::numeric / 1e8 r20
  from g cross join lateral (values (1,'외국인',g.fo),(2,'금융투자',g.fi),(3,'투신',g.it),(4,'연기금',g.pn),(5,'사모',g.pe),(6,'기타기관',g.ot)) u(o,nm,v)
  where g.b > 0 group by 1, 2, 3
), a as (select distinct on (code) * from s where v3 >= 0.5 order by code, v3 desc, o
), b as (select distinct on (code) * from s where v6 >= 0.5 order by code, v6 desc, o)
select l.code, a.nm l3_nm, round(a.v3,1) l3_eok, round(a.r5,1) l3_r5, round(a.r20,1) l3_r20,
       b.nm l6_nm, round(b.v6,1) l6_eok, round(b.r5,1) l6_r5, round(b.r20,1) l6_r20
from l left join a using (code) left join b using (code);
revoke all on public.v_lead_long from anon;
grant select on public.v_lead_long to authenticated;
insert into public._anon_lock_list values ('v_lead_long','v') on conflict (relname) do nothing;
notify pgrst, 'reload schema';
