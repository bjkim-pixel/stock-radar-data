import os, psycopg2, psycopg2.extras
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
out=[]
def q(sql,a=()):
    c.execute(sql,a); return c.fetchall()
for code in ('356680','005930','067310'):
    r=q("select * from stocks where code=%s",(code,))
    out.append(f"## stocks {code}\n"+("\n".join(f"- {k}: {v}" for k,v in r[0].items()) if r else "없음"))
tabs=q("select table_name from information_schema.columns where table_schema='public' and column_name='code' and table_name not like 'v\\_%%' group by 1 order by 1")
out.append("## 테이블별 행 수 (356680 vs 067310(비교 종목, 코스닥 보안/소형))")
for t in tabs:
    n=t['table_name']
    try:
        a=q(f'select count(*) n from "{n}" where code=%s',('356680',))[0]['n']; b=q(f'select count(*) n from "{n}" where code=%s',('067310',))[0]['n']
        out.append(f"- {n}: {a} / {b}"+("  ← 누락 의심" if a==0 and b>0 else ""))
    except Exception as e:
        c.connection.rollback(); out.append(f"- {n}: err {str(e)[:60]}")
for v in ("v_stock_summary","v_stock_chart","v_screener"):
    try:
        r=q(f"select count(*) n from {v} where code=%s",("356680",))[0]["n"]; out.append(f"- 뷰 {v}: {r}행")
        r=q(f"select * from {v} where code=%s order by 1 desc limit 1",("356680",))
        if r and v=="v_stock_summary": out.append("  "+str({k:x for k,x in r[0].items()})[:1500])
    except Exception as e:
        c.connection.rollback(); out.append(f"- 뷰 {v}: err {str(e)[:80]}")
open("xgate.md","w").write("\n".join(out))
