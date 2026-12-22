# -*- coding: utf-8 -*-
"""급등 무게수 종목 재료 기사 3개 — 2026-12-22 bj 요청(출처: 네이버 증권 종목 뉴스).
주식무게수 종목 · 무게수·종가베팅 종합 페이지 위쪽 "급등 무게수 종목 · 재료 기사" 카드용.
대상 이벤트: record_wt · record_wt_top(주식무게수 1·2위일) 중 최근 183일(화면 최대 6개월) 안에 그날 등락 +20% 이상인 (종목, 발생일).
기사 규칙(12-22 bj "주식무게수 발생 날짜부터 현재 날짜 기준"): 발생일 00:00 ~ 지금 기사 중 발생일에 가장 가까운 3개(재료 확인용).
  m.stock.naver.com 종목 뉴스(종목코드 기준, 키 없음)를 최신부터 페이지로 거슬러 올라가 발생일 이전까지 받음(최대 MAX_PAGES).
  한 번 3개를 다 찾은 이벤트는 이후 바뀌지 않으므로 이전 결과(news-feed 브랜치)를 그대로 다시 씀 → 네이버 요청 최소.
결과: surge_news.json (워크플로가 news-feed 브랜치에 올림 → 사이트가 raw.githubusercontent.com 에서 읽음).
  items["코드|발생일"] = {a:[{t,s,d,u}], cut: 발생일까지 못 거슬러 올라감(그보다 뒤 기사만 있음)}
Supabase 는 record_wt·record_wt_top 몇백 줄만 읽음(수십 KB 미만). DB 에 쓰지 않음. 매매·엔진과 무관.
사용: SUPABASE_DB_URL=... python 436_surge_news.py
"""
import os, sys, json, time, html, re, datetime as dt
import psycopg2, requests

DAYS, MIN_CHG, PER_EVENT, PAGE, MAX_PAGES = 183, 20, 3, 50, 30
API = "https://m.stock.naver.com/api/news/stock/{code}?pageSize={ps}&page={pg}"
PREV = "https://raw.githubusercontent.com/bjkim-pixel/stock-radar-data/news-feed/surge_news.json"
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
     "Referer": "https://m.stock.naver.com/"}
KST = dt.timezone(dt.timedelta(hours=9))

conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()
cur.execute("""select e.code, coalesce(max(s.name), e.code), e.trade_date::text
               from (select code, trade_date from record_wt where trade_date >= current_date - %s and change_pct >= %s
                     union select code, trade_date from record_wt_top where trade_date >= current_date - %s and change_pct >= %s) e
               left join stocks s on s.code = e.code
               group by e.code, e.trade_date order by e.code, e.trade_date""", (DAYS, MIN_CHG, DAYS, MIN_CHG))
ev = [(c, n, d) for c, n, d in cur.fetchall() if re.fullmatch(r"[0-9A-Z]{6}", c or "")]   # 깨진 코드 행(예: 날짜 모양) 제외
conn.close()
names, by_code = {}, {}
for c, n, d in ev:
    names[c] = n; by_code.setdefault(c, []).append(d)
print(f"대상 {len(ev)}건 · {len(by_code)}종목 (최근 {DAYS}일 · 무게수 1·2위일 그날 +{MIN_CHG}%↑)")

prev = {}
try:
    pj = requests.get(PREV, timeout=15).json()
    if pj.get("v") == 2:
        prev = pj.get("items") or {}
except Exception as e:
    print("이전 결과 못 읽음(처음부터 받음):", type(e).__name__)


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


def conv(x):
    oid, aid = str(x.get("officeId") or "").strip(), str(x.get("articleId") or "").strip()
    t = clean(x.get("titleFull") or x.get("title"))
    d = re.sub(r"\D", "", str(x.get("datetime") or ""))
    if not (oid.isdigit() and aid.isdigit() and t and len(d) >= 12):
        return None
    return dict(t=t, s=clean(x.get("officeName"))[:30], d=f"{d[:4]}-{d[4:6]}-{d[6:8]} {d[8:10]}:{d[10:12]}",
                u=f"https://n.news.naver.com/mnews/article/{oid}/{aid}")


