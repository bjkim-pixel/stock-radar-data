# -*- coding: utf-8 -*-
"""삼성바이오·한화·한화솔루션: KIS 일봉(수정/원) vs 월봉(수정/원) 종가 비교 — 보정 계수가 기간(D/M)에 따라 다른지 확인"""
import os, time, datetime as dt, importlib, requests
KIS_KEY = os.environ["KIS_APP_KEY"]; KIS_SECRET = os.environ["KIS_APP_SECRET"]
tok = importlib.import_module("72_kis_token").get_token_cached()
BASE = "https://openapi.koreainvestment.com:9443"
H = lambda: {"Content-Type": "application/json; charset=utf-8", "authorization": f"Bearer {tok}", "appkey": KIS_KEY, "appsecret": KIS_SECRET, "tr_id": "FHKST03010100", "custtype": "P"}
def bars(code, per, adj, d1, d2):
    time.sleep(0.15)
    j = requests.get(BASE + "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", headers=H(), timeout=30,
        params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": d1, "FID_INPUT_DATE_2": d2, "FID_PERIOD_DIV_CODE": per, "FID_ORG_ADJ_PRC": str(adj)}).json()
    return {r["stck_bsop_date"]: float(r["stck_clpr"]) for r in (j.get("output2") or []) if r.get("stck_bsop_date")}
L = ["# KIS 일봉 vs 월봉 보정 비교"]
for code, name in [("207940", "삼성바이오로직스"), ("000880", "한화"), ("009830", "한화솔루션")]:
    L.append(f"## {name} {code}")
    for lab, d1, d2 in [("2021-12 말", "20211220", "20211231"), ("2023-12 말", "20231220", "20231231"), ("2025-12 말", "20251220", "20251231")]:
        da, dr = bars(code, "D", 0, d1, d2), bars(code, "D", 1, d1, d2)
        last = max(da) if da else None
        L.append(f"- {lab} 일봉 {last}: 수정(0) {da.get(last)} · 원(1) {dr.get(last)} · 계수 {da.get(last,0)/dr.get(last,1):.3f}" if last and last in dr else f"- {lab} 일봉 없음")
    ma, mr = bars(code, "M", 0, "20211101", "20211231"), bars(code, "M", 1, "20211101", "20211231")
    L.append(f"- 월봉 2021-12: 수정(0) {ma} · 원(1) {mr}")
open("lt_report.md", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L))
