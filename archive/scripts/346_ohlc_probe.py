# -*- coding: utf-8 -*-
"""읽기 전용: 시·고·저·종 컬럼/결측, 데이터 규모 점검. 결과: ohlc346.md"""
import os, psycopg2, psycopg2.extras
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
L = []
def P(*a): L.append(" ".join(str(x) for x in a))
def q(sql, args=None):
    try: cur.execute(sql, args); return cur.fetchall()
    except Exception as e: con.rollback(); P("  오류:", str(e)[:120]); return []
P("# 시·고·저·종 점검")
for t in ["daily_price", "us_daily", "market_daily", "etf_daily", "global_daily", "kr_etf_daily"]:
    r = q("select column_name c from information_schema.columns where table_schema='public' and table_name=%s order by ordinal_position", (t,))
    P(f"\n## {t}: ", ", ".join(x["c"] for x in r) if r else "(없음)")
r = q("select table_name t from information_schema.tables where table_schema='public' and (table_name ilike '%etf%' or table_name ilike '%daily%' or table_name ilike '%us_%') order by 1")
P("\n관련 테이블:", ", ".join(x["t"] for x in r))
P("\n## daily_price(일반 종목 STOCK·활성)")
for x in q("""select count(*) n, count(distinct d.code) codes, min(d.trade_date)::text mn, max(d.trade_date)::text mx,
  count(*) filter (where d.open is null or d.open<=0) no_open, count(*) filter (where d.high is null or d.high<=0) no_high,
  count(*) filter (where d.low is null or d.low<=0) no_low, count(*) filter (where d.close is null or d.close<=0) no_close,
  count(*) filter (where d.high<d.low) bad_hl from daily_price d join stocks s on s.code=d.code where s.is_active and s.security_type='STOCK'"""): P(dict(x))
for x in q("""select (select count(*) from daily_price d join stocks s on s.code=d.code where s.is_active and s.security_type='STOCK' and d.trade_date>=current_date-365) rows_1y,
  (select count(*) from daily_price d join stocks s on s.code=d.code where s.is_active and s.security_type='STOCK' and d.trade_date>=current_date-90) rows_3m,
  (select count(*) from stocks where is_active and security_type='STOCK') stocks"""): P(dict(x))
for x in q("select pg_size_pretty(pg_total_relation_size('daily_price')) sz"): P("daily_price 크기:", x["sz"])
for x in q("select indexname, indexdef from pg_indexes where tablename='daily_price'"): P("  인덱스:", x["indexdef"][:140])
P("\n## 최근 1년 한 종목 분량(삼성전자 005930)")
for x in q("select count(*) n, pg_size_pretty(sum(pg_column_size(d.*))) sz from daily_price d where code='005930' and trade_date>=current_date-365"): P(dict(x))
for t, cols in [("us_daily", "open,high,low,close"), ("market_daily", "index_open,index_high,index_low,index_close")]:
    P(f"\n## {t} 결측")
    sel = ", ".join(f"count(*) filter (where {c} is null) null_{c}" for c in cols.split(","))
    for x in q(f"select count(*) n, {sel} from {t}"): P(dict(x))
open("ohlc346.md", "w", encoding="utf-8").write("\n".join(L))
