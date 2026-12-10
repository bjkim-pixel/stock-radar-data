import os,json,requests
UA={"User-Agent":"Mozilla/5.0 Chrome/124"}
KEY=os.environ.get("KRX_API_KEY","").strip()
o=["# mcap/gdp probe",f"KRX key: {'있음' if KEY else '없음'}"]
def t(label,f):
    try: o.append(f"## {label}\n"+str(f())[:1500])
    except Exception as e: o.append(f"## {label}\nERR {type(e).__name__} {str(e)[:200]}")
def krx(path,bd):
    r=requests.get(f"https://data-dbg.krx.co.kr/svc/apis/{path}",params={"basDd":bd},headers={**UA,"AUTH_KEY":KEY},timeout=30)
    j=r.json() if r.headers.get("content-type","").startswith("application/json") else r.text[:200]
    rows=j.get("OutBlock_1",[]) if isinstance(j,dict) else []
    keep=[x for x in rows if x.get("IDX_NM") in ("코스피","코스닥","KOSPI","KOSDAQ")]
    return r.status_code,len(rows),keep or (j if not rows else rows[:1])
if KEY:
    for bd in ("20261209","20250102","20200102","20150102","20100104","20050103","20010102"):
        t(f"KRX kospi {bd}",lambda:krx("idx/kospi_dd_trd",bd))
    t("KRX kosdaq 20261209",lambda:krx("idx/kosdaq_dd_trd","20261209"))
    t("KRX kosdaq 20100104",lambda:krx("idx/kosdaq_dd_trd","20100104"))
# OECD SDMX
def oecd():
    u="https://sdmx.oecd.org/public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_CAPITA,1.1/Q.Y.KOR.S1.S1.B1GQ.....V.N?startPeriod=2024-Q1&format=csvfilewithlabels"
    r=requests.get(u,headers=UA,timeout=60);return r.status_code,r.text[:700]
t("OECD SDMX 분기 GDP",oecd)
def oecd2():
    u="https://sdmx.oecd.org/public/rest/dataflow/OECD.SDD.NAD/all?format=jsondata"
    r=requests.get(u,headers=UA,timeout=60);return r.status_code,[x for x in r.text.split('"id":"') if 'QNA' in x[:40]][:8]
t("OECD dataflows",oecd2)
open("379_mcap_probe.md","w").write("\n\n".join(o))
