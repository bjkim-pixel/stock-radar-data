"""주도주 상황판 바탕 자료(2026-12-22) → lead_board 1행.
순위 계산은 화면(web/index.html 의 lbCalc)이 한다: 내 테마를 고치거나 장중 시세가 들어오면 그 자리에서 다시 계산하기 위해서.
여기서는 종목별 최근 60거래일 수정 종가(무상증자·분할은 등락률로 이어 붙임), 20일 평균 거래대금·거래 비중, 5·20일 수급만 담는다.
"""
import json, os, sys
import numpy as np, pandas as pd

N = 60

def build(P, F, names, sec, days):
    """P: 종가·등락률·거래대금·시총 표(날짜×종목), F: 외국인·기관 순매수(원). 화면용 묶음을 돌려준다"""
    c, chg, amt = P["c"], P["chg"], P["amt"]
    tot = amt.sum(axis=1)
    share = amt.div(tot, axis=0) * 100
    st = {}
    for s in c.columns:
        v = c[s].values; g = chg[s].values; adj = [None] * len(v)
        ok = [i for i in range(len(v)) if np.isfinite(v[i]) and v[i] > 0]
        if not ok or ok[-1] != len(v) - 1: continue                       # 마지막 날 시세가 없으면(거래정지 등) 뺌
        k = 1.0; prev = None
        for i in reversed(ok):
            if prev is not None:
                r = v[prev] / v[i] - 1; q = g[prev] / 100 if np.isfinite(g[prev]) else r
                if prev == i + 1 and abs(r - q) > 0.004: k *= v[prev] / (1 + q) / v[i]      # 권리락: 실제 등락률에 맞게 과거 가격을 고침
            adj[i] = v[i] * k; prev = i
        a20 = amt[s].tail(20)
        f = lambda col, n: int(round(np.nansum(F[col][s].tail(n)) / 1e8)) if s in F[col] else None
        st[s] = [names.get(s, s), sec.get(s, "-"), [None if x is None else (round(x) if x >= 1000 else round(x, 1)) for x in adj],
                 round(float(a20.mean()) / 1e8, 1) if a20.notna().sum() >= 20 else None, round(float(share[s].tail(20).fillna(0).mean()), 5),
                 f("f", 5), f("i", 5), f("f", 20), f("i", 20), int(round(P["cap"][s].iloc[-1] / 1e8)) if np.isfinite(P["cap"][s].iloc[-1]) else None,
                 round(float(amt[s].iloc[-1]) / 1e8, 1) if np.isfinite(amt[s].iloc[-1]) else None]
    return dict(d=str(days[-1]), days=[str(x) for x in days], st=st)

# 2026-12-23: Supabase 전송량 절감 — 저장본(px_cache)으로 바뀐 날짜만 받고 원래 조건(days)으로 거름. 결과 줄은 원래 조회와 같음.
BD_SQL = """select p.code, p.trade_date, p.close, p.change_pct, p.trade_amount, p.market_cap, f.foreign_net, f.inst_net
                   from daily_price p join stocks s on s.code=p.code and s.security_type='STOCK'
                   left join daily_flow f on f.code=p.code and f.trade_date=p.trade_date where {w}"""

def px_rows(cur, days):
    if os.environ.get("PX_CACHE", "1") != "0":          # days 는 모두 current_date - 130 안(위 조회 조건)
        from px_cache import fetch_rows
        keep = set(days)
        _, rows = fetch_rows(cur, "lead_board_px", BD_SQL.format(w="p.trade_date > current_date - 130"))
        return [r for r in rows if r[1] in keep]
    cur.execute(BD_SQL.format(w="p.trade_date = any(%s)"), (days,))
    return cur.fetchall()

def main():
    import psycopg2
    con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(); cur.execute("set statement_timeout='120s'")
    cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "429_lead_board.sql"), encoding="utf-8").read())
    # 종가가 확정된 날만(장중 잠정 제외)
    cur.execute("""select trade_date from daily_price where trade_date > current_date - 130 and extract(isodow from trade_date) < 6
                   group by 1 having count(*) filter (where close > 0) > 300 and not bool_or(coalesce(is_partial,false)) order by 1 desc limit %s""", (N,))
    days = sorted(r[0] for r in cur.fetchall())
    if len(days) < 45: sys.exit(f"거래일이 부족합니다: {len(days)}")
    D = pd.DataFrame(px_rows(cur, days), columns="code d c chg amt cap f i".split())
    for k in D.columns[2:]: D[k] = pd.to_numeric(D[k])
    T = {k: D.pivot_table(index="d", columns="code", values=k, dropna=False).reindex(days) for k in D.columns[2:]}
    from px_cache import fetch_static
    _, R = fetch_static(cur, "lead_board_stocks", "select s.code, s.name, coalesce(o.sector_override, s.sector_krx) from stocks s left join sector_override o using(code) where s.security_type='STOCK'")
    pl = build(T, {"f": T["f"], "i": T["i"]}, {a: b for a, b, _ in R}, {a: s or "-" for a, _, s in R}, days)
    cur.execute("select payload from my_themes where id='all'"); r = cur.fetchone()
    pl["themes"] = [dict(name=t.get("name"), codes=t.get("codes") or []) for t in ((r[0] or {}).get("themes") or [])] if r else []
    js = json.dumps(pl, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    cur.execute("insert into lead_board(id,d,payload,updated_at) values (1,%s,%s,now()) on conflict (id) do update set d=excluded.d, payload=excluded.payload, updated_at=now()", (days[-1], js))
    con.commit()
    msg = f"상황판 바탕 {days[-1]} · 종목 {len(pl['st'])} · 내 테마 {len(pl['themes'])} · {len(js)//1024}KB"
    print(msg); open("lead_board_report.md", "w", encoding="utf-8").write(msg + "\n")

if __name__ == "__main__":
    main()
