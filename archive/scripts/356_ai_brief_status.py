import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor()
out=["# ai_brief 현황\n"]
cur.execute("select trade_date,round,created_at at time zone 'Asia/Seoul',model,status,data_partial,jsonb_array_length(coalesce(result->'picks','[]'::jsonb)) from ai_brief order by trade_date desc,round desc limit 16")
out.append("| 날짜 | 회차 | 생성(KST) | 모델 | 상태 | 잠정 | picks |\n|--|--|--|--|--|--|--|")
for r in cur.fetchall():out.append("| "+" | ".join(str(x) for x in r)+" |")
cur.execute("select count(*),min(trade_date),max(trade_date) from ai_brief");out.append("\n건수/최초/최근: %s"%(cur.fetchone(),))
cur.execute("select status,count(*) from ai_brief group by 1");out.append("상태별: %s"%(cur.fetchall(),))
try:
  cur.execute("select count(*),min(trade_date),max(trade_date) from ai_brief_perf");out.append("perf: %s"%(cur.fetchone(),))
except Exception as e:out.append("perf err %s"%e)
open("356_ai_brief_status.md","w").write("\n".join(out))
print("\n".join(out))
