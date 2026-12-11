# -*- coding: utf-8 -*-
"""2026-12-10/11: v_market_flow_periods(시장 수급 기간 합계, 6초 걸리던 뷰) 미리 저장.
- 기존 뷰 → v_market_flow_periods_live (날짜 범위를 좁혀 차가운 조회도 빠르게)
- market_flow_periods_cache 테이블 + refresh_market_flow_periods() 함수
- v_market_flow_periods = 캐시가 최신(최신 수급일·최신 가격일·마지막 수집시각 일치)이면 캐시, 아니면 live 계산
  → 캐시 갱신을 놓쳐도 틀린 값은 나오지 않고 느려질 뿐.
한 트랜잭션, 결과가 원본과 다르면 되돌림. 여러 번 실행해도 안전. 결과: 402.md"""
import os,time,psycopg2
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=con.cursor()
L=[]
def q1(sql):cur.execute(sql);return cur.fetchone()
cur.execute("select to_regclass('v_market_flow_periods_live') is not null");already=cur.fetchone()[0]
src='v_market_flow_periods_live' if already else 'v_market_flow_periods'
vd=q1(f"select pg_get_viewdef('{src}'::regclass,true)")[0].rstrip().rstrip(";")
OLD_DATES="""( SELECT DISTINCT daily_price.trade_date
                   FROM daily_price) t"""
NEW_DATES="""( SELECT DISTINCT daily_price.trade_date
                   FROM daily_price
                  WHERE daily_price.trade_date >= (CURRENT_DATE - 400)) t"""
OLD_W="          WHERE d.ago < 125\n"
NEW_W="          WHERE d.ago < 125 AND fl.trade_date >= (CURRENT_DATE - 400)\n"
if vd.count(OLD_DATES)==1: vd=vd.replace(OLD_DATES,NEW_DATES)
if vd.count(OLD_W)==1: vd=vd.replace(OLD_W,NEW_W)
assert "CURRENT_DATE - 400" in vd
cur.execute("""select distinct dependent_view.relname from pg_depend
  join pg_rewrite on pg_depend.objid=pg_rewrite.oid join pg_class dependent_view on pg_rewrite.ev_class=dependent_view.oid
  join pg_class src on pg_depend.refobjid=src.oid where src.relname='v_market_flow_periods' and dependent_view.relname<>'v_market_flow_periods'""")
L.append(f"- 기존 뷰에 기대는 다른 뷰: {[r[0] for r in cur.fetchall()]}")
t=time.time();cur.execute("select * from v_market_flow_periods");before=cur.fetchall();L.append(f"- 변경 전 조회: {time.time()-t:.2f}s")
if not already:
    cur.execute("alter view v_market_flow_periods rename to v_market_flow_periods_live")
cur.execute("create or replace view v_market_flow_periods_live with (security_invoker = true) as "+vd)
cur.execute("select column_name from information_schema.columns where table_name='v_market_flow_periods_live' order by ordinal_position")
cols=[r[0] for r in cur.fetchall()];C=", ".join(cols)
cur.execute(f"""create table if not exists market_flow_periods_cache as
  select null::date as src_date, null::date as src_pdate, null::timestamptz as src_at, now() as refreshed_at, l.* from v_market_flow_periods_live l with no data""")
cur.execute("alter table market_flow_periods_cache enable row level security")
cur.execute("drop policy if exists mfpc_read on market_flow_periods_cache")
cur.execute("create policy mfpc_read on market_flow_periods_cache for select using (true)")
FRESH="""c.src_date=(select max(trade_date) from daily_flow)
   and c.src_pdate=(select max(trade_date) from daily_price)
   and c.src_at>=coalesce((select max(collected_at) from daily_flow where trade_date=(select max(trade_date) from daily_flow)),'epoch'::timestamptz)"""
cur.execute(f"""create or replace function refresh_market_flow_periods() returns void language sql as $$
  delete from market_flow_periods_cache;
  insert into market_flow_periods_cache
  select (select max(trade_date) from daily_flow),
         (select max(trade_date) from daily_price),
         coalesce((select max(collected_at) from daily_flow where trade_date=(select max(trade_date) from daily_flow)),'epoch'::timestamptz),
         now(), l.* from v_market_flow_periods_live l;
$$""")
cur.execute(f"""create or replace view v_market_flow_periods with (security_invoker = true) as
  select {C} from market_flow_periods_cache c where {FRESH}
  union all
  select {C} from v_market_flow_periods_live where not exists (select 1 from market_flow_periods_cache c where {FRESH})""")
cur.execute("grant select on market_flow_periods_cache, v_market_flow_periods, v_market_flow_periods_live to anon, authenticated")
t=time.time();cur.execute("select * from v_market_flow_periods");miss=cur.fetchall();L.append(f"- 캐시 비었을 때(live 계산): {time.time()-t:.2f}s")
t=time.time();cur.execute("select refresh_market_flow_periods()");L.append(f"- 캐시 갱신: {time.time()-t:.2f}s")
t=time.time();cur.execute("select * from v_market_flow_periods");hit=cur.fetchall();L.append(f"- 캐시 적중 조회: {time.time()-t:.2f}s")
ok=(before==miss==hit and len(hit)==1)
L.append(f"- 결과 동일(변경 전=live=캐시): {ok}")
if ok: con.commit();L.append("✅ 적용 완료")
else: con.rollback();L.append("❌ 결과가 달라 되돌림")
open("402.md","w",encoding="utf-8").write("\n".join(L))
