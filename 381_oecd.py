import requests
UA={"User-Agent":"Mozilla/5.0 Chrome/124","Accept":"text/csv"}
o=["# oecd"]
B="https://sdmx.oecd.org/public/rest/data/"
for fl in ("OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_NATIO_CURR,1.1","OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA,1.1","OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_CAPITA,1.1"):
    for u in (f"{B}{fl}/all?c[REF_AREA]=KOR&c[TIME_PERIOD]=ge:2025-Q1&dimensionAtObservation=AllDimensions&format=csvfilewithlabels",f"{B}{fl}/Q..KOR............?startPeriod=2025-Q1&format=csvfilewithlabels"):
        try:
            r=requests.get(u,headers=UA,timeout=90);o.append(f"## {fl}\n{u[-90:]}\n{r.status_code}\n{r.text[:1500]}")
        except Exception as e:o.append(f"ERR {e}")
open("381_oecd.md","w").write("\n\n".join(o))
