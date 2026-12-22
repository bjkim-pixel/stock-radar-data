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
step("H15",ddp("H15",{"DFF":r"^RIFSPFF_N\.B$","DGS2":r"^RIFLGFCY02_N\.B$","DGS10":r"^RIFLGFCY10_N\.B$","DGS3MO":r"^RIFLGFCM03_N\.B$","DFII10":r"^RIFLGFCY10_XII_N\.B$","TARU":r"^RIFSPFF.*TARGET|DFEDTARU"}))
step("H41",ddp("H41",{"WALCL":r"^RESPPMA_N\.WW$","WTREGEN":r"^RESPPLLDT_N\.WW$","WRESBAL":r"^RESPPLLDD_N\.WW$","RRP":r"^RESPPLLR_N\.WW$"}))
def nfci():
    for u in ("https://www.chicagofed.org/-/media/publications/nfci/nfci-data-series-csv.csv","https://www.chicagofed.org/~/media/publications/nfci/nfci-data-series-csv.csv"):
        r=g(u); log.append(f"nfci {r.status_code} {len(r.content)} {r.text[:160]!r}")
        if r.status_code==200 and "," in r.text[:200]:
            R=list(csv.reader(io.StringIO(r.text))); hd=R[0]
            for i,h in enumerate(hd[1:],1): 
                if h.strip(): add("NFCI_"+h.strip().replace(" ","_"),[(x[0],x[i]) for x in R[1:] if len(x)>i and x[i]])
            return
step("NFCI",nfci)
def ny():
    for n,p in (("SOFR","secured/sofr"),("EFFR","unsecured/effr")):
        r=g(f"https://markets.newyorkfed.org/api/rates/{p}/search.json?startDate=2018-04-01&endDate={datetime.date.today()}"); j=r.json()["refRates"]
        add(n,sorted((x["effectiveDate"],x["percentRate"]) for x in j if x.get("percentRate") is not None))
        if n=="EFFR": add("TARU2",sorted((x["effectiveDate"],x["targetRateTo"]) for x in j if x.get("targetRateTo")))
    for n,t in (("REPO","repo"),("RRPO","reverserepo")):
        r=g(f"https://markets.newyorkfed.org/api/rp/{t}/propositions/search.json?startDate=2021-01-01") if t=="reverserepo" else g(f"https://markets.newyorkfed.org/api/rp/results/search.json?startDate=2025-01-01&operationTypes=Repo")
        j=r.json()["repo"]["operations"]; d={}
        for x in j: d[x["operationDate"]]=d.get(x["operationDate"],0)+float(x.get("totalAmtAccepted") or 0)/1e9
        add(n,sorted(d.items()))
step("NYFED",ny)
def dbn():
    r=g("https://api.db.nomics.world/v22/providers/FED"); log.append(f"dbnomics {r.status_code}")
step("DBN",dbn)
def fred1():
    r=requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=BAMLH0A0HYM2",headers={"User-Agent":"curl/8.5.0","Accept":"*/*"},timeout=(8,20)); log.append(f"fred {r.status_code} {r.text[:80]!r}")
    add("HYOAS",[tuple(x[:2]) for x in list(csv.reader(io.StringIO(r.text)))[1:] if x[1] not in("",".")])
step("FRED",fred1)
Y={"^GSPC":"SPX","^KS11":"KOSPI","GC=F":"GOLD","^MOVE":"MOVE","^VIX":"VIX","CL=F":"OIL","HG=F":"COPPER","^SPGSCI":"GSCI","DX-Y.NYB":"DXY","TLT":"TLT","IEF":"IEF","SHY":"SHY","HYG":"HYG","LQD":"LQD","DBC":"DBC","EEM":"EEM","XLP":"XLP","XLV":"XLV","XLU":"XLU","XLE":"XLE","XLK":"XLK","XLF":"XLF","KRW=X":"KRW","JPY=X":"JPY","VWEHX":"VWEHX","VFITX":"VFITX","VUSTX":"VUSTX","^NDX":"NDX"}
def yh():
    for s,n in Y.items():
        try:
            r=g(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}",40,params={"period1":473385600,"period2":int(time.time()),"interval":"1wk","events":"div"})
            j=r.json()["chart"]["result"][0]; q=j["indicators"]["quote"][0]["close"]; a=(j["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q
            add("Y_"+n,[(datetime.datetime.utcfromtimestamp(t+43200).date().isoformat(),f"{v:.4f}") for t,v in zip(j["timestamp"],a) if v])
        except Exception as e: log.append(f"Y_{n} FAIL {str(e)[:60]}")
        time.sleep(.4)
step("YAHOO",yh)
open("liq_probe.md","w").write("\n".join(log)+"\n===DATA===\n"+"\n".join(out)+"\n")
print("\n".join(log))
