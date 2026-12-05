# 전략 H 관찰 목록(어제 일봉 기준) 재현 — 읽기 전용. 결과: cuph_watch.md
import os, psycopg2, psycopg2.extras
from collections import defaultdict
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
O = dict(wMin=3, amt=1000, body=5, pos=50, ax=2.5, win=40, dip=8, dipMax=40, w2=0.3, a2=300)
cur.execute("select max(trade_date)::text d from daily_price"); D = cur.fetchone()["d"]
cur.execute("""select distinct code from daily_price where weight_per_share>=%s and trade_amount>=%s and trade_date >= %s::date - 70""", (O["wMin"], O["amt"] * 1e8, D))
codes = [r["code"] for r in cur.fetchall()]
cur.execute("""select d.code, s.name, vs.sector, d.trade_date::text t, d.open::float o, d.high::float h, d.low::float l, d.close::float c, d.trade_amount::float a, coalesce(d.weight_per_share,0)::float w
  from daily_price d join stocks s using(code) left join v_stock_sector vs using(code) where d.code = any(%s) and s.security_type='STOCK' and d.trade_date >= %s::date - 120 and d.close>0 and coalesce(d.volume,0)>0 and extract(isodow from d.trade_date)<6 order by 1,4""", (codes, D))
H = defaultdict(list); NM = {}
for r in cur.fetchall(): H[r["code"]].append(r); NM[r["code"]] = (r["name"], r["sector"])
cur.execute("select score::float s, trade_date::text t from market_regime order by trade_date desc limit 1"); mr = cur.fetchone()
L = [f"# 전략 H 관찰 목록 · 일봉 {D} 기준 · 시장 점수 {mr}"]
def isB(v, i):
    x = v[i]
    if not (x["c"] > x["o"] > 0 and x["h"] > x["l"] and x["w"] >= O["wMin"] and x["a"] >= O["amt"] * 1e8): return False
    if (x["c"] / x["o"] - 1) * 100 < O["body"] or (x["c"] - x["l"]) / (x["h"] - x["l"]) * 100 < O["pos"]: return False
    pv = v[max(0, i - 20):i]
    return len(pv) >= 10 and x["a"] >= O["ax"] * sum(y["a"] for y in pv) / len(pv)
rows = []
for code, v in H.items():
    n = len(v)
    for i in range(max(0, n - O["win"]), n):
        if not isB(v, i): continue
        R = v[i]["c"]; minL = 1e18; dipped = False; dead = None
        for j in range(i + 1, n):
            x = v[j]; minL = min(minL, x["l"])
            if minL < R * (1 - O["dipMax"] / 100): dead = "너무 깊음"; break
            if x["c"] <= R * (1 - O["dip"] / 100): dipped = True
            if dipped and x["c"] > R and x["w"] >= O["w2"] and x["a"] >= O["a2"] * 1e8: dead = f"신호 {x['t']}"; break
        age = n - i; gap = (v[-1]["c"] / R - 1) * 100
        rows.append((NM[code][0], NM[code][1], v[i]["t"], round(v[i]["w"], 1), round(v[i]["a"] / 1e8), R, round((minL / R - 1) * 100, 1) if minL < 1e18 else None, round(gap, 1), age, "가짜하락 완료" if dipped else "눌림 대기", dead))
for r in sorted(rows, key=lambda z: (z[10] is not None, -z[3])):
    L.append(f"{r[0]}({r[1]}) 기준봉 {r[2]} 무게 {r[3]} · {r[4]}억 · 기준가 {r[5]:,.0f} · 최저 {r[6]}% · 어제 종가 {r[7]:+}% · {r[8]}일 · {r[9]}" + (f" · 제외({r[10]})" if r[10] else ""))
open("cuph_watch.md", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L))
