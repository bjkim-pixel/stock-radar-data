# -*- coding: utf-8 -*-
"""① 2026-11-22(일) 휴장일에 잘못 들어간 행 정리(256과 동일 방식)  ② record_wt_top(전체 기간 무게/주식수 1·2위) 신설 + refresh_record_days 에 포함  결과: fix365.md"""
import os, re, psycopg2
conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = False; c = conn.cursor()
c.execute("set statement_timeout='10min'")
D = "2026-11-22"; O = ["# 정리·신설 결과\n"]
src = open("256_holiday_cleanup.py", encoding="utf-8").read()
tabs = re.search(r'for t in (\[[^\]]*\]):', src).group(1)
tabs = eval(tabs)
tabs = sorted(set(tabs + ["gap_open"]))
for t in tabs:
    try:
        c.execute("savepoint s"); c.execute(f'delete from public."{t}" where trade_date=%s', (D,)); O.append(f"- {t}: {c.rowcount}행 삭제")
    except Exception as e:
        c.execute("rollback to savepoint s"); O.append(f"- {t}: 건너뜀 ({str(e)[:60]})")
c.execute("""create table if not exists public.record_wt_top(
  code text not null, rk smallint not null, trade_date date, w numeric, close bigint, change_pct numeric, trade_amount bigint, volume bigint, primary key(code, rk))""")
c.execute("create index if not exists idx_record_wt_top_d on public.record_wt_top(trade_date)")
c.execute("alter table public.record_wt_top enable row level security")
c.execute("""do $$ begin if not exists (select 1 from pg_policies where tablename='record_wt_top' and policyname='public read') then
  create policy "public read" on public.record_wt_top for select using (true); end if; end $$""")
c.execute("grant select on public.record_wt_top to anon, authenticated")
c.execute("""create or replace function public.refresh_record_days() returns void language plpgsql as $f$
begin
  delete from record_wt;   insert into record_wt select code, rk, trade_date, w, close, change_pct, trade_amount, volume from v_wt_record;
  delete from record_flow; insert into record_flow select subj, code, rk, trade_date, net from v_flow_record;
  delete from record_wt_top;
  insert into record_wt_top select code, rk, trade_date, w, close, change_pct, trade_amount, volume from (
    select code, row_number() over (partition by code order by weight_per_share desc, trade_date) as rk, trade_date, weight_per_share as w, close, change_pct, trade_amount, volume
    from daily_price where weight_per_share > 0) x where rk <= 3;
end $f$""")
c.execute("select refresh_record_days()")
conn.commit()
c.execute("select rk,trade_date,w from record_wt_top where code='263860' order by rk"); O.append("지니언스 record_wt_top: %s" % c.fetchall())
c.execute("select count(*) from record_wt_top"); O.append("record_wt_top rows: %s" % c.fetchone()[0])
c.execute("notify pgrst, 'reload schema'"); conn.commit()
open("fix365.md", "w", encoding="utf-8").write("\n".join(O)); print("\n".join(O))
