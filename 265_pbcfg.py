import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O=["# 눌림목 설정/기준봉 점검"]
c.execute("select column_name from information_schema.columns where table_name='auto_config'"); cols=[r[0] for r in c.fetchall()]; O.append(str(cols))
c.execute("select * from auto_config"); 
for r in c.fetchall():
    s=json.dumps(dict(zip(cols,r)),ensure_ascii=False,default=str)
    if 'pullback' in s or 'pb' in s.lower(): 
        import re
        O.append(s[:200]); O.append(str({k:v for k,v in re.findall(r'"(pb\w+)":\s*([^,}]+)',s)}))
# 기준봉 후보 분포 (최근 63거래일, 기본조건): 무게 하한별 종목수
for w in (0.1,0.3,0.5):
    c.execute("""select count(distinct code) from daily_price where trade_date>='2026-09-01' and weight_per_share>=%s and trade_amount>=5e10 and market_cap>=1e11 and close>open and (close-open)/open>=0.10""",(w,))
    O.append(f"무게>={w}: 종목 {c.fetchone()[0]}")
c.execute("""select p.trade_date,s.name,round(p.weight_per_share::numeric,3),round(((p.close-p.open)/p.open*100)::numeric,1),round((p.trade_amount/1e8)::numeric) from daily_price p join stocks s using(code) where p.trade_date>='2026-10-28' and p.trade_date<='2026-11-12' and p.name is null""") if False else None
c.execute("""select p.trade_date,s.name,round(p.weight_per_share::numeric,3),round(((p.close-p.open)/p.open*100)::numeric,1),round((p.trade_amount/1e8)::numeric) from daily_price p join stocks s on s.code=p.code where s.name in ('NHN','HD현대에너지솔루션','OCI홀딩스','한화솔루션') and p.trade_date in ('2026-11-04','2026-11-10')""")
for r in c.fetchall(): O.append(str(r))
open("pbcfg.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
