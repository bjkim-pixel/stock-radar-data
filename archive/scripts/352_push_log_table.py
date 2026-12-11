# -*- coding: utf-8 -*-
"""팝업(웹푸시) 알림 기록 테이블 push_log 생성(읽기 = 주인만, 쓰기 = relay service_role). 결과: pushlog352.md"""
import os, psycopg2
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit = True; cur = con.cursor()
cur.execute("""
create table if not exists public.push_log(id bigserial primary key, ts timestamptz not null default now(), title text, body text, tag text);
create index if not exists push_log_ts_idx on public.push_log(ts desc);
alter table public.push_log enable row level security;
revoke all on public.push_log from anon; grant select on public.push_log to authenticated;
drop policy if exists "read_owner" on public.push_log; create policy "read_owner" on public.push_log for select to authenticated using ((select public.is_owner()));
drop policy if exists "owner_only" on public.push_log; create policy "owner_only" on public.push_log as restrictive for select to authenticated using ((select public.is_owner()));
""")
cur.execute("select count(*) from public.push_log")
open("pushlog352.md", "w", encoding="utf-8").write(f"# push_log 생성 완료\n행 수: {cur.fetchone()[0]}\n")
