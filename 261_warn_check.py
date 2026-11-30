import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("select code,name,warn_cls,short_over,price,chg_pct,since,since_known,forecast,heat from v_market_warn_latest where warn_cls<>'00' order by warn_cls desc")
O=["# 시장경보 예상 점검"]
for r in c.fetchall(): O.append(f"- {r[1]}({r[0]}) 단계{r[2]} 가격{r[4]} 등락{r[5]} since={r[6]} known={r[7]}\n  forecast={json.dumps(r[8],ensure_ascii=False)[:700]}\n  heat={r[9]}")
c.execute("select count(*) from v_market_warn_latest"); O.append(f"행 {c.fetchone()}")
open("warn_check.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
