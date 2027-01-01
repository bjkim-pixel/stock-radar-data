# -*- coding: utf-8 -*-
"""일회성(2027-01-01): 아이씨티케이(456010) 업종 반도체 -> 보안 보정 + 전후 상태 기록. 실행 뒤 repo에서 제거."""
import os, psycopg2

CODE = "456010"
NEW = "보안"
OLD_EXPECT = "반도체"
REASON = "사용자 지시(아이티씨케이=아이씨티케이 확인), 반도체 -> 보안 보정 2027-01-01"

c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
cur = c.cursor()
out = []


def P(*a):
    out.append(" ".join("" if x is None else str(x) for x in a))


def fmt(row):
    return " | ".join("" if x is None else str(x) for x in row)


# 0) 업종 이름 존재 확인
cur.execute("select distinct sector from v_stock_sector where sector is not null order by 1")
sectors = [r[0] for r in cur.fetchall()]
if NEW not in sectors:
    raise SystemExit(f"없는 업종 이름: {NEW}; 기존 업종: {sectors}")
P("기존 업종(%d개): %s" % (len(sectors), ", ".join(str(s) for s in sectors)))

# 1) 변경 전 상태
cur.execute("""
select s.code, s.name, s.market, s.security_type, s.is_active, s.listed_shares, s.sector_krx,
       so.sector_override, so.note, v.sector
from stocks s
left join sector_override so on so.code = s.code
left join v_stock_sector v on v.code = s.code
where s.code = %s
""", (CODE,))
r = cur.fetchone()
if not r:
    raise SystemExit(f"종목 없음: {CODE}")
P("\n## 변경 전 (stocks / sector_override / v_stock_sector)")
P("code | name | market | security_type | is_active | listed_shares | sector_krx | sector_override | note | v.sector")
P(fmt(r))
name, old_krx, old_ov, old_note, old_vs = r[1], r[6], r[7], r[8], r[9]

# 1-1) 데이터 보유 상태
cur.execute("select count(*), min(trade_date), max(trade_date) from daily_price where code = %s", (CODE,))
P(f"\ndaily_price: count | min | max = {fmt(cur.fetchone())}")
cur.execute("select count(*), min(trade_date), max(trade_date) from daily_metrics where code = %s", (CODE,))
P(f"daily_metrics: count | min | max = {fmt(cur.fetchone())}")
cur.execute("select count(*), max(updated_at) from stock_overview where code = %s", (CODE,))
P(f"stock_overview: count | max(updated_at) = {fmt(cur.fetchone())}")
cur.execute("select trade_date, close, change_pct, trade_amount from daily_price where code = %s order by trade_date desc limit 3", (CODE,))
P("daily_price 최근 3행 (trade_date | close | change_pct | trade_amount):")
for row in cur.fetchall():
    P(" - " + fmt(row))

cur.execute("select count(*) from sector_override")
n_ov_before = cur.fetchone()[0]
P(f"\nsector_override 총 행수(전): {n_ov_before}")

cur.execute("""select trade_date, sector, market, stock_count, avg_change_pct, total_amount from sector_daily
               where trade_date = '2026-12-30' and sector in ('반도체', '보안')
               order by sector, market""")
P("\n변경 전 sector_daily 2026-12-30 (반도체 / 보안):")
for row in cur.fetchall():
    P(" - " + fmt(row))

cur.execute("select trade_date, sector, market, stock_count from sector_daily where trade_date = '2026-12-30' order by stock_count desc, sector")
P("\n변경 전 sector_daily 2026-12-30 전체 (참고):")
for row in cur.fetchall():
    P(" - " + fmt(row))

for sec in (OLD_EXPECT, NEW):
    cur.execute("""select count(*) from stocks s join v_stock_sector v on v.code = s.code
                   where s.security_type = 'STOCK' and s.is_active and v.sector = %s""", (sec,))
    P(f"v_stock_sector '{sec}' STOCK(활성) 종목수(전): {cur.fetchone()[0]}")
    cur.execute("""select string_agg(s.name || '(' || s.code || ')', ',' order by s.name)
                   from stocks s join v_stock_sector v on v.code = s.code
                   where s.security_type = 'STOCK' and s.is_active and v.sector = %s""", (sec,))
    P(f"  '{sec}' 구성(전): {cur.fetchone()[0]}")

# 2) 안전 가드: 현재 업종이 반도체인지 확인 (다르면 중단)
if old_vs != OLD_EXPECT:
    raise SystemExit(f"변경 전 업종이 '{OLD_EXPECT}'가 아니라 '{old_vs}' — 중단")
if old_ov is None:
    raise SystemExit("sector_override 행이 없음 — 수동 등록 필요, 중단")

# 3) UPDATE (해당 종목 1행만)
new_note = REASON
if old_note and old_note.strip() and old_note.strip() not in REASON:
    new_note = f"{REASON} (이전 메모: {old_note.strip()})"
cur.execute("""update sector_override set sector_override = %s, note = %s where code = %s""",
            (NEW, new_note, CODE))
P(f"\nUPDATE sector_override SET sector_override='{NEW}', note='{new_note}' WHERE code='{CODE}' -> rowcount {cur.rowcount}")
if cur.rowcount != 1:
    c.rollback()
    raise SystemExit("예상과 다른 rowcount — 롤백")
cur.execute("select count(*) from sector_override")
n_ov_after = cur.fetchone()[0]
if n_ov_after != n_ov_before:
    c.rollback()
    raise SystemExit("sector_override 총 행수가 변함 — 롤백")
c.commit()
P("commit 완료")

# 4) 변경 후 상태
cur.execute("""
select s.code, s.name, s.market, s.security_type, s.is_active, s.listed_shares, s.sector_krx,
       so.sector_override, so.note, v.sector
from stocks s
left join sector_override so on so.code = s.code
left join v_stock_sector v on v.code = s.code
where s.code = %s
""", (CODE,))
r2 = cur.fetchone()
P("\n## 변경 후 (stocks / sector_override / v_stock_sector)")
P("code | name | market | security_type | is_active | listed_shares | sector_krx | sector_override | note | v.sector")
P(fmt(r2))
P(f"sector_override 총 행수(후): {n_ov_after}")

for sec in (OLD_EXPECT, NEW):
    cur.execute("""select count(*) from stocks s join v_stock_sector v on v.code = s.code
                   where s.security_type = 'STOCK' and s.is_active and v.sector = %s""", (sec,))
    P(f"v_stock_sector '{sec}' STOCK(활성) 종목수(후): {cur.fetchone()[0]}")
    cur.execute("""select string_agg(s.name || '(' || s.code || ')', ',' order by s.name)
                   from stocks s join v_stock_sector v on v.code = s.code
                   where s.security_type = 'STOCK' and s.is_active and v.sector = %s""", (sec,))
    P(f"  '{sec}' 구성(후): {cur.fetchone()[0]}")

# 5) 다른 행 변경 여부 확인 (참고: 반도체/보안 override 목록)
cur.execute("select code, sector_override, note from sector_override where sector_override in ('반도체','보안') order by sector_override, code")
P("\nsector_override 반도체·보안 목록(후):")
for row in cur.fetchall():
    P(" - " + fmt(row))

report = "\n".join(out)
print(report)
with open("_probe_456010_sector_fix.md", "w", encoding="utf-8") as f:
    f.write(report + "\n")
