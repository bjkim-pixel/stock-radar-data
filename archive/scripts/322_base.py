import os, psycopg2, psycopg2.extras, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
o=[]
c.execute("select max(trade_date)::text d from daily_price"); D=c.fetchone()["d"]
c.execute("""select p.code,s.name,p.open::float o,p.close::float c,p.change_pct::float chg,p.trade_amount::float a from daily_price p join stocks s on s.code=p.code
 where p.trade_date=%s and s.security_type='STOCK' and p.close>0""",(D,))
P={r["code"]:r for r in c.fetchall()}
c.execute("select code,hour,open::float o,close::float c from intraday_hourly where trade_date=%s and hour<=15 order by code,hour",(D,))
H={}
for r in c.fetchall(): H.setdefault(r["code"],{})[r["hour"]]=r
rows=[]
for code,b in H.items():
    p=P.get(code)
    if not p or 9 not in b: continue
    prev=p["c"]/(1+p["chg"]/100); op=b[9]["o"]
    def pc(h): return (b[h]["c"]/prev-1)*100 if h in b else None
    rows.append(dict(code=code,name=p["name"],gap=(op/prev-1)*100,r9=(b[9]["c"]/op-1)*100,p10=pc(9),p11=pc(10),p12=pc(11),p13=pc(12),fin=p["chg"],amt=p["a"]/1e8))
o.append(f"종목수 {len(rows)}")
def stat(name,f,at):
    s=[r for r in rows if f(r)]
    if not s: o.append(f"{name}: 0"); return
    up10=[r for r in s if r["fin"]>=10]
    rem=[r["fin"]-r[at] for r in s if r[at] is not None]
    o.append(f"{name}: n={len(s)} 종가+10%↑={len(up10)}({len(up10)/len(s)*100:.0f}%) 평균 남은상승(종가-{at})={sum(rem)/len(rem):+.1f}%p 종가<전일={sum(1 for r in s if r['fin']<0)}")
base=lambda r: r["gap"]<=3 and r["r9"]<=5
for lo,hi in [(3,6),(5,8),(6,9),(8,12)]:
    stat(f"느린출발·11시봉말 전일대비 {lo}~{hi}%",lambda r,lo=lo,hi=hi: base(r) and r["p11"] is not None and lo<=r["p11"]<hi,"p11")
stat("느린출발·11시말 +5~9% & 거래대금300억↑",lambda r: base(r) and r["p11"] is not None and 5<=r["p11"]<9 and r["amt"]>=300,"p11")
stat("느린출발·10시말 +4~8%",lambda r: base(r) and r["p10"] is not None and 4<=r["p10"]<8,"p10")
stat("느린출발·10시말 +4~8% & 거래대금300억↑",lambda r: base(r) and r["p10"] is not None and 4<=r["p10"]<8 and r["amt"]>=300,"p10")
stat("전체 +10시말 +4~8%(출발 무관)",lambda r: r["p10"] is not None and 4<=r["p10"]<8,"p10")
for r in sorted([r for r in rows if base(r) and r["p10"] is not None and 4<=r["p10"]<8 and r["amt"]>=300],key=lambda r:-r["fin"])[:25]:
    o.append(f"  {r['name']} 10시말{r['p10']:+.1f} 종가{r['fin']:+.1f} 대금{r['amt']:.0f}억")
open("base.md","w").write("\n".join(o))
