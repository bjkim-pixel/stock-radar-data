import os, psycopg2, psycopg2.extras
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
c.execute("select max(trade_date)::text d from daily_price"); D=c.fetchone()["d"]
names=['효성중공업','두산에너빌리티','두산','HD현대에너지솔루션','HD현대일렉트릭','현대로템','한전기술','엘리스','큐리언트','성광벤드','태광','LS ELECTRIC','대한전선','LG씨엔에스','현대건설','일진전기','LG이노텍','GS','산일전기','두산로보틱스','비나텍']
c.execute("select s.name,h.hour,h.amount::float a from intraday_hourly h join stocks s on s.code=h.code where h.trade_date=%s and s.name=any(%s) and h.hour<=11 order by s.name,h.hour",(D,names))
M={}
for r in c.fetchall(): M.setdefault(r["name"],{})[r["hour"]]=r["a"]
o=[]
for n,b in M.items():
    c9=b.get(9,0)/1e8; c10=(b.get(9,0)+b.get(10,0))/1e8
    o.append(f"{n} 10시까지 누적 {c9:.0f}억 · 11시까지 누적 {c10:.0f}억")
open("cum.md","w").write("\n".join(o))
