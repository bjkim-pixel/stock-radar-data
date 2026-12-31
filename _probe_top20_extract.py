# -*- coding: utf-8 -*-
"""읽기 전용(2026-12-31): TOP20 수급·매집 정밀 분석용 원천 데이터 추출. DB 변경 없음."""
import os, io, csv, json, psycopg2
CODES = ["263860","053800","051630","150900","468530","042510","092870","010640","170790","067920",
         "950200","489460","340450","052460","086040","134580","051160","054920","129920","290270"]
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
buf = io.StringIO()
def js(tag, obj):
    buf.write(f"\n<<<{tag}>>>\n" + json.dumps(obj, ensure_ascii=False, default=str) + "\n")
def cs(tag, sql, params=None):
    cur.execute(sql, params or (CODES,))
    cols = [d[0] for d in cur.description]
    w = csv.writer(buf, lineterminator="\n")
    buf.write(f"\n<<<{tag}>>>\n"); w.writerow(cols)
    for r in cur.fetchall(): w.writerow(["" if v is None else (int(v) if isinstance(v, (int,)) else str(v)) for v in r])

cs("STOCKS", "select code,name,market,security_type,sector_krx,sector_kis,sector_kis_lcls,listed_shares,is_active,first_seen from stocks where code = any(%s) order by code")
cs("SECTOR", "select code,sector from v_stock_sector where code = any(%s) order by code")
cur.execute("select code, summary_lines, summary_text from stock_overview where code = any(%s) order by code",(CODES,))
js("OVERVIEW", [{"code":a,"lines":b,"text":t} for a,b,t in cur.fetchall()])
cs("PRICE", "select code,trade_date,open,high,low,close,change_pct,volume,trade_amount,market_cap,listed_shares,weight_per_share,amt_cap_ratio,is_partial from daily_price where code = any(%s) order by code,trade_date")
cs("FLOW", "select code,trade_date,foreign_net,inst_net,fin_inv_net,inv_trust_net,pension_net,pe_net,corp_other_net,individual_net,foreign_net_vol,inst_net_vol,smart_net from daily_flow where code = any(%s) order by code,trade_date")
cs("PROG", "select code,trade_date,pgtr_buy_amt,pgtr_sell_amt,pgtr_net_amt,pgtr_net_qty from daily_program where code = any(%s) order by code,trade_date")
cs("METRICS", """select code,trade_date,ma5,ma10,ma20,ma60,ma120,above_ma20,ma_aligned,amt_avg20,amt_ratio20,vol_ratio20,
 high_period,high_period_date,pct_from_high,is_new_high,near_high,high_60d,foreign_cum5,foreign_cum20,inst_cum5,inst_cum20,
 smart_cum5,smart_cum20,smart_cum5_cap_pct,smart_cum20_cap_pct,flow_lead,consec_both_buy,consec_both_sell,nonpersonal_net,
 weight_rank,cap_rank,pick_score,rs20_vs_mkt,rs5_vs_mkt,rs20_pctl,rs5_pctl,above_high_supply_eok
 from daily_metrics where code = any(%s) order by code,trade_date""")
cs("FLOWPERIOD", "select * from v_stock_flow_periods where code = any(%s) order by code")
cs("WT", "select code,trade_date,rk,w,close,change_pct,trade_amount,volume from record_wt_top where code = any(%s) order by code,trade_date,rk")
cs("PREP", "select * from prep_signal where code = any(%s) order by code,signal_date")
cs("GAP", "select code,trade_date,prev_close,open,close,gap_pct,oc_pct,trade_amount from gap_open where code = any(%s) order by code,trade_date")
# reference stats
cur.execute("select count(*), min(trade_date)::text, max(trade_date)::text from record_wt_top")
js("WT_RANGE", cur.fetchone())
cur.execute("select count(*) from prep_signal"); js("PREP_N", cur.fetchone())
cur.execute("select max(trade_date)::text from daily_price"); js("MAXD", cur.fetchone())
txt = buf.getvalue()
open("_probe_top20_data.md","w",encoding="utf-8").write(txt)
print("bytes", len(txt))
