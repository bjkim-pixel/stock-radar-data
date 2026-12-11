# -*- coding: utf-8 -*-
"""노필터 종목 일별 스냅샷 테이블 생성(읽기는 주인만, 쓰기는 relay service_role). 결과: snap349.md"""
import os, psycopg2
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit = True; cur = con.cursor()
cur.execute("""
create table if not exists public.live_all_snap(
  trade_date date not null, sort text not null, rank int not null, code text not null,
  name text, kind text, sec text, price numeric, change_pct numeric, vol numeric, amt numeric, cap numeric,
  created_at timestamptz default now(), primary key(trade_date, sort, code));
alter table public.live_all_snap enable row level security;
revoke all on public.live_all_snap from anon;
grant select on public.live_all_snap to authenticated;
drop policy if exists "read_owner" on public.live_all_snap;
create policy "read_owner" on public.live_all_snap for select to authenticated using ((select public.is_owner()));
drop policy if exists "owner_only" on public.live_all_snap;
create policy "owner_only" on public.live_all_snap as restrictive for select to authenticated using ((select public.is_owner()));
""")
cur.execute("select count(*) from public.live_all_snap")
open("snap349.md", "w", encoding="utf-8").write(f"# live_all_snap 생성 완료\n행 수: {cur.fetchone()[0]}\n")
