# -*- coding: utf-8 -*-
"""돈의 순환(금리·유동성) 카드 시험용: 원 발표 기관(연준·뉴욕 연은·시카고 연은·재무부)과 Yahoo 장기 자료를 한 파일로. DB 접속·저장 없음."""
import requests, io, csv, time, datetime, zipfile, re
import xml.etree.ElementTree as ET
H={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) Chrome/124"}
out=[]; log=[]
def add(n,rows):
    out.append("#"+n+"\n"+"\n".join(f"{a},{b}" for a,b in rows)); log.append(f"{n} {len(rows)} {rows[0][0]}~{rows[-1][0]} last {rows[-1][1]}" if rows else f"{n} 0")
def g(u,t=60,**k): return requests.get(u,headers=H,timeout=(10,t),**k)
def step(n,f):
    t=time.time()
    try: f()
    except Exception as e: log.append(f"{n} FAIL {type(e).__name__} {str(e)[:120]}")
    log.append(f"  [{n} {time.time()-t:.0f}s]")
def ddp(rel,pats):
    def f():
        r=g(f"https://www.federalreserve.gov/datadownload/Output.aspx?rel={rel}&filetype=zip",120); log.append(f"{rel} {r.status_code} {len(r.content)}")
        z=zipfile.ZipFile(io.BytesIO(r.content)); n=[x for x in z.namelist() if x.endswith("_data.xml")][0]; cnt=0
        for ev,e in ET.iterparse(z.open(n)):
            if e.tag.endswith("}Series"):
                a=e.attrib; nm=a.get("SERIES_NAME",""); d=" ".join((x.text or "") for x in e.iter() if x.tag.endswith("AnnotationText"))
                for key,p in pats.items():
                    if re.search(p,nm):
                        rows=[(o.get("TIME_PERIOD"),o.get("OBS_VALUE")) for o in e if o.tag.endswith("Obs") and o.get("OBS_STATUS")=="A"]
                        rows=[x for x in rows if x[0]>="1985"]; log.append(f"   {nm} | {d[:150]}")
                        if rows: add(key,rows)
                if rel=="H41" and cnt<400 and re.search(r"Total assets|General Account|Reserve balances with|Reverse repurchase agreements|Repurchase agreements",d) and "WW" in nm: cnt+=1; log.append(f"   ? {nm} | {d[:170]}")
                e.clear()
    return f
def fr():
    for k in "NFCI NFCICREDIT NFCIRISK NFCILEVERAGE BAA10Y BAMLH0A0HYM2 BAMLC0A0CM DRTSCILM DTWEXBGS DTWEXM DEXJPUS DEXKOUS CPIAUCSL CPILFESL UNRATE ICSA T10YIE IORB TOTLL IRLTLT01JPM156N SP500 NASDAQCOM VIXCLS NIKKEI225 DCOILWTICO PALLFNFINDEXM PCOPPUSDM BUSLOANS".split():
        try:
            r=requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv?id="+k,headers={"User-Agent":"curl/8.5.0","Accept":"*/*"},timeout=(8,25))
            add(k,[tuple(x[:2]) for x in list(csv.reader(io.StringIO(r.text)))[1:] if len(x)>1 and x[1] not in("",".") and x[0]>="1985"])
        except Exception as e: log.append(f"{k} FAIL {str(e)[:70]}")
step("FRED",fr)
YH={"User-Agent":"Mozilla/5.0"}
Y={"^GSPC":"SPX","^KS11":"KOSPI","GC=F":"GOLD","^MOVE":"MOVE","^VIX":"VIX","CL=F":"OIL","HG=F":"COPPER","^SPGSCI":"GSCI","DX-Y.NYB":"DXY","TLT":"TLT","IEF":"IEF","SHY":"SHY","HYG":"HYG","LQD":"LQD","DBC":"DBC","EEM":"EEM","XLP":"XLP","XLV":"XLV","XLU":"XLU","XLE":"XLE","XLK":"XLK","XLF":"XLF","KRW=X":"KRW","JPY=X":"JPY","VWEHX":"VWEHX","VFITX":"VFITX","VUSTX":"VUSTX","^NDX":"NDX"}
def yh():
    for s,n in Y.items():
        try:
            r=requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}",headers=YH,timeout=30,params={"period1":473385600,"period2":int(time.time()),"interval":"1wk","events":"div"})
            if r.status_code!=200: log.append(f"Y_{n} {r.status_code}"); continue
            j=r.json()["chart"]["result"][0]; q=j["indicators"]["quote"][0]["close"]; a=(j["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q
            add("Y_"+n,[(datetime.datetime.utcfromtimestamp(t+43200).date().isoformat(),f"{v:.4f}") for t,v in zip(j["timestamp"],a) if v])
        except Exception as e: log.append(f"Y_{n} FAIL {str(e)[:60]}")
        time.sleep(.4)
step("YAHOO",yh)
open("liq_probe.md","w").write("\n".join(log)+"\n===DATA===\n"+"\n".join(out)+"\n")
print("\n".join(log))
