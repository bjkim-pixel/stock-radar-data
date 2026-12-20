# -*- coding: utf-8 -*-
"""시장 시가총액(코스피·코스닥 일별) + 한국 분기 명목 GDP(OECD) 수집.
사용: python 382_mcap_gdp.py setup | mcap FROM TO(YYYYMMDD) | daily N(일) | gdp
KRX 인증키는 환경변수 KRX_API_KEY 로만 읽고 출력하지 않는다."""
import os,sys,csv,io,time,datetime as dt,requests,psycopg2
from concurrent.futures import ThreadPoolExecutor
L=[]
def log(m=""): print(m,flush=True); L.append(str(m))
KEY=os.environ.get("KRX_API_KEY","").strip()
UA={"User-Agent":"Mozilla/5.0 Chrome/124"}
MK={"KOSPI":("idx/kospi_dd_trd","코스피"),"KOSDAQ":("idx/kosdaq_dd_trd","코스닥")}
def conn():
    c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.autocommit=True; return c
def one(args):
    """KRX 하루치. 거래소가 잠깐 느려도 버티게 3번까지(사이 10초·30초 대기). 실패 이유를 남긴다."""
    mk,bd=args; path,nm=MK[mk]; why="?"
    for t in range(3):
        if t: time.sleep((10,30)[t-1])
        try:
            r=requests.get(f"https://data-dbg.krx.co.kr/svc/apis/{path}",params={"basDd":bd},headers={**UA,"AUTH_KEY":KEY},timeout=40)
            if r.status_code==200:
                for x in r.json().get("OutBlock_1",[]):
                    if x.get("IDX_NM")==nm and x.get("MKTCAP"): return (bd,mk,float(x["MKTCAP"]),float(x.get("CLSPRC_IDX") or 0) or None)
                return None
            why=f"HTTP {r.status_code}"
            if r.status_code not in (429,500,502,503,504): return ("ERR",why)
        except Exception as e: why=type(e).__name__
    return ("ERR",why)
def mcap(f,t):
    """반환: (저장 행 수, 오류 수)"""
    d0=dt.datetime.strptime(f,"%Y%m%d").date(); d1=dt.datetime.strptime(t,"%Y%m%d").date()
    jobs=[(mk,(d0+dt.timedelta(n)).strftime("%Y%m%d")) for n in range((d1-d0).days+1) if (d0+dt.timedelta(n)).weekday()<5 for mk in MK]
    log(f"- 요청 {len(jobs)}건 ({f}~{t})")
    c=conn();cur=c.cursor();ok=0;err=0;buf=[];whys={}
    with ThreadPoolExecutor(6) as ex:
        for r in ex.map(one,jobs):
            if r is None: continue
            if r[0]=="ERR": err+=1; whys[r[1]]=whys.get(r[1],0)+1; continue
            buf.append(r)
            if len(buf)>=500: save(cur,buf); ok+=len(buf); buf=[]
    if buf: save(cur,buf); ok+=len(buf)
    log(f"- 저장 {ok}행 · 오류 {err}건"+(f" (이유: {', '.join(f'{k} {v}건' for k,v in whys.items())})" if whys else ""))
    return ok,err
def save(cur,buf):
    cur.executemany("insert into market_cap_daily(trade_date,market,mktcap,idx_close) values(to_date(%s,'YYYYMMDD'),%s,%s,%s) on conflict (trade_date,market) do update set mktcap=excluded.mktcap,idx_close=excluded.idx_close,updated_at=now()",buf)
def gdp():
    u="https://sdmx.oecd.org/public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_NATIO_CURR,1.1/Q.Y.KOR.S1.S1.B1GQ._Z._Z._Z.XDC.V.N.T0102?startPeriod=2005-Q1&format=csvfilewithlabels"
    r=requests.get(u,headers={**UA,"Accept":"text/csv"},timeout=90); r.raise_for_status()
    rows=list(csv.DictReader(io.StringIO(r.text)))
    log(f"- OECD 응답 {len(rows)}행")
    out=[]
    for x in rows:
        try: out.append((x["TIME_PERIOD"],float(x["OBS_VALUE"])*10**int(x.get("UNIT_MULT") or 0)))
        except Exception: pass
    c=conn();cur=c.cursor()
    cur.executemany("insert into gdp_quarterly(period,gdp_krw) values(%s,%s) on conflict (period) do update set gdp_krw=excluded.gdp_krw,updated_at=now()",out)
    out.sort(); log(f"- 저장 {len(out)}분기 · 처음 {out[0] if out else None} · 마지막 {out[-3:]}")
    if rows: log(f"- 항목 확인: {rows[-1].get('Transaction')} / {rows[-1].get('Adjustment')} / {rows[-1].get('Unit multiplier')}")
