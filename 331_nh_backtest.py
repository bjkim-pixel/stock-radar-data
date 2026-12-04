# -*- coding: utf-8 -*-
"""52주 신고가 돌파 매매 일봉 백테스트(읽기 전용, 2026-12-04 기획 검증).
대상: DB 종목(STOCK) 중 전일 종가 기준 52주 최고종가(H, 그 전날까지 최대 250거래일) 대비 −15% 이내 또는 전일 신고가.
 · 돌파형: 전일 종가 < H → 당일 고가가 H×1.005 이상이면 매수(가격 = max(시가, H×1.005)), 시가가 H×1.05 초과(이미 크게 갭)면 제외
 · 추세형: 전일 신고가(전일 종가 ≥ 그 이전 H) 이고 그 돌파폭 ≤ +10% → 당일 고가가 전일 종가×1.01 이상이면 매수(가격 = max(시가, 전일종가×1.01)), 시가 +5% 초과 갭 제외
 하루 최대 3종목(전일 거래대금 큰 순). 손절 −5%(같은 날 손절·익절 둘 다 닿으면 손절 우선), +15% 절반·+30% 나머지, 첫 익절 뒤 손절=본전. 왕복 비용 0.3%.
 일봉이라 체결강도·30분 단위 조건은 반영 못 함."""
import os, sys, collections, psycopg2
REPORT = sys.argv[sys.argv.index("--report") + 1] if "--report" in sys.argv else "nh_bt.md"
L = []
def log(m=""): print(m, flush=True); L.append(str(m))
COST = 0.3

def sim(rows, i, e, stop_pct=5, fail=False, H=None, tmax=0):
    stop = e * (1 - stop_pct / 100); t1, t2 = e * 1.15, e * 1.30; left = 1.0; pnl = 0.0
    for k in range(i, len(rows)):
        o, h, l, c = rows[k][1:5]
        if k > i and o <= stop: return pnl + left * (o / e - 1) * 100, k - i, "손절갭" if left == 1 else "본전갭"
        if (l if k > i else c) <= stop: return pnl + left * (stop / e - 1) * 100, k - i, "손절" if left == 1 else "본전"
        if left == 1 and h >= t1: pnl += 0.5 * 15; left = 0.5; stop = e
        if left == 0.5 and h >= t2: return pnl + 0.5 * 30, k - i, "익절2"
        if fail and k == i and c < H * 0.97 and k + 1 < len(rows):
            return pnl + left * (rows[k + 1][1] / e - 1) * 100, 1, "돌파실패"
        if tmax and k - i >= tmax and left == 1: return pnl + left * (c / e - 1) * 100, k - i, "시간"
    return pnl + left * (rows[-1][4] / e - 1) * 100, len(rows) - 1 - i, "보유중"

def main():
    con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(); cur.execute("set statement_timeout='300s'")
    cur.execute("""select p.code, p.trade_date, p.open, p.high, p.low, p.close, p.trade_amount from daily_price p join stocks s on s.code=p.code
                   where s.security_type='STOCK' and p.close>0 and p.open>0 order by p.code, p.trade_date""")
    by = collections.defaultdict(list)
    for r in cur.fetchall(): by[r[0]].append((r[1], float(r[2]), float(r[3]), float(r[4]), float(r[5]), float(r[6] or 0)))
    log(f"- 종목 {len(by)}개")
    cands = collections.defaultdict(list)   # date -> [(amt_prev, kind, code, i, e, H)]
    for code, rows in by.items():
        for i in range(121, len(rows)):     # 최소 120일 이력
            win = [x[4] for x in rows[max(0, i - 251):i - 1]]; H = max(win)          # 전일 이전까지의 최고종가
            pc = rows[i - 1][4]; o, h = rows[i][1], rows[i][2]
            if pc < H and pc >= H * 0.85:
                th = H * 1.005
                if h >= th and o <= H * 1.05: cands[rows[i][0]].append((rows[i - 1][5], "돌파", code, i, max(o, th), H))
            elif pc >= H and pc <= H * 1.10:
                th = pc * 1.01
                if h >= th and o <= pc * 1.05: cands[rows[i][0]].append((rows[i - 1][5], "추세", code, i, max(o, th), pc))
    cur.execute("select trade_date, index_close, index_ma20 from market_daily where market='KOSPI' and index_close is not null order by trade_date")
    km = cur.fetchall(); up = {}
    cl = [float(x[1]) for x in km]
    for j in range(21, len(km)): up[km[j][0]] = cl[j-1] > sum(cl[j-21:j-1]) / 20   # 전일 코스피 종가 > 그 20일 평균(직접 계산)
    log(f"- 시장 필터 통과일 {sum(up.values())}/{len(up)}")
    def run(label, mkt=False, **kw):
        res = []
        for d in sorted(cands):
            if mkt and not up.get(d, True): continue
            for amt, kind, code, i, e, H in sorted(cands[d], reverse=True)[:3]:
                r, n, why = sim(by[code], i, e, H=H, **kw); res.append((d, kind, r - COST, n, why))
        if not res: log(f"{label}: 없음"); return
        def st(x):
            w = [t for t in x if t[2] > 0]; s = sum(t[2] for t in x)
            return f"{len(x)}건 · 승률 {len(w)/len(x)*100:.0f}% · 평균 {s/len(x):+.2f}% · 합 {s:+.0f}% · 평균보유 {sum(t[3] for t in x)/len(x):.1f}일"
        log(f"\n### {label}\n- 전체: {st(res)}")
        for k in ("돌파", "추세"):
            x = [t for t in res if t[1] == k]
            if x: log(f"- {k}형: {st(x)}")
        mid = len(res) // 2; log(f"- 전반({res[0][0]}~): {st(res[:mid])}\n- 후반({res[mid][0]}~): {st(res[mid:])}")
        log("- 청산 사유: " + ", ".join(f"{k} {v}" for k, v in collections.Counter(t[4] for t in res).most_common()))
        mon = collections.defaultdict(list)
        for t in res: mon[str(t[0])[:7]].append(t[2])
        log("- 월별 합: " + " · ".join(f"{m[2:]} {sum(v):+.0f}%({len(v)})" for m, v in sorted(mon.items())))
    run("기본(−5% 손절 · +15/+30 2분할 · 본전 스톱)")
    run("+ 손절 −7%", stop_pct=7)
    run("+ 시장 필터(전일 코스피 20일선 위)", mkt=True)
    run("+ 시장 필터 + 돌파 실패 청산", mkt=True, fail=True)

if __name__ == "__main__":
    try: main()
    finally: open(REPORT, "w", encoding="utf-8").write("\n".join(L))
