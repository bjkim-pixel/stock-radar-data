import os, psycopg2, psycopg2.extras
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit=True
cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
L=[]
def q(sql,a=None):
    try: cur.execute(sql,a); return cur.fetchall()
    except Exception as e: L.append(f"ERR {e}"); return []
L.append(str(q("select min(trade_date)::text a,max(trade_date)::text b,count(distinct code) n from daily_price")))
L.append("## KR sectors"); 
for r in q("select sector,count(*) n from v_stock_sector vs join stocks s using(code) where s.is_active and s.security_type='STOCK' group by 1 order by 2 desc"): L.append(f"{r['sector']}:{r['n']}")
L.append(str(q("select s.code,s.name,vs.sector,s.sector_kis,s.sector_krx from stocks s left join v_stock_sector vs using(code) where s.code in ('263860','053800','356680')")))
L.append("## US sectors (stock)")
for r in q("select coalesce(sector_std,sector) sec,count(*) n from us_master where not is_etf and kis_excd in ('NAS','NYS','AMS') group by 1 order by 2 desc limit 60"): L.append(f"{r['sec']}:{r['n']}")
L.append(str(q("select min(trade_date)::text a,max(trade_date)::text b,count(distinct code) n from us_daily")))
L.append("## US ETF names sample (security/cyber)")
for r in q("select code,name_en,name_ko from us_master where is_etf and (name_en ~* 'cyber|secur|semicon|defen|nuclear|uranium|robot|quantum|ai|power|grid|space|bio' ) limit 60"): L.append(str(dict(r)))
L.append("## tables")
for r in q("select relname,n_live_tup from pg_stat_user_tables where relname ~ 'paper|trade|auto_|position|fill' order by relname"): L.append(f"{r['relname']}:{r['n_live_tup']}")
L.append("## v_global_ret cols")
L.append(str([r['column_name'] for r in q("select column_name from information_schema.columns where table_name='v_global_ret'")]))
open("cup_probe.md","w",encoding="utf-8").write("\n".join(L)); print("\n".join(L))
