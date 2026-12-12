# -*- coding: utf-8 -*-
"""삼성바이오로직스 2025-11 인적분할 전후 KIS 일봉: 수정주가(0) vs 원주가(1) 나란히"""
import os, time, importlib, requests
KIS_KEY = os.environ["KIS_APP_KEY"]; KIS_SECRET = os.environ["KIS_APP_SECRET"]
tok = importlib.import_module("72_kis_token").get_token_cached()
BASE = "https://openapi.koreainvestment.com:9443"
H = {"Content-Type": "application/json; charset=utf-8", "authorization": f"Bearer {tok}", "appkey": KIS_KEY, "appsecret": KIS_SECRET, "tr_id": "FHKST03010100", "custtype": "P"}
def bars(adj, d1, d2, per="D"):
    time.sleep(0.2)
    j = requests.get(BASE + "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", headers=H, timeout=30,
        params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "207940", "FID_INPUT_DATE_1": d1, "FID_INPUT_DATE_2": d2, "FID_PERIOD_DIV_CODE": per, "FID_ORG_ADJ_PRC": str(adj)}).json()
    return {r["stck_bsop_date"]: (float(r["stck_clpr"]), float(r.get("acml_vol") or 0)) for r in (j.get("output2") or []) if r.get("stck_bsop_date")}
a = bars(0, "20251020", "20251205"); r = bars(1, "20251020", "20251205")
L = ["# 삼성바이오 2025-10~12 일봉: 수정(0) / 원(1) / 계수 / 거래량"]
for d in sorted(a): L.append(f"- {d} 수정 {a[d][0]:,.0f} · 원 {r.get(d,(0,0))[0]:,.0f} · 계수 {a[d][0]/max(r.get(d,(1,0))[0],1):.3f} · 거래량 {a[d][1]:,.0f}")
am = bars(0, "20250101", "20251231", "M"); rm = bars(1, "20250101", "20251231", "M")
L.append("## 월봉 2025"); L += [f"- {d} 수정 {am[d][0]:,.0f} · 원 {rm.get(d,(0,0))[0]:,.0f}" for d in sorted(am)]
open("lt_report.md", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L))
