# -*- coding: utf-8 -*-
"""시장 개요 일별 합산 캐시(2026-12-04) — v_market_overview 가 화면을 열 때마다 daily_price·daily_flow 15만 행을 다시 합산해
statement timeout(57014)으로 자주 죽는 문제의 근본 해결.

  · 처음 실행: 지금의 v_market_overview 를 v_market_overview_live 로 이름만 바꿔 두고, 계산 결과를 담는 표 market_overview_daily 를 만든 뒤
              v_market_overview 를 '그 표를 읽는 가벼운 뷰'로 다시 만듭니다(화면 코드는 그대로).
  · 이후 실행(매일 후처리): live 뷰로 다시 계산해 표를 통째로 교체합니다(한 트랜잭션 — 읽는 쪽은 끊김 없음).
  주의: 19_web_views.sql / 31 / 74 를 다시 적용하면 v_market_overview 가 예전(느린) 정의로 되돌아갑니다 → 그 뒤엔 이 스크립트를 다시 실행하세요.
사용: SUPABASE_DB_URL=... python 328_market_overview_cache.py [--report r.md]
"""
import os, sys, time, psycopg2
ARGS = sys.argv[1:]
REPORT = ARGS[ARGS.index("--report") + 1] if "--report" in ARGS else "mo_cache_report.md"
lines = []
def log(m): print(m, flush=True); lines.append(str(m))

def main():
    con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor()
    cur.execute("set statement_timeout='120s'")
    cur.execute("select to_regclass('public.market_overview_daily') is not null, to_regclass('public.v_market_overview_live') is not null")
    has_tbl, has_live = cur.fetchone()
    if has_tbl and has_live:
        log("- 구조 이미 있음 — 표만 새로 계산")
    elif has_tbl != has_live:
        raise SystemExit(f"중간 상태(표 {has_tbl}, live 뷰 {has_live}) — 수동 확인 필요")
    else:
        cur.execute("""select distinct c.relname from pg_depend d join pg_rewrite r on r.oid=d.objid join pg_class c on c.oid=r.ev_class
                       where d.refobjid='public.v_market_overview'::regclass and c.oid <> 'public.v_market_overview'::regclass""")
        dep = [x[0] for x in cur.fetchall()]
        if dep: raise SystemExit(f"v_market_overview 에 의존하는 뷰가 있어 중단: {dep}")
        t0 = time.time()
        cur.execute("create table market_overview_daily as select * from v_market_overview")
        cur.execute("alter table market_overview_daily add primary key (trade_date)")
        cur.execute("alter view v_market_overview rename to v_market_overview_live")
        cur.execute("create view v_market_overview with (security_invoker = true) as select * from market_overview_daily")
        cur.execute("""do $$ begin
            alter table public.market_overview_daily enable row level security;
            drop policy if exists "public read" on public.market_overview_daily;
            create policy "public read" on public.market_overview_daily for select using (true);
            begin
              revoke insert, update, delete, truncate on public.market_overview_daily from anon, authenticated;
              grant select on public.market_overview_daily to anon, authenticated;
              grant select on public.v_market_overview to anon, authenticated;
            exception when undefined_object then null; end;
          end $$;""")
        # 화면이 쓰는 로그인 역할(authenticated)로 읽혀야 함 — 안 되면 전체 롤백
        cur.execute("select exists(select 1 from pg_roles where rolname='authenticated')")
        if cur.fetchone()[0]:
            cur.execute("set local role authenticated"); cur.execute("select count(*) from v_market_overview"); n = cur.fetchone()[0]; cur.execute("reset role")
            log(f"- authenticated 로 읽기 확인 {n}행")
        log(f"- 구조 생성 {time.time()-t0:.1f}s")
    t0 = time.time()
    cur.execute("delete from market_overview_daily")
    cur.execute("insert into market_overview_daily select * from v_market_overview_live")
    cur.execute("select count(*), min(trade_date), max(trade_date) from market_overview_daily"); r = cur.fetchone()
    cur.execute("select count(*), max(trade_date) from v_market_overview_live"); l = cur.fetchone()
    if (r[0], r[2]) != (l[0], l[1]): raise SystemExit(f"표와 live 뷰가 다름: {r} vs {l}")
    con.commit()
    log(f"- market_overview_daily {r[0]}행 {r[1]}~{r[2]} 갱신 {time.time()-t0:.1f}s")
    cur.execute("set statement_timeout='60s'")
    t0 = time.time(); cur.execute("select * from v_market_overview order by trade_date asc"); cur.fetchall()
    log(f"- v_market_overview 조회 {time.time()-t0:.3f}s")

if __name__ == "__main__":
    try: main()
    finally: open(REPORT, "w", encoding="utf-8").write("\n".join(lines))
