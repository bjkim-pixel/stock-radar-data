# -*- coding: utf-8 -*-
"""임시 점검: 테슬라 옵티머스 밸류체인 9종목(미국 ADI + 중국 A주 8) 등록 전 중복·형식 확인 (검증 후 삭제)"""
import os, psycopg2
OUT = []
def log(s=""):
    print(s, flush=True); OUT.append(str(s))

conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()

cur.execute("select column_name from information_schema.columns where table_schema='public' and table_name='us_top_asia' order by ordinal_position")
log("## us_top_asia columns: " + ", ".join(r[0] for r in cur.fetchall()))
cur.execute("select column_name from information_schema.columns where table_schema='public' and table_name='us_master' order by ordinal_position")
log("## us_master columns: " + ", ".join(r[0] for r in cur.fetchall()))

cur.execute("select excd, count(*), min(rnk), max(rnk) from us_top_asia group by 1 order by 1")
log("## us_top_asia by excd: " + str(cur.fetchall()))
cur.execute("select count(*) from us_top_asia"); log("## us_top_asia total: " + str(cur.fetchone()))
cur.execute("select kis_excd, count(*) from us_master group by 1 order by 1")
log("## us_master by excd: " + str(cur.fetchall()))

# ---------- 미국 ADI ----------
log("\n=== ADI (미국) ===")
cur.execute("select code, kis_excd, kis_sym, name_en, name_ko FROM us_master WHERE upper(kis_sym)='ADI' OR upper(code) LIKE 'ADI%' OR upper(code) IN ('ADI','ADI.US') ORDER BY code")
rows = cur.fetchall(); log(f"## us_master ADI matches ({len(rows)}):")
for r in rows: log("  " + str(r))
cur.execute("select code, excd, sym, rnk, name_ko, updated_at from us_top_asia where upper(sym)='ADI' OR upper(code) LIKE 'ADI%'")
rows = cur.fetchall(); log(f"## us_top_asia ADI matches ({len(rows)}):")
for r in rows: log("  " + str(r))
cur.execute("select code, count(*), min(trade_date), max(trade_date) from us_daily where upper(code) LIKE 'ADI%' group by 1")
log("## us_daily ADI*: " + str(cur.fetchall()))
cur.execute("""select code, kis_excd, kis_sym, name_en, name_ko, sector, last, mkt_cap from us_master
  where name_en ilike '%Analog Devices%' or name_ko ilike '%아날로그%' or name_ko ilike '%애널로그%' order by code""")
rows = cur.fetchall(); log(f"## us_master name search Analog Devices ({len(rows)}):")
for r in rows: log("  " + str(r))

# ---------- 중국 A주 8 + 홍콩 중복상장 2 ----------
CN = [("SH", "688017", "리더드라이브"), ("SZ", "002050", "산화지공"), ("SH", "603728", "밍즈전기"), ("SH", "603667", "오주신춘"),
      ("SH", "600699", "조이슨일렉트로닉스"), ("SH", "601689", "퉈푸그룹"), ("SZ", "003021", "자오웨이기전"), ("SH", "603662", "커리센싱")]
EX = {"SH": "SHS", "SZ": "SZS"}
SFX = {"SH": ".SS", "SZ": ".SZ"}
log("\n=== 중국 A주 8종목 ===")
for mk, sym, nm in CN:
    e = EX[mk]; code = sym + SFX[mk]
    cur.execute("select code, kis_excd, kis_sym, name_en, name_ko, is_etf, ccy, sector, last, mkt_cap, krw_rate, listed_shares, updated_at from us_master WHERE kis_excd=%s AND kis_sym=%s", (e, sym))
    rows = cur.fetchall(); log(f"## us_master {e} {sym} ({len(rows)}):")
    for r in rows: log("  " + str(r))
    # 다른 접미사/거래소 변형
    cur.execute("select code, kis_excd, kis_sym, name_en, name_ko from us_master WHERE kis_sym=%s OR code LIKE %s ORDER BY kis_excd, code", (sym, sym + ".%"))
    rows = cur.fetchall(); log(f"   variants kis_sym/code {sym}* ({len(rows)}): " + str(rows))
    cur.execute("select code, excd, sym, rnk, name_ko, updated_at from us_top_asia where code=%s OR sym=%s OR sym=%s", (code, sym, sym.lstrip("0")))
    rows = cur.fetchall(); log(f"   us_top_asia match ({len(rows)}): " + str(rows))
    cur.execute("select code, count(*), min(trade_date), max(trade_date) from us_daily where code LIKE %s OR code LIKE %s GROUP BY 1", (sym + ".%", sym + "%"))
    log(f"   us_daily {sym}*: " + str(cur.fetchall()))

