# -*- coding: utf-8 -*-
"""종가베팅 종목 페이지용 뷰 v_gap_open: 전 거래일 종가 대비 당일 시가 갭(%) · 시가→종가(%). 결과: gap353.md"""
import os, psycopg2
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit = True; cur = con.cursor()
cur.execute("""
create or replace view public.v_gap_open with (security_invoker=true) as
select code, trade_date, prev_close, open, high, close, trade_amount, change_pct,
       round(((open::numeric/prev_close-1)*100), 2) as gap_pct,
       round(((close::numeric/open-1)*100), 2) as oc_pct
from (select code, trade_date, open, high, close, trade_amount, change_pct,
             lag(close) over (partition by code order by trade_date) as prev_close
      from public.daily_price) t
where prev_close > 0 and open > 0 and close > 0;
revoke all on public.v_gap_open from anon; grant select on public.v_gap_open to authenticated;
""")
L = ["# v_gap_open 생성"]
cur.execute("select count(*), min(trade_date)::text, max(trade_date)::text from public.v_gap_open")
L.append(f"전체 행/기간: {cur.fetchone()}")
for thr in (3, 5, 7):
    cur.execute("select count(*), count(distinct code) from public.v_gap_open where gap_pct>=%s and gap_pct<=30 and trade_date>=current_date-183", (thr,))
    L.append(f"갭 {thr}%↑(≤30%) 최근 6개월: 행/종목 {cur.fetchone()}")
cur.execute("select count(*) from public.v_gap_open where gap_pct>30")
L.append(f"갭 30% 초과(제외 대상): {cur.fetchone()[0]}")
cur.execute("select code, trade_date::text, prev_close, open, gap_pct, oc_pct from public.v_gap_open where gap_pct>=5 and gap_pct<=30 order by gap_pct desc limit 5")
for r in cur.fetchall(): L.append(f"  {r}")
open("gap353.md", "w", encoding="utf-8").write("\n".join(L))
