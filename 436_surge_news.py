# -*- coding: utf-8 -*-
"""급등 무게수 종목 최신 기사 3개 — 2026-12-22 bj 요청(출처: 네이버 증권 종목 뉴스).
주식무게수 종목 · 무게수·종가베팅 종합 페이지 위쪽 "급등 무게수 종목 · 재료 기사" 카드용.
대상: record_wt(주식무게수 1·2위일) 중 최근 183일(화면 최대 기간 6개월) 안에 그날 등락 +20% 이상인 종목.
기사: m.stock.naver.com 종목 뉴스(종목코드 기준, 키 없음)에서 최신 3개 — 제목·언론사·시각·네이버 뉴스 링크만.
결과: surge_news.json (워크플로가 news-feed 브랜치에 올림 → 사이트가 raw.githubusercontent.com 에서 읽음).
Supabase 는 record_wt 몇십 줄만 읽음(수 KB). DB 에 쓰지 않음. 매매·엔진과 무관.
사용: SUPABASE_DB_URL=... python 436_surge_news.py
"""
import os, sys, json, time, html, re, datetime as dt
import psycopg2, requests

DAYS, MIN_CHG, PER_STOCK = 183, 20, 3
API = "https://m.stock.naver.com/api/news/stock/{code}?pageSize=20&page=1"
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
     "Referer": "https://m.stock.naver.com/"}
KST = dt.timezone(dt.timedelta(hours=9))

conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()
cur.execute("""select r.code, coalesce(max(s.name), r.code)
               from record_wt r left join stocks s on s.code = r.code
               where r.trade_date >= current_date - %s and r.change_pct >= %s
               group by r.code order by r.code""", (DAYS, MIN_CHG))
targets = [(c, n) for c, n in cur.fetchall() if re.fullmatch(r"[0-9A-Z]{6}", c or "")]; conn.close()   # 깨진 코드 행(예: 날짜 모양) 제외
print(f"대상 {len(targets)}종목 (최근 {DAYS}일 · 무게수 1·2위일 그날 +{MIN_CHG}%↑)")


def items_of(js):
    """응답이 [{items:[...]}, ...] 묶음이든 기사 목록이든 기사 dict 만 꺼낸다."""
    out = []
    if isinstance(js, dict):
        js = js.get("items") or js.get("result") or js.get("list") or []
    for g in js if isinstance(js, list) else []:
        if isinstance(g, dict) and isinstance(g.get("items"), list):
            out += [x for x in g["items"] if isinstance(x, dict)]
        elif isinstance(g, dict):
            out.append(g)
    return out


def clean(t):
    t = html.unescape(re.sub(r"<[^>]+>", "", str(t or ""))).strip()
    return re.sub(r"\s+", " ", t)[:160]


def pick(code):
    r = requests.get(API.format(code=code), headers=H, timeout=15)
    r.raise_for_status()
    rows, seen = [], set()
    for x in items_of(r.json()):
        oid, aid = str(x.get("officeId") or "").strip(), str(x.get("articleId") or "").strip()
        t = clean(x.get("titleFull") or x.get("title"))
        d = re.sub(r"\D", "", str(x.get("datetime") or ""))
        if not (oid.isdigit() and aid.isdigit() and t and len(d) >= 12) or t in seen:
            continue
        seen.add(t)
        rows.append(dict(t=t, s=clean(x.get("officeName"))[:30], d=f"{d[:4]}-{d[4:6]}-{d[6:8]} {d[8:10]}:{d[10:12]}",
                         u=f"https://n.news.naver.com/mnews/article/{oid}/{aid}"))
    rows.sort(key=lambda z: z["d"], reverse=True)
    return rows[:PER_STOCK]


items, fail, empty = {}, [], []
for code, name in targets:
    try:
        L = pick(code)
        items[code] = L          # 빈 목록 = 받았지만 기사 없음(화면이 "기사 없음"으로 표시)
        if not L:
            empty.append(name)
    except Exception as e:
        fail.append(f"{name}({code}): {type(e).__name__} {str(e)[:80]}")
    time.sleep(0.4)

print(f"기사 받음 {len(items)} · 기사 없음 {len(empty)} · 실패 {len(fail)}")
for f in fail[:15]:
    print("  실패", f)
if empty:
    print("  기사 없음:", ", ".join(empty[:20]))
if targets and (len(fail) > len(targets) / 2 or not any(items.values())):
    print("절반 넘게 실패 — 네이버가 막았거나 응답 형식이 바뀐 것 같습니다. 이전 결과를 그대로 둡니다.")
    sys.exit(1)

out = dict(updated=dt.datetime.now(KST).isoformat(timespec="minutes"), src="네이버 증권 종목 뉴스",
           days=DAYS, min_chg=MIN_CHG, n=len(targets), items=items)
with open("surge_news.json", "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
print(f"surge_news.json {os.path.getsize('surge_news.json'):,} bytes")
