"""한국투자증권 '국내 증시자금 종합'(FHKST649100C0) — 금융투자협회 자료를 그대로 전해 줌(단위 억원).
2026-12-15: 금융투자협회 FreeSIS가 GitHub 수집 서버에서 접속 시간 초과(11-25부터) → 신용융자 합계·미수금·투자자예탁금을 여기서 받음.
11-10~11-25 12일치가 FreeSIS 저장값과 같음을 확인(시험 run 49480654234). 한 번에 입력일부터 과거로 100거래일, 공시는 하루 늦음.
없음: 코스피·코스닥 나눔, 반대매매, 신용거래대주.
"""
import os, time, datetime, requests

URL = "https://openapi.koreainvestment.com:9443/uapi/domestic-stock/v1/quotations/mktfunds"

def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except Exception:
        return None

def fetch(token, start, today=None, appkey=None, appsecret=None, log=print):
    """{date: {'deposit','credit','unpaid'}} (억원). start 날짜까지 과거로 100거래일씩 받음."""
    hd = {"Content-Type": "application/json; charset=utf-8", "authorization": f"Bearer {token}",
          "appkey": appkey or os.environ.get("KIS_APP_KEY", ""), "appsecret": appsecret or os.environ.get("KIS_APP_SECRET", ""),
          "tr_id": "FHKST649100C0", "custtype": "P"}
    today = today or datetime.date.today()
    out, end, seen = {}, today.strftime("%Y%m%d"), set()
    while end not in seen:
        seen.add(end)
        rows = None
        for k in range(3):
            time.sleep(0.35 + k)   # 초당 한도 아래로, 다시 시도할 땐 더 쉼
            try:
                j = requests.get(URL, headers=hd, params={"FID_INPUT_DATE_1": end}, timeout=20).json()
            except Exception as ex:
                log(f"  (증시자금 조회 예외: {str(ex)[:80]})"); continue
            if j.get("rt_cd") == "0":
                rows = j.get("output") or []; break
            log(f"  (증시자금 조회 실패 {end}: {str(j.get('msg1'))[:60]})")
        if not rows:
            break
        for x in rows:
            d = str(x.get("bsop_date") or "")
            if len(d) != 8:
                continue
            dd = datetime.date(int(d[:4]), int(d[4:6]), int(d[6:]))
            if dd < start:
                continue
            out[dd] = {"deposit": _num(x.get("cust_dpmn_amt")), "credit": _num(x.get("crdt_loan_rmnd")), "unpaid": _num(x.get("uncl_amt"))}
        first = min(str(x.get("bsop_date")) for x in rows if x.get("bsop_date"))
        if first <= start.strftime("%Y%m%d"):
            break
        end = (datetime.datetime.strptime(first, "%Y%m%d") - datetime.timedelta(days=1)).strftime("%Y%m%d")
    return out
