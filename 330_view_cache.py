# -*- coding: utf-8 -*-
"""무거운 뷰를 '미리 계산한 표'로 바꾸는 범용판(328 의 일반화) — 대상: v_stock_flow_periods(키 code), v_kospi_flow_daily(키 trade_date).
  · 처음: 원래 뷰를 <뷰>_live 로 이름만 바꿔 두고, 결과를 담는 표 cache_<뷰> 를 만든 뒤 <뷰> 를 '그 표를 읽는 뷰'로 다시 만든다(화면 코드 변경 없음).
          다른 뷰가 이 뷰에 의존하면 그 뷰는 건드리지 않고 건너뛴다. authenticated 로 읽기가 안 되면 그 뷰만 롤백.
  · 이후(후처리마다): <뷰>_live 로 다시 계산해 표를 통째로 교체(한 트랜잭션).
주의: 원래 뷰를 만드는 SQL 을 다시 적용하면 느린 정의로 되돌아가니 그 뒤엔 이 스크립트를 다시 실행.
사용: SUPABASE_DB_URL=... python 330_view_cache.py [--report r.md]"""
import os, sys, time, psycopg2
ARGS = sys.argv[1:]
REPORT = ARGS[ARGS.index("--report") + 1] if "--report" in ARGS else "view_cache_report.md"
TARGETS = [("v_stock_flow_periods", "code"), ("v_kospi_flow_daily", "trade_date")]
lines = []
def log(m): print(m, flush=True); lines.append(str(m))

def one(con, view, key):
    cur = con.cursor(); tbl = "cache_" + view[2:]; live = view + "_live"
    cur.execute("set statement_timeout='180s'")
    cur.execute("select to_regclass(%s) is not null, to_regclass(%s) is not null", (f"public.{tbl}", f"public.{live}"))
    has_t, has_l = cur.fetchone()
    if has_t != has_l: log(f"- {view}: 중간 상태(표 {has_t}, live {has_l}) — 건너뜀"); con.rollback(); return
    if not has_t:
        cur.execute("""select distinct c.relname from pg_depend d join pg_rewrite r on r.oid=d.objid join pg_class c on c.oid=r.ev_class
                       where d.refobjid=%s::regclass and c.oid <> %s::regclass""", (f"public.{view}", f"public.{view}"))
        dep = [x[0] for x in cur.fetchall()]
        if dep: log(f"- {view}: 의존 뷰 {dep} 가 있어 건너뜀"); con.rollback(); return
        t0 = time.time()
        cur.execute(f"create table {tbl} as select * from {view}")
        cur.execute(f"select count(*) = count(distinct {key}) from {tbl}")
        if cur.fetchone()[0]: cur.execute(f"alter table {tbl} add primary key ({key})")
        else: cur.execute(f"create index on {tbl} ({key})"); log(f"  · {key} 중복 있음 → 기본키 대신 인덱스")
        cur.execute(f"alter view {view} rename to {live}")
        cur.execute(f"create view {view} with (security_invoker = true) as select * from {tbl}")
        cur.execute(f"""do $$ begin
            alter table public.{tbl} enable row level security;
            drop policy if exists "public read" on public.{tbl};
            create policy "public read" on public.{tbl} for select using (true);
            revoke insert, update, delete, truncate on public.{tbl} from anon, authenticated;
            grant select on public.{tbl} to anon, authenticated;
            grant select on public.{view} to anon, authenticated;
          end $$;""")
        cur.execute("select exists(select 1 from pg_roles where rolname='authenticated')")
        if cur.fetchone()[0]:
            cur.execute("set local role authenticated"); cur.execute(f"select count(*) from {view}"); n = cur.fetchone()[0]; cur.execute("reset role")
            cur.execute(f"select count(*) from {tbl}"); m = cur.fetchone()[0]
            if n != m: con.rollback(); log(f"- {view}: authenticated 로 {n}행(표 {m}행) → 롤백"); return
            log(f"- {view}: authenticated 읽기 확인 {n}행")
        log(f"- {view}: 구조 생성 {time.time()-t0:.1f}s")
    t0 = time.time()
    cur.execute(f"delete from {tbl}"); cur.execute(f"insert into {tbl} select * from {live}")
    cur.execute(f"select count(*) from {tbl}"); a = cur.fetchone()[0]
    cur.execute(f"select count(*) from {live}"); b = cur.fetchone()[0]
    if a != b: con.rollback(); log(f"- {view}: 표 {a}행 ≠ live {b}행 → 롤백"); return
    con.commit(); log(f"- {view}: {a}행 갱신 {time.time()-t0:.1f}s")
    cur.execute("set statement_timeout='60s'"); t0 = time.time(); cur.execute(f"select * from {view}"); cur.fetchall()
    log(f"  · 뷰 조회 {time.time()-t0:.3f}s")

def main():
    con = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
    for v, k in TARGETS:
        try: one(con, v, k)
        except Exception as e:
            con.rollback(); log(f"- {v}: 오류 {str(e).strip().splitlines()[0][:120]}")
    if any("오류" in l or "롤백" in l for l in lines): raise SystemExit(1)

if __name__ == "__main__":
    try: main()
    finally: open(REPORT, "w", encoding="utf-8").write("\n".join(lines))
