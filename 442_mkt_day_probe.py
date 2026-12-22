# -*- coding: utf-8 -*-
"""오르는 날/내리는 날 매매 규칙 검증용 시세(Yahoo) 받기 — DB 접속·저장 없음. 검증이 끝나면 지움."""
import requests, time, datetime
H={"User-Agent":"Mozilla/5.0"}; out=[]; log=[]
S={"KOSPI":"^KS11","KOSDAQ":"^KQ11","K200":"069500.KS","INV":"114800.KS","INV2":"252670.KS","LEV":"122630.KS"}
for n,s in S.items():
    for iv,rg in (("1d",None),("1h","730d"),("5m","60d")):
        for h in ("query1","query2"):
            try:
                p={"interval":iv}; p.update({"range":rg} if rg else {"period1":820000000,"period2":int(time.time())+86400})
                r=requests.get(f"https://{h}.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(s)}",params=p,headers=H,timeout=40)
                if r.status_code!=200: log.append(f"{n} {iv} {r.status_code}"); continue
                j=r.json()["chart"]["result"][0]; q=j["indicators"]["quote"][0]; rows=[]
                for i,t in enumerate(j["timestamp"]):
                    v=[q[k][i] for k in ("open","high","low","close")]
                    if None in v: continue
                    d=datetime.datetime.fromtimestamp(t+32400,datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")
                    rows.append(d+","+",".join(f"{x:.2f}" for x in v))
                out.append(f"#{n}_{iv}\n"+"\n".join(rows)); log.append(f"{n} {iv} {len(rows)} {rows[0][:16]}~{rows[-1][:16]}"); break
            except Exception as e: log.append(f"{n} {iv} {str(e)[:60]}")
        time.sleep(.4)
open("mkt_day.md","w").write("\n".join(log)+"\n===DATA===\n"+"\n".join(out)+"\n"); print("\n".join(log))
