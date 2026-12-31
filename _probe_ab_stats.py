# -*- coding: utf-8 -*-
"""읽기 전용 점검(2026-12-31): 셋업 A·B 전체 종목 백테스트용 DB 규모·커버리지 확인. DB 변경 없음."""
import os, psycopg2

c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True)
cur = c.cursor()
out = []
def add(s): out.append(str(s))

add("## 테이블 규모·기간")
for t in ["daily_price", "daily_flow", "daily_metrics", "daily_program"]:
    cur.execute(f"select count(*), min(trade_date)::text, max(trade_date)::text, count(distinct code) from public.{t}")
    add(f"- {t}: rows,min,max,codes = {cur.fetchone()}")

add("\n## stocks")
cur.execute("select security_type, is_active, count(*) from stocks group by 1,2 order by 1,2")
add("security_type/is_active: " + str(cur.fetchall()))
cur.execute("select count(distinct code) from stocks where security_type='STOCK'")
add("STOCK codes: " + str(cur.fetchone()))
cur.execute("select count(distinct p.code) from daily_price p join stocks s on s.code=p.code where s.security_type='STOCK'")
add("STOCK codes in daily_price: " + str(cur.fetchone()))
cur.execute("select count(distinct m.code) from daily_metrics m join stocks s on s.code=m.code where s.security_type='STOCK'")
add("STOCK codes in daily_metrics: " + str(cur.fetchone()))
cur.execute("select count(distinct m.code) from daily_metrics m where not exists (select 1 from stocks s where s.code=m.code)")
add("metrics codes not in stocks: " + str(cur.fetchone()))
cur.execute("select count(*) from daily_price p where not exists (select 1 from stocks s where s.code=p.code)")
add("price rows code not in stocks: " + str(cur.fetchone()))

add("\n## 기간·월별 커버리지 (STOCK만)")
cur.execute("""select to_char(p.trade_date,'YYYY-MM') ym, count(*) rows, count(distinct p.code) codes
from daily_price p join stocks s on s.code=p.code and s.security_type='STOCK' group by 1 order by 1""")
for r in cur.fetchall(): add(f"price {r}")
cur.execute("""select to_char(m.trade_date,'YYYY-MM') ym, count(*) rows, count(distinct m.code) codes
from daily_metrics m join stocks s on s.code=m.code and s.security_type='STOCK' group by 1 order by 1""")
for r in cur.fetchall(): add(f"metrics {r}")
cur.execute("""select to_char(f.trade_date,'YYYY-MM') ym, count(*) rows, count(distinct f.code) codes
from daily_flow f join stocks s on s.code=f.code and s.security_type='STOCK' group by 1 order by 1""")
for r in cur.fetchall(): add(f"flow {r}")

add("\n## 거래일 수·일별 종목 수 (2026)")
cur.execute("""select trade_date, count(*) from daily_price p join stocks s on s.code=p.code and s.security_type='STOCK'
where trade_date >= '2026-01-01' group by 1 order by 1""")
days = cur.fetchall()
add(f"2026 trading days: {len(days)}; codes/day min={min(d[1] for d in days)}, max={max(d[1] for d in days)}")
add("first/last: " + str(days[:2]) + str(days[-2:]))
cur.execute("""select count(*) from daily_price where is_partial = true""")
add("is_partial price rows: " + str(cur.fetchone()))
cur.execute("""select count(*) from daily_price p join stocks s on s.code=p.code and s.security_type='STOCK' where p.is_partial = true""")
add("is_partial price rows STOCK: " + str(cur.fetchone()))
cur.execute("""select trade_date, count(*) from daily_price where is_partial = true group by 1 order by 1 desc limit 5""")
add("is_partial dates: " + str(cur.fetchall()))

add("\n## 컬럼")
for t in ["daily_price", "daily_flow", "daily_metrics", "stocks", "v_stock_sector", "record_wt_top"]:
    cur.execute("""select column_name, data_type from information_schema.columns where table_schema='public' and table_name=%s order by ordinal_position""", (t,))
    cols = cur.fetchall()
    add(f"### {t} ({len(cols)}): " + ", ".join(f"{a}:{b}" for a, b in cols))

add("\n## v_stock_sector 커버리지")
cur.execute("select count(*), count(distinct code) from v_stock_sector")
add(str(cur.fetchone()))
cur.execute("select sector, count(*) from v_stock_sector group by 1 order by 2 desc limit 25")
add(str(cur.fetchall()))
cur.execute("""select count(distinct s.code) from stocks s join v_stock_sector v on v.code=s.code where s.security_type='STOCK'""")
add("STOCK with sector: " + str(cur.fetchone()))
cur.execute("""select count(*) from stocks where security_type='STOCK' and (name like '%관리%' or name like '%스팩%' or name like '%리츠%' or name like '%인프라%')""")
add("관리/스팩/리츠/인프라 name STOCK count: " + str(cur.fetchone()))
cur.execute("""select count(*) from stocks where security_type='STOCK' and (name like '%우%' and name ~ '[0-9]우$')""")
add("우선주-ish count: " + str(cur.fetchone()))

add("\n## record_wt_top")
cur.execute("select count(*), count(distinct code), min(trade_date)::text, max(trade_date)::text from record_wt_top")
add(str(cur.fetchone()))
cur.execute("select count(*) from record_wt_top where trade_date >= '2026-07-01'")
add("H2 record rows: " + str(cur.fetchone()))

add("\n## 샘플: 최신일 기준 지표 분포")
cur.execute("""select count(*),
 count(*) filter (where amt_ratio20 >= 500) a500,
 count(*) filter (where amt_ratio20 >= 200) a200,
 count(*) filter (where weight_rank <= 5) w5,
 count(*) filter (where rs20_pctl >= 90) rs90,
 count(*) filter (where ma_aligned) aligned,
 count(*) filter (where ma_aligned and rs20_pctl >= 90 and amt_ratio20 >= 500 and weight_rank <= 5) trig
 from daily_metrics where trade_date = (select max(trade_date) from daily_metrics)""")
add(str(cur.fetchone()))

add("\n## 2026 전체에서 트리거 조건 일수(비공식 참고)")
cur.execute("""select count(*), count(distinct code) from daily_metrics
 where amt_ratio20 >= 500 and weight_rank <= 5 and rs20_pctl >= 90 and ma_aligned = true""")
add("A trigger-ish rows/codes: " + str(cur.fetchone()))
cur.execute("""select count(*), count(distinct code) from daily_metrics
 where amt_ratio20 >= 200 and weight_rank <= 5""")
add("B-ish rows/codes: " + str(cur.fetchone()))

open("_probe_ab_stats.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
