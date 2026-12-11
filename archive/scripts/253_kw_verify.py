# -*- coding: utf-8 -*-
"""매집 종목: DB 의 보유계좌수로 계산한 6월·8월 비율이 사용자 CSV 의 6월·8월 열과 맞는지 검증(읽기 전용)."""
import os, csv, re, psycopg2
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O = ["# 매집 비율 검증\n"]
d = list(csv.reader(open("data/_acc_check.csv", encoding="utf-8").read().splitlines()))
c.execute("select code,snap_date,accounts from kiwoom_accounts"); S = {}
for code, dd, a in c.fetchall(): S.setdefault(code, {})[str(dd)] = a
dates = sorted({k for v in S.values() for k in v}); last = dates[-1]
d6 = next(x for x in dates if x[5:7] == "06"); d8 = next(x for x in dates if x[5:7] == "08")
O.append(f"- 최근 {last} · 6월 기준일 {d6} · 8월 기준일 {d8} · 종목 {len(S)}개 · 행 {sum(len(v) for v in S.values())}")
ok6 = bad6 = ok8 = bad8 = 0; ex = []
for r in d[2:]:
    code = r[0].lstrip("'").zfill(6); s = S.get(code, {}); cur = s.get(last)
    def pct(t): return int(t.replace("%", "")) if re.fullmatch(r"\s*\d+%\s*", t or "") else None
    for k, base, nm in ((2, d6, "6"), (3, d8, "8")):
        want = pct(r[k]); 
        if want is None or not cur or not s.get(base): continue
        got = round(cur / s[base] * 100)
        if abs(got - want) <= 1: (ok6 if nm == "6" else ok8).__class__
        if abs(got - want) <= 1:
            if nm == "6": ok6 += 1
            else: ok8 += 1
        else:
            if nm == "6": bad6 += 1
            else: bad8 += 1
            if len(ex) < 8: ex.append((code, r[1], nm, want, got, cur, s[base]))
O.append(f"- 6월 비율: 일치 {ok6} / 불일치 {bad6} · 8월 비율: 일치 {ok8} / 불일치 {bad8} (±1%p 허용)")
for e in ex: O.append(f"  - 불일치 {e}")
c.execute("select count(distinct code) from kiwoom_accounts where market is null"); O.append(f"- 시장구분 비어 있는 종목 {c.fetchone()[0]}개")
c.execute("select market,count(distinct code) from kiwoom_accounts group by 1"); O.append(f"- 시장별 {c.fetchall()}")
open("kw_verify.md", "w", encoding="utf-8").write("\n".join(O)); print("\n".join(O))
