# -*- coding: utf-8 -*-
"""해외 종목 실적 자료 시험(읽기만, DB 안 씀). 네이버 해외 재무 주소 후보를 몇 종목에 불러 응답 모양을 리포트로 남긴다.
사용법: python 210_ovs_earn_probe.py [네이버코드,쉼표]"""
import sys, json, time, requests
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36", "Referer": "https://m.stock.naver.com/"}
CODES = [x for x in (sys.argv[1] if len(sys.argv) > 1 else "").split(",") if x] or ["CRWD.O", "NVDA.O", "BRKb", "0700.HK", "7203.T", "600519.SS"]
URLS = ["https://api.stock.naver.com/stock/{c}/finance/annual", "https://api.stock.naver.com/stock/{c}/finance/quarter"]
_OLD = ["https://api.stock.naver.com/stock/{c}/finance/annual", "https://api.stock.naver.com/stock/{c}/finance/quarter",
        "https://m.stock.naver.com/api/stock/{c}/finance/annual", "https://m.stock.naver.com/api/stock/{c}/finance/quarter"]
L = []
def log(m=""): print(m, flush=True); L.append(str(m))
log("# 네이버 해외 재무 시험 " + time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()))
for c in CODES:
    log(f"\n## {c}")
    for u in URLS:
        url = u.format(c=c); time.sleep(0.6)
        try:
            r = requests.get(url, headers=H, timeout=20)
            log(f"- {url} → {r.status_code} {len(r.content)}B")
            if r.status_code != 200: continue
            j = r.json()
            log("  키: " + (", ".join(j.keys()) if isinstance(j, dict) else type(j).__name__))
            fi = (j.get("financeInfo") or (j if j.get("rowList") else None)) if isinstance(j, dict) else None
            if fi:
                log("  단위: " + str(fi.get("unit")) + " · 열: " + json.dumps([(t.get("title"), t.get("isConsensus")) for t in fi.get("trTitleList") or []], ensure_ascii=False))
                for row in fi.get("rowList") or []:
                    cols = row.get("columns") or {}
                    log(f"  {row.get('title')}: " + json.dumps({k: v.get("value") if isinstance(v, dict) else v for k, v in cols.items()}, ensure_ascii=False))
            else:
                log("  본문 앞부분: " + json.dumps(j, ensure_ascii=False)[:1500])
        except Exception as e:
            log(f"- {url} → 오류 {e}")
open("ovs_earn_probe.md", "w", encoding="utf-8").write("\n".join(L))