def wb_get(cc):
    """World Bank 한 나라. 30초×3회 재시도, 끝내 실패하면 None (기존 DB 값 유지)."""
    for t in range(3):
        try:
            r=requests.get(f"https://api.worldbank.org/v2/country/{cc}/indicator/CM.MKT.LCAP.GD.ZS?format=json&per_page=100&date=1990:2030",headers=UA,timeout=30); r.raise_for_status()
            j=r.json(); return [(cc,int(x["date"]),float(x["value"])) for x in ((j[1] if len(j)>1 else None) or []) if x.get("value") is not None]
        except Exception as e:
            log(f"- World Bank {cc} {t+1}번째 실패: {type(e).__name__}"); time.sleep(5*(t+1))
    return None
def wb():
    conn().cursor().execute(open("382_mcap_gdp.sql",encoding="utf-8").read())
    c=conn();cur=c.cursor();rows=[];miss=[]
    for cc in ("KOR","USA","JPN","CHN"):
        d=wb_get(cc)
        if d is None: miss.append(cc); continue
        rows+=d; log(f"- World Bank {cc}: {len(d)}개 연도 ({min(x[1] for x in d) if d else '-'}~{max(x[1] for x in d) if d else '-'})")
    if rows: cur.executemany("insert into wb_mcap_gdp(country,year,pct) values(%s,%s,%s) on conflict (country,year) do update set pct=excluded.pct,updated_at=now()",rows)
    if miss:
        log(f"- 경고: World Bank {','.join(miss)} 응답 없음 → 기존 값 유지")
        print(f"::warning::World Bank {','.join(miss)} 응답 없음, 기존 값 유지",flush=True)
    cur.execute("select country,year,round(pct,1) from wb_mcap_gdp where year>=2023 order by country,year"); log("- 최근: "+str(cur.fetchall()))
def report():
    c=conn();cur=c.cursor()
    cur.execute("select market,count(*),min(trade_date),max(trade_date) from market_cap_daily group by 1 order by 1"); log("\n## 시가총액 현황\n"+"\n".join("- "+str(r) for r in cur.fetchall()))
    cur.execute("select to_char(trade_date,'YYYY-MM-DD'),market,round(mktcap/1e12,1) from market_cap_daily where trade_date in (select max(trade_date) from market_cap_daily) or trade_date='2010-01-04' order by 1,2"); log("- 샘플(조원): "+str(cur.fetchall()))
    cur.execute("select count(*),min(period),max(period) from gdp_quarterly"); log("## GDP 현황\n- "+str(cur.fetchall()))
    cur.execute("select period,round(gdp_krw/1e12,1) from gdp_quarterly order by period desc limit 8"); log("- 최근(조원): "+str(cur.fetchall()))
if __name__=="__main__":
    m=sys.argv[1]; log(f"# 시가총액·GDP ({m})"); res=None
    if m=="setup":
        conn().cursor().execute(open("382_mcap_gdp.sql",encoding="utf-8").read()); log("- 테이블 준비")
    elif m=="mcap": res=mcap(sys.argv[2],sys.argv[3])
    elif m=="daily":
        n=int(sys.argv[2]); t=dt.date.today(); res=mcap((t-dt.timedelta(n)).strftime("%Y%m%d"),t.strftime("%Y%m%d")); gdp()
        # World Bank 비율은 1년에 한 번 바뀜 → 월요일(KST)만 호출. 수동은 mode=wb
        if (dt.datetime.utcnow()+dt.timedelta(hours=9)).weekday()==0: wb()
        else: log("- World Bank: 월요일만 갱신 (오늘 건너뜀)")
    elif m=="gdp": gdp()
    elif m=="wb": wb()
    report()
    # 시가총액을 하나도 못 받았는데 오류가 있으면 실패로 끝내 알림이 가게 한다 (GDP 등은 위에서 이미 저장)
    if res and res[0]==0 and res[1]>0:
        log(f"\n**실패: 시가총액 0행 저장 · 오류 {res[1]}건 — 거래소(KRX) 응답 확인 필요**")
    open("mcap_gdp_probe.md","w",encoding="utf-8").write("\n".join(L))
    if res and res[0]==0 and res[1]>0:
        print(f"::error::시가총액 0행 저장, 오류 {res[1]}건 (KRX 응답 없음)",flush=True); sys.exit(1)
    if res and res[1]>0: print(f"::warning::시가총액 오류 {res[1]}건 (저장 {res[0]}행)",flush=True)
