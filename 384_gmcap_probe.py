import requests,json
UA={"User-Agent":"Mozilla/5.0 Chrome/124"}
o=["# 해외 시가총액 출처 시험"]
def t(label,u,n=700):
    try:
        r=requests.get(u,headers=UA,timeout=60);o.append(f"## {label}\n{u[:120]}\n{r.status_code} {r.headers.get('content-type')}\n{r.text[:n]}")
    except Exception as e:o.append(f"## {label}\nERR {type(e).__name__} {str(e)[:150]}")
for c in ("USA","JPN","CHN"):
    t(f"WorldBank 시총 ÷ GDP(%) {c}",f"https://api.worldbank.org/v2/country/{c}/indicator/CM.MKT.LCAP.GD.ZS?format=json&per_page=60&date=2000:2025",500)
t("WorldBank 시총(USD) USA","https://api.worldbank.org/v2/country/USA/indicator/CM.MKT.LCAP.CD?format=json&per_page=5&date=2015:2025",500)
t("FRED 미국 주식 시장가치(분기, Z.1)","https://fred.stlouisfed.org/graph/fredgraph.csv?id=NCBEILQ027S&cosd=2020-01-01",500)
t("FRED Wilshire5000 풀캡지수(일)","https://fred.stlouisfed.org/graph/fredgraph.csv?id=WILL5000PRFC&cosd=2026-11-01",400)
t("FRED 미국 명목GDP(분기)","https://fred.stlouisfed.org/graph/fredgraph.csv?id=GDP&cosd=2025-01-01",300)
t("FRED 일본 주가지수","https://fred.stlouisfed.org/graph/fredgraph.csv?id=NIKKEI225&cosd=2026-11-20",300)
t("JPX 시가총액 통계 페이지","https://www.jpx.co.jp/english/markets/statistics-equities/misc/01.html",500)
t("OECD 일본 GDP 분기","https://sdmx.oecd.org/public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_NATIO_CURR,1.1/Q.Y.JPN.S1.S1.B1GQ._Z._Z._Z.XDC.V.N.T0102?startPeriod=2025-Q1&format=csvfilewithlabels",300)
t("OECD 중국 GDP 분기","https://sdmx.oecd.org/public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_NATIO_CURR,1.1/Q..CHN.S1.S1.B1GQ._Z._Z._Z.XDC.V.N.T0102?startPeriod=2025-Q1&format=csvfilewithlabels",300)
t("OECD 미국 GDP 분기","https://sdmx.oecd.org/public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_NATIO_CURR,1.1/Q.Y.USA.S1.S1.B1GQ._Z._Z._Z.XDC.V.N.T0102?startPeriod=2025-Q1&format=csvfilewithlabels",300)
t("Yahoo ^GSPC(시총 아님, 참고)","https://query1.finance.yahoo.com/v8/finance/chart/%5E990100-USD-STRD?range=1mo&interval=1d",300)
t("Stooq 상하이종합","https://stooq.com/q/d/l/?s=%5Eshc&i=d",200)
t("Siblis/기타 Buffett","https://www.currentmarketvaluation.com/models/buffett-indicator.php",200)
open("384_gmcap_probe.md","w").write("\n\n".join(o))