ps = PAGE
def fetch_back(code, until):
    """최신부터 거슬러 올라가 until(YYYY-MM-DD) 이전 기사가 나올 때까지. (기사들, 발생일까지 닿았는지). 오류면 예외."""
    global ps
    arts, seen = [], set()
    for pg in range(1, MAX_PAGES + 1):
        r = requests.get(API.format(code=code, ps=ps, pg=pg), headers=H, timeout=15)
        if r.status_code == 400 and ps != 20 and pg == 1:   # 큰 페이지를 안 받으면 20개로
            ps = 20; r = requests.get(API.format(code=code, ps=ps, pg=pg), headers=H, timeout=15)
        r.raise_for_status()
        raw = items_of(r.json())
        got = [a for a in (conv(x) for x in raw) if a and a["u"] not in seen]
        for a in got:
            seen.add(a["u"]); arts.append(a)
        if not raw or len(raw) < ps or not got:   # 더 오래된 기사 없음 = 끝까지 봄
            return arts, True
        if min(a["d"] for a in got) < until:
            return arts, True
        time.sleep(0.25)
    return arts, False


items, fail, reqs, reused = {}, [], 0, 0
for code, dates in by_code.items():
    need = []
    for d in dates:
        k = f"{code}|{d}"; p = prev.get(k)
        if p and (p.get("cut") or len(p.get("a") or []) >= PER_EVENT):   # 3개 다 찾았거나 끝까지 못 가는 오래된 이벤트 → 그대로
            items[k] = p; reused += 1
        else:
            need.append(d)
    if not need:
        continue
    try:
        arts, reached = fetch_back(code, min(need)); reqs += 1
    except Exception as e:
        fail.append(f"{names[code]}({code}): {type(e).__name__} {str(e)[:80]}")
        for d in need:
            if f"{code}|{d}" in prev:
                items[f"{code}|{d}"] = prev[f"{code}|{d}"]
        continue
    oldest = min((a["d"] for a in arts), default="9999")
    for d in need:
        titles, pick = set(), []
        for a in sorted((a for a in arts if a["d"] >= d), key=lambda z: z["d"]):
            if a["t"] in titles:
                continue
            titles.add(a["t"]); pick.append(a)
            if len(pick) >= PER_EVENT:
                break
        items[f"{code}|{d}"] = dict(a=pick, cut=bool(not reached and oldest > d))
    time.sleep(0.3)

n_ev = len(ev)
empty = [k for k, v in items.items() if not v["a"]]
cut = [k for k, v in items.items() if v.get("cut")]
print(f"종목 요청 {reqs} · 이전 결과 재사용 {reused}건 · 기사 있음 {len(items) - len(empty)}건 · 기간 내 없음 {len(empty)}건 · 발생일까지 못 감 {len(cut)}건 · 실패 {len(fail)}")
for f in fail[:15]:
    print("  실패", f)
if empty:
    print("  기간 내 없음:", ", ".join(f"{names.get(k[:6], k[:6])} {k[7:]}" for k in empty[:20]))
if cut:
    print("  발생일까지 못 감:", ", ".join(f"{names.get(k[:6], k[:6])} {k[7:]}" for k in cut[:20]))
if ev and (len(fail) > len(by_code) / 2 or not any(v["a"] for v in items.values())):
    print("절반 넘게 실패했거나 기사가 하나도 없음 — 네이버가 막았거나 응답 형식이 바뀐 것 같습니다. 이전 결과를 그대로 둡니다.")
    sys.exit(1)

out = dict(v=2, updated=dt.datetime.now(KST).isoformat(timespec="minutes"), src="네이버 증권 종목 뉴스",
           rule="발생일부터 지금까지, 발생일에 가까운 3개", days=DAYS, min_chg=MIN_CHG, n=n_ev, items=items)
with open("surge_news.json", "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
print(f"surge_news.json {os.path.getsize('surge_news.json'):,} bytes")
