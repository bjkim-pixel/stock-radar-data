# -*- coding: utf-8 -*-
"""읽기 전용 진단(2027-01-02): WISEreport 차단 여부·대체 경로 확인."""
import time, requests

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
FULL = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Referer": "https://finance.naver.com/item/main.naver?code=005930",
}
TESTS = [
    ("https FULL headers 005930", "https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd=005930", FULL),
    ("http  005930", "http://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd=005930", {"User-Agent": UA}),
    ("https root", "https://navercomp.wisereport.co.kr/", {"User-Agent": UA}),
    ("https 494120 via www", "https://www.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd=494120", {"User-Agent": UA}),
    ("fncgide main A005930", "https://comp.fnguide.com/SVO2/ASP/SVD_Main.asp?pGB=1&gicode=A005930", {"User-Agent": UA}),
    ("naver finance c1010001 (comp)", "https://finance.naver.com/item/coinfo.naver?code=005930", {"User-Agent": UA}),
    ("m.stock integration 005930", "https://m.stock.naver.com/api/stock/005930/integration", {"User-Agent": UA}),
]

out = ["# WISEreport 대체 경로 진단 (2027-01-02)"]
for name, url, hdr in TESTS:
    t0 = time.time()
    try:
        r = requests.get(url, timeout=20, headers=hdr, allow_redirects=True)
        txt = r.content.decode("utf-8", "replace")
        out.append(f"- {name} → HTTP {r.status_code} len={len(r.content)} dot_cmp={txt.count('dot_cmp')} final={r.url[:90]} t={time.time()-t0:.1f}s")
    except Exception as e:
        out.append(f"- {name} → {type(e).__name__}: {str(e)[:150]} t={time.time()-t0:.1f}s")
    time.sleep(1)

open("_probe_wisereport_test2.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
