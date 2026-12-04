# -*- coding: utf-8 -*-
"""주도주 진단 + 주도주 추세 매매 일봉 백테스트(읽기 전용, 2026-12-04).
① 최근 5거래일 자동매매(가상) 매수 종목의 그날 거래대금 순위·시총 vs 거래대금 상위 10 종목의 주간 수익률, 상위 종목이 왜 탈락했는지(auto_diag)
② 백테스트: 전일 거래대금 상위 N(DB 종목) 중 추세(종가>20일선>60일선, 52주 최고종가 −10% 이내) → 당일 시가 매수. 청산 3안 비교."""
import os, sys, json, collections, psycopg2, psycopg2.extras
REPORT = "leader.md"; L = []
def log(m=""): print(m, flush=True); L.append(str(m))
def main():
    con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor); cur.execute("set statement_timeout='300s'")
    cur.execute("select distinct trade_date from daily_price where trade_date <= current_date order by 1 desc limit 6"); ds = [r["trade_date"] for r in cur.fetchall()][::-1]
    d0, days = ds[0], ds[1:]
    log(f"## ① 최근 5거래일 {days[0]} ~ {days[-1]}")
    cur.execute("""select p.code, s.name, p.close::float c0 from daily_price p join stocks s on s.code=p.code where p.trade_date=%s and s.security_type='STOCK'""", (d0,)); base = {r["code"]: r for r in cur.fetchall()}
    cur.execute("""select p.code, p.close::float c from daily_price p where p.trade_date=%s""", (days[-1],)); last = {r["code"]: r["c"] for r in cur.fetchall()}
    wk = {c: (last[c] / b["c0"] - 1) * 100 for c, b in base.items() if c in last and b["c0"]}
    rank = {}
    for d in days:
        cur.execute("""select p.code, p.trade_amount::float a, p.market_cap::float mc from daily_price p join stocks s on s.code=p.code where p.trade_date=%s and s.security_type='STOCK' order by p.trade_amount desc nulls last""", (d,))
        rank[d] = {r["code"]: (i + 1, r["a"], r["mc"]) for i, r in enumerate(cur.fetchall())}
    top = sorted(wk.items(), key=lambda x: -x[1])[:10]
    log("- 주간 상승 상위 10: " + " · ".join(f"{base[c]['name']} {v:+.1f}%" for c, v in top))
    amt5 = collections.Counter()
    for d in days:
        for c, (rk, a, mc) in rank[d].items(): amt5[c] += a or 0
    lead = [c for c, _ in amt5.most_common(10)]
    log("- 5일 거래대금 상위 10(=주도주 후보): " + " · ".join(f"{base[c]['name']} {wk.get(c, 0):+.1f}%" for c in lead if c in base))
    cur.execute("select id, name from auto_strategies"); sn = {r["id"]: r["name"] for r in cur.fetchall()}
    cur.execute("select trade_date, strategy_id, payload from auto_runs where trade_date = any(%s)", (days,))
    buys = []
    for r in cur.fetchall():
        p = r["payload"] or {}
        for code, o in (p.get("orders") or {}).items():
            if o and (o.get("st") in ("filled", "partial") or (o.get("filled") or 0) > 0):
                rk = rank.get(r["trade_date"], {}).get(code, (None, 0, 0))
                buys.append((r["trade_date"], sn.get(r["strategy_id"], r["strategy_id"]), base.get(code, {}).get("name", code), rk[0], (rk[2] or 0) / 1e8, wk.get(code)))
    log(f"- 우리 매수 {len(buys)}건 · 거래대금 순위 중앙값 {sorted(b[3] or 999 for b in buys)[len(buys)//2] if buys else '–'}위 · 상위 10위 안 {sum(1 for b in buys if b[3] and b[3] <= 10)}건 · 상위 30위 안 {sum(1 for b in buys if b[3] and b[3] <= 30)}건")
    for b in sorted(buys): log(f"  - {b[0]} {b[1]} {b[2]} 거래대금 {b[3]}위 · 시총 {b[4]:,.0f}억 · 주간 {'' if b[5] is None else f'{b[5]:+.1f}%'}")
    cur.execute("select strategy_id, code, stage, fails from auto_diag where trade_date = any(%s) and code = any(%s)", (days, lead))
    why = collections.defaultdict(collections.Counter)
    for r in cur.fetchall():
        for f in (r["fails"] or [])[:2]: why[sn.get(r["strategy_id"], r["strategy_id"])][str(f).split("(")[0].split(" ")[0]] += 1
    log("- 주도주 후보 10종목이 전략별로 걸린 조건(장중 진단, 상위 3개):")
    for s, c in why.items(): log(f"  - {s}: " + ", ".join(f"{k} {v}" for k, v in c.most_common(3)))

    # ② 백테스트
    cur.execute("""select p.code, p.trade_date, p.open::float o, p.high::float h, p.low::float l, p.close::float c, p.trade_amount::float a from daily_price p join stocks s on s.code=p.code
                   where s.security_type='STOCK' and p.close>0 and p.open>0 order by p.code, p.trade_date""")
    by = collections.defaultdict(list)
    for r in cur.fetchall(): by[r["code"]].append(r)
    feat = collections.defaultdict(list)   # date -> (amt, code, i)  : i = 신호일(전일) 인덱스
    for code, R in by.items():
        cl = [x["c"] for x in R]
        for i in range(60, len(R) - 1):
            ma20 = sum(cl[i-19:i+1]) / 20; ma60 = sum(cl[i-59:i+1]) / 60; ma20p = sum(cl[i-24:i-4]) / 20
            H = max(cl[max(0, i-249):i+1])
            if cl[i] > ma20 > ma60 and ma20 > ma20p and cl[i] >= H * 0.90:
                feat[R[i+1]["trade_date"]].append((R[i]["a"], code, i))
    amt_rank = collections.defaultdict(dict)
    dd = collections.defaultdict(list)
    for code, R in by.items():
        for i, x in enumerate(R): dd[x["trade_date"]].append((x["a"] or 0, code))
    for d, arr in dd.items():
        for k, (a, c) in enumerate(sorted(arr, reverse=True)): amt_rank[d][c] = k + 1
    def sim(R, i, mode):
        e = R[i]["o"]; stop = e * 0.93 if mode != "fix" else e * 0.95; left = 1.0; pnl = 0.0; peak = e
        cl = [x["c"] for x in R]
        for k in range(i, len(R)):
            o, h, l, c = R[k]["o"], R[k]["h"], R[k]["l"], R[k]["c"]
            if k > i and o <= stop: return pnl + left * (o / e - 1) * 100, k - i
            if l <= stop: return pnl + left * (stop / e - 1) * 100, k - i
            if mode == "fix":
                if left == 1 and h >= e * 1.15: pnl += 7.5; left = .5; stop = e
                if left == .5 and h >= e * 1.30: return pnl + 15, k - i
            else:
                peak = max(peak, h)
                if mode == "trail": stop = max(stop, peak * 0.88)          # 고점 대비 −12% 추적
                if mode == "ma10" and k >= 10 and c < sum(cl[k-9:k+1]) / 10 and k + 1 < len(R): return pnl + left * (R[k+1]["o"] / e - 1) * 100, k + 1 - i
        return pnl + left * (R[-1]["c"] / e - 1) * 100, len(R) - 1 - i
    log("\n## ② 주도주 추세 매매 백테스트 (전일 거래대금 상위 N · 종가>20일선>60일선 · 20일선 상승 · 52주 최고종가 −10% 이내 → 다음날 시가 매수, 하루 최대 3종목, 비용 0.3%)")
    for topN in (10, 20):
        for mode, lab in (("fix", "−5% 손절 · +15/+30% 2분할"), ("trail", "−7% 손절 → 고점 대비 −12% 추적"), ("ma10", "−7% 손절 · 종가 10일선 이탈 시 다음날 시가")):
            res = []; held = {}
            for d in sorted(feat):
                c = [x for x in sorted(feat[d], reverse=True) if amt_rank[by[x[1]][x[2]]["trade_date"]].get(x[1], 999) <= topN]
                n = 0
                for a, code, i in c:
                    if held.get(code, 0) > i: continue
                    r, hd = sim(by[code], i + 1, mode); res.append((d, r - 0.3, hd)); held[code] = i + 1 + hd; n += 1
                    if n >= 3: break
            if not res: continue
            w = [x for x in res if x[1] > 0]; s = sum(x[1] for x in res); mid = len(res) // 2
            h1 = sum(x[1] for x in res[:mid]) / max(1, mid); h2 = sum(x[1] for x in res[mid:]) / max(1, len(res) - mid)
            log(f"- 상위 {topN} · {lab}: {len(res)}건 · 승률 {len(w)/len(res)*100:.0f}% · 평균 {s/len(res):+.2f}% · 평균보유 {sum(x[2] for x in res)/len(res):.1f}일 · 전반 {h1:+.2f}% / 후반 {h2:+.2f}%")
            mon = collections.defaultdict(list)
            for x in res: mon[str(x[0])[:7]].append(x[1])
            log("    월별 합: " + " · ".join(f"{m[2:]} {sum(v):+.0f}%({len(v)})" for m, v in sorted(mon.items())))
if __name__ == "__main__":
    try: main()
    finally: open(REPORT, "w", encoding="utf-8").write("\n".join(L))
