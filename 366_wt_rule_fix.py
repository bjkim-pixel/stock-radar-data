# -*- coding: utf-8 -*-
"""주식무게수 1·2위 규칙을 종목상세(전체 기간 크기순)와 통일: v_wt_record 뷰 교체, refresh_record_days 에서 record_wt 도 같은 규칙으로. 결과: fix366.md"""
import os, psycopg2
conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = False; c = conn.cursor()
c.execute("set statement_timeout='10min'")
c.execute("""create or replace view public.v_wt_record as
select code, rk::int as rk, trade_date, w, close, change_pct, trade_amount, volume from (
  select code, row_number() over (partition by code order by weight_per_share desc, trade_date) as rk, trade_date, weight_per_share as w, close, change_pct, trade_amount, volume
  from daily_price where weight_per_share > 0) x where rk <= 2""")
c.execute("""create or replace function public.refresh_record_days() returns void language plpgsql as $f$
begin
  delete from record_wt_top;
  insert into record_wt_top select code, rk, trade_date, w, close, change_pct, trade_amount, volume from (
    select code, (row_number() over (partition by code order by weight_per_share desc, trade_date))::smallint as rk, trade_date, weight_per_share as w, close, change_pct, trade_amount, volume
    from daily_price where weight_per_share > 0) x where rk <= 3;
  delete from record_wt;   insert into record_wt select code, rk::smallint, trade_date, w, close, change_pct, trade_amount, volume from record_wt_top where rk <= 2;
  delete from record_flow; insert into record_flow select subj, code, rk, trade_date, net from v_flow_record;
end $f$""")
c.execute("select refresh_record_days()")
conn.commit()
c.execute("select rk,trade_date,w from record_wt where code='263860' order by rk"); o = ["지니언스 record_wt: %s" % c.fetchall()]
c.execute("select count(*), count(distinct code) from record_wt"); o.append("record_wt rows/codes: %s" % (c.fetchone(),))
c.execute("select count(*) from record_wt a join record_wt b on a.code=b.code and a.rk=1 and b.rk=2 and b.trade_date<a.trade_date"); o.append("2위가 1위보다 앞선 종목(이제 정상): %s" % c.fetchone()[0])
c.execute("notify pgrst, 'reload schema'"); conn.commit()
open("fix366.md", "w", encoding="utf-8").write("\n".join(o)); print("\n".join(o))
