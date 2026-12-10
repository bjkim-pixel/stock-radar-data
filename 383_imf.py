import requests
UA={"User-Agent":"Mozilla/5.0 Chrome/124"}
o=["# imf"]
def t(label,u,h=None):
    try:
        r=requests.get(u,headers={**UA,**(h or {})},timeout=90);o.append(f"## {label}\n{u}\n{r.status_code} {r.headers.get('content-type')}\n{r.text[:1200]}")
    except Exception as e:o.append(f"## {label}\nERR {e}")
t("DataMapper 지표목록 NGDP*","https://www.imf.org/external/datamapper/api/v1/indicators")
t("DataMapper NGDPD KOR","https://www.imf.org/external/datamapper/api/v1/NGDPD/KOR")
t("DataMapper NGDP KOR","https://www.imf.org/external/datamapper/api/v1/NGDP/KOR")
t("IMF SDMX3 dataflow","https://api.imf.org/external/sdmx/3.0/structure/dataflow/IMF.RES/WEO/+")
t("IMF SDMX2.1 WEO KOR NGDP","https://api.imf.org/external/sdmx/2.1/data/WEO/KOR.NGDP.A?format=sdmx-json")
t("IMF SDMX3 data","https://api.imf.org/external/sdmx/3.0/data/dataflow/IMF.RES/WEO/+/KOR.NGDP.A?dimensionAtObservation=TIME_PERIOD")
open("383_imf.md","w").write("\n\n".join(o))
