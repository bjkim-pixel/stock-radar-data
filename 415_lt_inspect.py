# -*- coding: utf-8 -*-
import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor();L=[]
for code in ['207940','000880','009830','012450','267250','005930']:
    cur.execute("select ym,close_adj,close_raw from lt_quarter where code=%s and ym in ('202103','202112','202212','202312','202412','202512','202609','202612') order by ym",(code,))
    L.append(f"## {code}"); L+=[f"- {r[0]} adj {r[1]} raw {r[2]}" for r in cur.fetchall()]
open("415.md","w",encoding="utf-8").write("\n".join(L))
