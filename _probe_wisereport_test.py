# -*- coding: utf-8 -*-
"""읽기 전용 진단(2027-01-02): WISEreport 기업개요 URL 응답 확인 (신규 코드 vs 기존 코드)."""
import time, requests

BASE = "https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd={}"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
CODES = ["494120", "475960", "468530", "005930"]

out = ["# WISEreport 연결 진단 (2027-01-02)"]
for c in CODES:
    res = []
    for i in range(3):
        t0 = time.time()
        try:
            r = requests.get(BASE.format(c), timeout=20,
                             headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
            body = r.content
            try:
                text = body.decode("utf-8", "replace")
            except Exception:
                text = ""
            res.append(f"try{i+1}: HTTP {r.status_code} len={len(body)} dot_cmp={text.count('dot_cmp')} t={time.time()-t0:.1f}s")
        except Exception as e:
            res.append(f"try{i+1}: {type(e).__name__}: {str(e)[:160]} t={time.time()-t0:.1f}s")
        time.sleep(1.0 + i)
    out.append(f"\n## {c}")
    out += ["- " + x for x in res]

# 일반 인터넷 연결(대조군): 네이버 금융 페이지만 GET
try:
    r = requests.get("https://finance.naver.com/item/main.naver?code=005930", timeout=20,
                     headers={"User-Agent": UA})
    out.append(f"\n## 대조군 finance.naver.com → HTTP {r.status_code} len={len(r.content)}")
except Exception as e:
    out.append(f"\n## 대조군 finance.naver.com → {type(e).__name__}: {str(e)[:200]}")

open("_probe_wisereport_test.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
