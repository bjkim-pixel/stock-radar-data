# -*- coding: utf-8 -*-
import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor();L=[]
cur.execute("select ym,price_date,close_adj,close_raw,round(close_adj/close_raw,3) from lt_quarter where code='207940' and ym in ('202103','202112','202212','202312','202412','202512','202609','202612') order by ym")
L+=[str(r) for r in cur.fetchall()]
cur.execute("select count(*) from lt_quarter where code='207940'");L.append("rows "+str(cur.fetchone()))
open("421.md","w",encoding="utf-8").write("\n".join(L))
