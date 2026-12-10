import os,sys,requests,psycopg2,statistics as st
KEY=os.environ.get("KRX_API_KEY","").strip();UA={"User-Agent":"Mozilla/5.0 Chrome/124"}
APPLY=os.environ.get("APPLY")=="1"
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=[]
def get(path,bd):
    r=requests.get(f"https://data-dbg.krx.co.kr/svc/apis/{path}",params={"basDd":bd},headers={**UA,"AUTH_KEY":KEY},timeout=60)
    if r.status_code!=200: o.append(f"{path} {bd} HTTP {r.status_code} {r.text[:100]}"); return {}
    return {x["ISU_CD"]:x for x in r.json().get("OutBlock_1",[]) if x.get("ISU_CD")}
def krx(bd):
    m={}
    for p in ("sto/stk_bydd_trd","sto/ksq_bydd_trd"): m.update(get(p,bd))
    return m
def cmp(d):
    bd=d.replace("-","");m=krx(bd);o.append(f"{d}: KRX {len(m)}종목")
    cur.execute("select code,trade_amount,close from public.daily_price where trade_date=%s",(d,));rows=cur.fetchall()
    rat=[];cl=0;n=0
    for code,ta,cp in rows:
        x=m.get(code)
        if not x: continue
        n+=1
        try: v=float(x["ACC_TRDVAL"]);k=float(x["TDD_CLSPRC"])
        except: continue
        if cp and abs(k-float(cp))<1: cl+=1
        if ta and float(ta)>0 and v>0: rat.append(float(ta)/v)
    o.append(f"  매칭 {n}/{len(rows)} 종가일치 {cl} 거래대금비 표본 {len(rat)}"+(f" 중앙값 {st.median(rat):.4f} 최소 {min(rat):.3f} 최대 {max(rat):.3f}" if rat else ""))
    return m,rows
cmp("2026-12-08")
for d in ("2026-12-07","2026-12-09"):
    m,rows=cmp(d)
    if APPLY:
        up=0
        for code,ta,cp in rows:
            x=m.get(code)
            if x and (not ta or float(ta)<=0):
                v=float(x["ACC_TRDVAL"])
                if v>0: cur.execute("update public.daily_price set trade_amount=%s where trade_date=%s and code=%s and (trade_amount is null or trade_amount<=0)",(v,d,code));up+=cur.rowcount
        o.append(f"  갱신 {up}행")
open("392_krx_amt.md","w").write("\n".join(o))
