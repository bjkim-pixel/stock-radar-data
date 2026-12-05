# -*- coding: utf-8 -*-
"""읽기 전용: KIS 재무비율(BPS) 몇 기간 치 오는지 + DB 일별 주가 기간(삼성전자·SK하이닉스). 결과: pbr350.md"""
import os, time, json, importlib, requests, psycopg2
KIS_KEY=os.environ.get("KIS_APP_KEY",""); KIS_SECRET=os.environ.get("KIS_APP_SECRET","")
BASE="https://openapi.koreainvestment.com:9443"
tok=importlib.import_module("72_kis_token").get_token_cached()
L=["# PBR 데이터 점검"]
def call(path,tr,params):
    time.sleep(0.4)
    r=requests.get(BASE+path,params=params,timeout=25,headers={"Content-Type":"application/json; charset=utf-8","authorization":f"Bearer {tok}","appkey":KIS_KEY,"appsecret":KIS_SECRET,"tr_id":tr,"custtype":"P"})
    try: return r.status_code,r.json()
    except Exception: return r.status_code,{'rt_cd':'?','msg1':'비JSON: '+r.text[:200].replace(chr(10),' ')}
for code in ["005930","000660"]:
    for lab,div in [("연간","0"),("분기","1")]:
        L.append(f"\n## {code} 재무비율 {lab}")
        try:
            sc,j=call("/uapi/domestic-stock/v1/finance/financial-ratio","FHKST66430300",{"fid_cond_mrkt_div_code":"J","fid_input_iscd":code,"FID_DIV_CLS_CODE":div})
            out=j.get("output") or []
            L.append(f"http {sc} rt_cd {j.get('rt_cd')} msg {j.get('msg1')} 행수 {len(out)}")
            if out:
                L.append("필드: "+", ".join(out[0].keys()))
                L.append("기간: "+", ".join(str(o.get('stac_yymm')) for o in out))
                L.append("BPS: "+", ".join(str(o.get('bps')) for o in out))
        except Exception as e: L.append("오류 "+str(e)[:150])
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur=con.cursor()
L.append("\n## DB 일별 주가 기간")
for code in ["005930","000660"]:
    cur.execute("select min(trade_date)::text,max(trade_date)::text,count(*) from daily_price where code=%s",(code,))
    L.append(f"{code}: {cur.fetchone()}")
L.append("\n## KIS 기간별 시세(주봉) 페이징 — 삼성전자 과거 몇 년까지?")
try:
    end="20261204"; n=0; first=None
    for _ in range(40):
        sc,j=call("/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice","FHKST03010100",{"FID_COND_MRKT_DIV_CODE":"J","FID_INPUT_ISCD":"005930","FID_INPUT_DATE_1":"20000101","FID_INPUT_DATE_2":end,"FID_PERIOD_DIV_CODE":"W","FID_ORG_ADJ_PRC":"0"})
        rows=[x for x in (j.get("output2") or []) if x.get("stck_bsop_date")]
        if not rows: L.append(f"중단: http {sc} {j.get('msg1')}"); break
        n+=len(rows); first=rows[-1]["stck_bsop_date"]
        d=first; import datetime as _d; e=_d.datetime.strptime(d,"%Y%m%d")-_d.timedelta(days=1); end=e.strftime("%Y%m%d")
        if len(rows)<100: break
    L.append(f"주봉 합계 {n}행, 가장 오래된 {first}")
except Exception as e: L.append("오류 "+str(e)[:150])
L.append("\n## DB stock_earnings BPS 기간")
for code in ["005930","000660"]:
    cur.execute("select freq,min(period),max(period),count(*) filter (where bps is not null) from stock_earnings where code=%s group by freq",(code,))
    L.append(f"{code}: {cur.fetchall()}")
open("pbr350.md","w",encoding="utf-8").write("\n".join(L))
