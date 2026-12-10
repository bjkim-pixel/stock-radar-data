import os,re,requests
UA={"User-Agent":"Mozilla/5.0 Chrome/124"}
KEY=os.environ.get("KRX_API_KEY","").strip()
o=["# gdp probe"]
def t(label,f):
    try: o.append(f"## {label}\n"+str(f())[:1800])
    except Exception as e: o.append(f"## {label}\nERR {type(e).__name__} {str(e)[:200]}")
for bd in ("20091230","20090102","20081230","20070102"):
    def k(bd=bd):
        r=requests.get("https://data-dbg.krx.co.kr/svc/apis/idx/kospi_dd_trd",params={"basDd":bd},headers={**UA,"AUTH_KEY":KEY},timeout=30)
        rows=r.json().get("OutBlock_1",[]);return bd,len(rows),[x.get("MKTCAP") for x in rows if x.get("IDX_NM")=="코스피"]
    t("KRX "+bd,k)
t("OECD flows",lambda:sorted(set(re.findall(r'"id":"([^"]*(?:QNA|NAMAIN)[^"]*)"',requests.get("https://sdmx.oecd.org/public/rest/dataflow/all?format=jsondata",headers=UA,timeout=90).text)))[:30])
def q(u):
    r=requests.get(u,headers={**UA,"Accept":"text/csv"},timeout=90);return r.status_code,r.text[:900]
t("OECD QNA 시도1",lambda:q("https://sdmx.oecd.org/public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA,1.1/Q..KOR.S1..B1GQ.V..N?startPeriod=2024-Q1&format=csvfilewithlabels"))
t("OECD QNA 시도2",lambda:q("https://sdmx.oecd.org/public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_NATIO_CURR,1.1/Q.Y.KOR.S1.S1.B1GQ._Z._Z._Z.XDC.V.N?startPeriod=2024-Q1&format=csvfilewithlabels"))
t("WorldBank 연간 명목GDP(원)",lambda:requests.get("https://api.worldbank.org/v2/country/KOR/indicator/NY.GDP.MKTP.CN?format=json&per_page=80&date=2000:2025",timeout=60).text[:600])
open("380_gdp_probe.md","w").write("\n\n".join(o))