log("\n=== 홍콩 중복상장 02050 / 02692 ===")
for hk in ("02050", "02692"):
    cur.execute("select code, kis_excd, kis_sym, name_en, name_ko, last, mkt_cap from us_master WHERE kis_excd='HKS' AND (kis_sym=%s OR kis_sym=%s)", (hk, hk.lstrip("0")))
    rows = cur.fetchall(); log(f"## us_master HKS {hk} ({len(rows)}): " + str(rows))
    cur.execute("select code, excd, sym, rnk, name_ko from us_top_asia where code LIKE %s OR sym=%s", (hk.lstrip("0") + ".%", hk))
    log(f"   us_top_asia {hk}: " + str(cur.fetchall()))
    cur.execute("select code, count(*) from us_daily where code LIKE %s GROUP BY 1", (hk.lstrip("0") + ".%",))
    log(f"   us_daily {hk}*: " + str(cur.fetchall()))

# ---------- 이름 기반 검색 ----------
log("\n=== us_master 이름 검색 (중국 8개사 관련) ===")
kws_ko = ['%리더드라이브%', '%녹적%', '%산화%', '%삼화%', '%밍즈%', '%명지%', '%오주%', '%조이슨%', '%균승%', '%퉈푸%', '%탁보%', '%자오웨이%', '%조위%', '%커리%', '%가리%']
kws_en = ['%Leaderdrive%', '%Sanhua%', '%Moons%', '%XCC%', '%Joyson%', '%Tuopu%', '%Zhaowei%', '%Keli%', '%Seenpin%']
cur.execute("select code, kis_excd, kis_sym, name_en, name_ko, sector, last, mkt_cap from us_master where name_ko ilike any(%s) or name_en ilike any(%s) order by kis_excd, code", (kws_ko, kws_en))
rows = cur.fetchall(); log(f"## us_master name search ({len(rows)}):")
for r in rows: log("  " + str(r))

# ---------- us_top_asia / us_master 아시아 누락 현황 ----------
cur.execute("select code, kis_excd, kis_sym, name_en, name_ko from us_master where kis_excd in ('SHS','SZS') and code not in (select code from us_top_asia) order by kis_excd, code")
rows = cur.fetchall(); log(f"\n## us_master SHS/SZS not in us_top_asia ({len(rows)}):")
for r in rows: log("  " + str(r))
cur.execute("select excd, count(*) from us_top_asia where excd in ('SHS','SZS') group by 1 order by 1")
log("## us_top_asia SHS/SZS: " + str(cur.fetchall()))

# ---------- 파일 현황 ----------
base = os.path.dirname(os.path.abspath(__file__))
for fn in ("us.txt", "cn.txt", "hk.txt"):
    p = os.path.join(base, "asia_lists", fn)
    lines = []
    for ln in open(p, encoding="utf-8"):
        s = ln.strip()
        if not s or s.startswith("#"): continue
        lines.append(s)
    log(f"\n## asia_lists/{fn}: entries {len(lines)} · last 3: " + str(lines[-3:]))
    hits = [l for l in lines if any(k in l for k in ("ADI", "688017", "002050", "603728", "603667", "600699", "601689", "003021", "603662", "02050", "02692"))]
    log(f"   target hits: {hits}")
    # 코드 중복 검사
    from collections import Counter
    c = Counter(l.split()[0] + " " + l.split()[1] if fn in ("us.txt", "cn.txt") else l.split()[0] for l in lines)
    dup = {k: v for k, v in c.items() if v > 1}
    log(f"   code dups: {dup}")

open("optimus_dup.md", "w", encoding="utf-8").write("\n".join(OUT))
