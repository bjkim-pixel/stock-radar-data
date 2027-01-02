# -*- coding: utf-8 -*-
"""읽기 전용 진단(2027-01-02): 기업개요 대체 경로(네이버 모바일 API / r.jina.ai) 확인."""
import json, requests

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
out = ["# 기업개요 대체 경로 진단 (2027-01-02)"]

# 1) 네이버 모바일 통합 API
try:
    r = requests.get("https://m.stock.naver.com/api/stock/494120/integration", timeout=20,
                     headers={"User-Agent": UA})
    out.append("## m.stock integration 494120 → HTTP %s len=%s" % (r.status_code, len(r.content)))
    j = r.json()
    out.append("- top keys: " + ", ".join(sorted(j.keys())))
    for k, v in j.items():
        s = json.dumps(v, ensure_ascii=False)
        if any(w in k.lower() for w in ("desc", "summ", "overview", "intro", "company", "profile")):
            out.append(f"- {k}: {s[:300]}")
except Exception as e:
    out.append("m.stock integration error: %r" % (e,))

# 2) 네이버 모바일 기업개요 후보 endpoint 들
for path in ["company", "profile", "basic", "summary"]:
    try:
        r = requests.get(f"https://m.stock.naver.com/api/stock/494120/{path}", timeout=15, headers={"User-Agent": UA})
        out.append(f"- m.stock /api/stock/494120/{path} → HTTP {r.status_code} len={len(r.content)} :: {r.text[:160]!r}")
    except Exception as e:
        out.append(f"- m.stock /api/stock/494120/{path} → {type(e).__name__}: {str(e)[:120]}")

# 3) r.jina.ai 프록시로 WISEreport 접근
try:
    u = "https://r.jina.ai/https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd=494120"
    r = requests.get(u, timeout=45, headers={"User-Agent": UA})
    txt = r.text
    out.append(f"## r.jina.ai → HTTP {r.status_code} len={len(txt)} contains_기업개요={'기업개요' in txt} contains_dot_cmp={'dot_cmp' in txt}")
    out.append("```\n" + txt[:1200] + "\n```")
except Exception as e:
    out.append("r.jina.ai error: %r" % (e,))

open("_probe_overview_alt.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
