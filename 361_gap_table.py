# -*- coding: utf-8 -*-
"""v_gap_open(창함수라 느림)을 테이블 gap_open 으로 물리화. 인자 없음=전체 생성, --recent=최근 10거래일만 갱신(매일 post_compute 에서). 결과: gap361.md"""
import os, sys, psycopg2
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit = True; cur = con.cursor()
cur.execute("set statement_timeout='10min'")
cur.execute("""
create table if not exists public.gap_open(
  code text not null, trade_date date not null, prev_close numeric, open numeric, close numeric,
  gap_pct numeric, oc_pct numeric, primary key(code, trade_date));
alter table public.gap_open add column if not exists trade_amount numeric;
create index if not exists gap_open_d_g on public.gap_open(trade_date, gap_pct);
alter table public.gap_open enable row level security;
revoke all on public.gap_open from anon; grant select on public.gap_open to authenticated;
drop policy if exists "read_owner" on public.gap_open; create policy "read_owner" on public.gap_open for select to authenticated using ((select public.is_owner()));
drop policy if exists "owner_only" on public.gap_open; create policy "owner_only" on public.gap_open as restrictive for select to authenticated using ((select public.is_owner()));
""")
recent = "--recent" in sys.argv
where = "and trade_date >= (select max(trade_date) from public.daily_price) - " + ("14" if recent else "92")   # 2026-12-09: Supabase 무료(500MB) 용량 때문에 최근 3개월만 보관
cur.execute(f"""
insert into public.gap_open(code,trade_date,prev_close,open,close,gap_pct,oc_pct,trade_amount)
select code,trade_date,prev_close,open,close,gap_pct,oc_pct,trade_amount from public.v_gap_open where true {where}
on conflict(code,trade_date) do update set prev_close=excluded.prev_close, open=excluded.open, close=excluded.close, gap_pct=excluded.gap_pct, oc_pct=excluded.oc_pct, trade_amount=excluded.trade_amount
""")
cur.execute("delete from public.gap_open where extract(dow from trade_date) in (0,6)")
cur.execute("delete from public.gap_open where trade_date < (select max(trade_date) from public.daily_price) - 92")  # 3개월보다 오래된 행 삭제  # 휴장·주말 행 제외
cur.execute("select count(*), min(trade_date)::text, max(trade_date)::text from public.gap_open")
open("gap361.md", "w", encoding="utf-8").write(f"# gap_open {'갱신' if recent else '생성'}\n{cur.fetchone()}\n")
