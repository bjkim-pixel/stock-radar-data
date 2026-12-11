# -*- coding: utf-8 -*-
"""v_market_flow_periods 속도 개선.
MODE=test(기본): 대안 쿼리 시간·결과 비교만(DB 변경 없음). MODE=apply: 결과가 같으면 뷰 교체.
결과: 401.md"""
import os,time,psycopg2
MODE=os.environ.get("MODE","test")
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=con.cursor()
L=[]
cur.execute("select pg_get_viewdef('v_market_flow_periods'::regclass,true)");vd=cur.fetchone()[0].rstrip().rstrip(";")
OLD_DATES="""( SELECT DISTINCT daily_price.trade_date
                   FROM daily_price) t"""
NEW_DATES="""( SELECT DISTINCT daily_price.trade_date
                   FROM daily_price
                  WHERE daily_price.trade_date >= (CURRENT_DATE - 400)) t"""
OLD_W="""          WHERE d.ago < 125"""
NEW_W="""          WHERE d.ago < 125 AND fl.trade_date >= (CURRENT_DATE - 400)"""
assert vd.count(OLD_DATES)==1 and vd.count(OLD_W)==1, "정의가 예상과 다름"
nd=vd.replace(OLD_DATES,NEW_DATES).replace(OLD_W,NEW_W)
def T(n,sql):
    t=time.time();cur.execute(sql);r=cur.fetchall();dt=time.time()-t;L.append(f"- {n}: {dt:.2f}s");return r
a1=T("원본 1",vd);b1=T("대안 1",nd);a2=T("원본 2",vd);b2=T("대안 2",nd)
same=a1==b1;L.append(f"- 결과 동일: {same}")
if MODE=="apply":
    if not same: L.append("결과가 달라 적용 중단")
    else:
        cur.execute("create or replace view v_market_flow_periods with (security_invoker = true) as "+nd)
        con.commit()
        t=time.time();cur.execute("select * from v_market_flow_periods");cur.fetchall();L.append(f"- 적용 후 뷰 조회: {time.time()-t:.2f}s")
        cur.execute("select grantee,privilege_type from information_schema.role_table_grants where table_name='v_market_flow_periods' and grantee in ('anon','authenticated')")
        L.append(f"- 권한: {cur.fetchall()}")
open("401.md","w",encoding="utf-8").write("\n".join(L))
