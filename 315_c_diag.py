import os, psycopg2, json, collections
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
o=[]
c.execute("select strategy_id,count(*) from auto_diag where trade_date=current_date group by 1"); o.append(str(c.fetchall()))
c.execute("select code,name,stage,fails,v,best_at,pass_at,n from auto_diag where trade_date=current_date and strategy_id='ignite-default'")
rows=c.fetchall(); o.append("rows %d"%len(rows)); o.append("sample v keys: "+str(sorted({k for r in rows for k in (r[4] or {}).keys()})))
cnt=collections.Counter(); both=0; onlyAmt=0; onlyMin=0; evals=0
for code,name,stage,fails,v,b,p,n in rows:
    f=[x for x in (fails or [])]
    fm=any(x.startswith('분당 거래대금') for x in f); fa=any(x.startswith('거래대금') and '배' in x for x in f)
    if stage=='eval' or True:
        evals+=1
        if fm and fa: both+=1
        elif fm: onlyMin+=1
        elif fa: onlyAmt+=1
    for x in f: cnt[x.split(' ')[0]]+=1
o.append("전체 %d | 분당거래대금만 탈락 %d | 배수만 탈락 %d | 둘 다 탈락 %d"%(evals,onlyMin,onlyAmt,both)); o.append(str(cnt.most_common(12)))
c.execute("select code,name,stage,fails,v,pass_at,pass_px from auto_diag where trade_date=current_date and strategy_id='ignite-default' and (pass_at is not null or stage in ('pick','buy')) limit 12")
for r in c.fetchall(): o.append(str(r)[:700])
# top gainers
c.execute("""select p.code,s.name,p.change_pct from daily_price p join stocks s on s.code=p.code where p.trade_date=current_date and p.change_pct>=10 order by 3 desc""")
top=c.fetchall()
d={r[0]:r for r in rows}
o.append("--- +10%↑ 종목의 C 진단")
for code,name,chg in top:
    r=d.get(code)
    if not r: o.append(f"{name} {chg}% : 진단 행 없음"); continue
    v=r[4] or {}
    o.append(f"{name} {chg}% stage={r[2]} amtRatio={v.get('amtRatio')} minAmt={v.get('minAmt')} fails={r[3]}"[:330])
open("c_diag.md","w").write("\n".join(o))
