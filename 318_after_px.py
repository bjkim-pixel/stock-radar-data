import os, subprocess, requests, datetime
tok=subprocess.run(["python","72_kis_token.py"],capture_output=True,text=True).stdout.strip()
B="https://openapi.koreainvestment.com:9443"
H=lambda tr:{"authorization":"Bearer "+tok,"appkey":os.environ["KIS_APP_KEY"],"appsecret":os.environ["KIS_APP_SECRET"],"tr_id":tr,"custtype":"P"}
codes=["064400","005930","001570"]
o=["KST "+datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%H:%M:%S")]
for m in ["J","UN","NX"]:
    p={}
    for i,c in enumerate(codes): p[f"FID_COND_MRKT_DIV_CODE_{i+1}"]=m; p[f"FID_INPUT_ISCD_{i+1}"]=c
    r=requests.get(B+"/uapi/domestic-stock/v1/quotations/intstock-multprice",headers=H("FHKST11300006"),params=p,timeout=15).json()
    o.append(f"multprice {m}: rt={r.get('rt_cd')} {r.get('msg1','')}")
    for x in r.get("output") or []: o.append(f"  {x.get('inter_shrn_iscd')} prpr={x.get('inter2_prpr')} oprc={x.get('inter2_oprc')} chg={x.get('prdy_ctrt')} vol={x.get('acml_vol')}")
for m in ["J","UN","NX"]:
    r=requests.get(B+"/uapi/domestic-stock/v1/quotations/inquire-price",headers=H("FHKST01010100"),params={"FID_COND_MRKT_DIV_CODE":m,"FID_INPUT_ISCD":"064400"},timeout=15).json()
    x=r.get("output") or {}; o.append(f"inquire-price {m}: rt={r.get('rt_cd')} {r.get('msg1','')} prpr={x.get('stck_prpr')} oprc={x.get('stck_oprc')} vol={x.get('acml_vol')}")
r=requests.get(B+"/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice",headers=H("FHKST03010200"),params={"FID_ETC_CLS_CODE":"","FID_COND_MRKT_DIV_CODE":"UN","FID_INPUT_ISCD":"064400","FID_INPUT_HOUR_1":datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%H%M00"),"FID_PW_DATA_INCU_YN":"N"},timeout=15).json()
for x in (r.get("output2") or [])[:3]: o.append(f"분봉 UN {x.get('stck_cntg_hour')} {x.get('stck_prpr')} vol={x.get('cntg_vol')}")
open("after_px.md","w").write("\n".join(o))
