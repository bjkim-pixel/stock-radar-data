import os, psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("select id,name,kind,enabled,archived,version,params from auto_strategies order by created_at")
O=["| id | 이름 | 종류 | 켜짐 | 선정방식 | 시총 | 거래대금 관련 |","|---|---|---|---|---|---|---|"]
for i,n,k,e,a,v,p in c.fetchall():
    amt={x:p[x] for x in sorted(p) if ('amt' in x.lower() or 'Amt' in x or 'turnover' in x.lower()) }
    O.append(f"| {i} | {n} | {k} | {'ON' if e else 'off'}{' 보관' if a else ''} v{v} | {p.get('selector')} | {p.get('capMinEok')}~{p.get('capMaxEok')} | {amt} |")
open("amt_list.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
