# -*- coding: utf-8 -*-
"""돈의 순환(금리·유동성) 카드 시험용: FRED·Yahoo 장기 자료를 받아 압축 CSV 한 파일로 남김. DB 접속·저장 없음."""
import requests, io, csv, time, datetime, json
H={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) Chrome/124"}
F="DFEDTARU DFF DGS2 DGS10 DGS3MO DFII10 T10YIE SOFR IORB WALCL WTREGEN RRPONTSYD WRESBAL TOTLL NFCI NFCICREDIT NFCIRISK NFCILEVERAGE BAMLH0A0HYM2 BAMLC0A0CM BAA10Y AAA10Y DRTSCILM DTWEXBGS DTWEXM DEXJPUS DEXKOUS VIXCLS CPIAUCSL CPILFESL UNRATE INDPRO ICSA M2SL SP500 IRLTLT01KRM156N IRLTLT01JPM156N".split()
Y={"^GSPC":"SPX","^KS11":"KOSPI","GC=F":"GOLD","^MOVE":"MOVE","CL=F":"OIL","HG=F":"COPPER","^BCOM":"BCOM","^SPGSCI":"GSCI","DX-Y.NYB":"DXY","TLT":"TLT","IEF":"IEF","SHY":"SHY","HYG":"HYG","LQD":"LQD","DBC":"DBC","GLD":"GLD","EEM":"EEM","XLP":"XLP","XLV":"XLV","XLU":"XLU","XLE":"XLE","XLK":"XLK","XLF":"XLF","KRW=X":"KRW"}
out=[]; log=[]
for s in F:
    for k in range(3):
        try:
            r=requests.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={s}",headers=H,timeout=40)
            rows=[x for x in list(csv.reader(io.StringIO(r.text)))[1:] if len(x)>1 and x[1] not in("",".")]
            assert r.status_code==200 and rows
            rows=[x for x in rows if x[0]>="1985"]
            out.append("#"+s+"\n"+"\n".join(f"{a},{b}" for a,b in rows)); log.append(f"{s} {len(rows)} {rows[0][0]}~{rows[-1][0]} last {rows[-1][1]}"); break
        except Exception as e:
            if k==2: log.append(f"{s} FAIL {str(e)[:60]}")
            time.sleep(2)
for s,n in Y.items():
    try:
        r=requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}",params={"period1":473385600,"period2":int(time.time()),"interval":"1wk","events":"div"},headers=H,timeout=40)
        j=r.json()["chart"]["result"][0]; q=j["indicators"]["quote"][0]["close"]; a=(j["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q
        rows=[(datetime.datetime.utcfromtimestamp(t).date().isoformat(),v) for t,v in zip(j["timestamp"],a) if v]
        out.append("#Y_"+n+"\n"+"\n".join(f"{d},{v:.4f}" for d,v in rows)); log.append(f"Y_{n} {len(rows)} {rows[0][0]}~{rows[-1][0]} last {rows[-1][1]:.3f}")
    except Exception as e: log.append(f"Y_{n} FAIL {str(e)[:60]}")
    time.sleep(.5)
open("liq_probe.md","w").write("\n".join(log)+"\n===DATA===\n"+"\n".join(out)+"\n")
print("\n".join(log))
