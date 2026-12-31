# -*- coding: utf-8 -*-
"""일회성(2026-12-31): 미분류 9종목 sector_override 등록 + 검증. 등록 뒤 repo에서 제거."""
import os, psycopg2

TAG = "미분류 정리 2026-12-31"
MAP = [
    ("052400", "IT/플랫폼", "스마트카드 61%·결제(지역화폐) 플랫폼 26% — 결제 플랫폼/소프트웨어"),
    ("294570", "IT/플랫폼", "금융 데이터·결제 API 중개 플랫폼(데이터 49%·페이먼트 51%)"),
    ("0039P0", "엔터·미디어", "퍼포먼스 광고대행 68%·AI 마케팅 솔루션 9%·브랜드빌드업 23% — 광고대행(이노션과 같은 분류)"),
    ("456010", "반도체", "PUF 기반 보안칩·보안 SoC 팹리스(보안칩 24%·개발용역 75%)"),
    ("123890", "금융", "부동산신탁 전업(신탁 71%·캐피탈 28%), 금융위 신탁업 인가 금융회사"),
    ("090350", "화학/소재", "도료(건축·공업·자동차보수용 페인트) 제조"),
    ("122900", "소비재", "산업재 B2B 유통(MRO 71%)·의약품 도매 26% — 유통/도매"),
    ("002460", "건설", "종합건설(분양 49%·건축 34%·토목 8%), 시공능력 47위"),
    ("060980", "지주사", "HL그룹 지주회사(에이치엘만도·에이치엘디앤아이한라 등 자회사)"),
]

c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
cur = c.cursor()
out = []
def P(*a):
    out.append(" ".join("" if x is None else str(x) for x in a))

cur.execute("select distinct sector from v_stock_sector where sector is not null")
sectors = {r[0] for r in cur.fetchall()}
cur.execute("""select column_name from information_schema.table_constraints tc
join information_schema.key_column_usage k using (constraint_name)
where tc.table_name='sector_override' and tc.constraint_type='PRIMARY KEY'""")
pk = [r[0] for r in cur.fetchall()]
P("sector_override PK: " + str(pk))

ok, skip = [], []
for code, sec, note in MAP:
    if sec not in sectors:
        raise SystemExit(f"없는 업종 이름: {sec}")
    cur.execute("""select s.name, s.security_type, so.sector_override, v.sector
                   from stocks s left join sector_override so on so.code=s.code
                   left join v_stock_sector v on v.code=s.code where s.code=%s""", (code,))
    row = cur.fetchone()
    if not row:
        raise SystemExit(f"종목 없음: {code}")
    name, stype, ov, vs = row
    if stype != "STOCK":
        raise SystemExit(f"STOCK 아님: {code} {name} {stype}")
    if ov is not None or vs is not None:
        skip.append((code, name, ov, vs))
        P(f"- 건너뜀(이미 분류): {name}({code}) override={ov} 화면={vs}")
        continue
    cur.execute("""insert into sector_override (code, sector_override, note) values (%s,%s,%s)
                   on conflict (code) do update set sector_override=excluded.sector_override, note=excluded.note""",
                (code, sec, f"{TAG}: {note}"))
    ok.append((code, name, sec))

c.commit()
P(f"\n등록 {len(ok)}건 / 건너뜀 {len(skip)}건")
for code, name, sec in ok:
    P(f"- {name}({code}) → {sec}")

P("\n## 등록 후 검증 (9종목)")
cur.execute("""
select s.code, s.name, coalesce(so.sector_override,'-'), coalesce(v.sector,'(NULL)'), so.note
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.code = any(%s) order by array_position(%s::text[], s.code)
""", ([m[0] for m in MAP], [m[0] for m in MAP]))
rows = cur.fetchall()
for r in rows:
    P("- " + " | ".join(str(x) for x in r))
P("채워진 수: %d/9" % sum(1 for r in rows if r[3] != "(NULL)"))

cur.execute("""select count(*) from stocks s left join v_stock_sector v on v.code=s.code where s.security_type='STOCK' and v.sector is null""")
P("\n전체 미분류(STOCK): " + str(cur.fetchone()[0]))
cur.execute("""select count(*) from stocks s left join v_stock_sector v on v.code=s.code where s.security_type='STOCK' and v.sector is null and s.code <> all(%s)""", ([m[0] for m in MAP],))
P("9종목 외 미분류(STOCK): " + str(cur.fetchone()[0]))

P("\n## 업종별 종목수(v_stock_sector) 상위")
cur.execute("""select coalesce(v.sector,'(미분류)') sec, count(*) from stocks s left join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' group by 1 order by 2 desc, 1""")
for a, b in cur.fetchall():
    P(f"- {a}: {b}")

cur.execute("select count(*) from sector_override")
P("\nsector_override 총 행수: " + str(cur.fetchone()[0]))

open("_probe_sector9_write.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
