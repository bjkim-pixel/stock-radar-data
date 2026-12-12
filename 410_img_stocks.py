# -*- coding: utf-8 -*-
"""읽기 전용: FT 이미지 종목(삼성·TSMC·SK하이닉스·미디어텍·SK스퀘어·BCA·Nu·Naspers·Trip.com·CATL·HDFC·알리바바·텐센트) DB 존재 확인. 결과: 410.md"""
import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor();L=[]
def Q(t,sql):
    try:
        cur.execute(sql);L.append("## "+t);rows=cur.fetchall();[L.append("- "+" | ".join(map(str,r))) for r in rows]
        if not rows:L.append("- (없음)")
    except Exception as e:c.rollback();L.append(f"## {t}\n- 오류 {e}")
Q("국내 stocks","select code,name,market from stocks where code in ('005930','000660','402340') or name in ('삼성전자','SK하이닉스','SK스퀘어') order by code")
Q("국내 최신 시세","select code,max(trade_date),count(*) from daily_price where code in ('005930','000660','402340') group by 1")
pat="(TSMC|Taiwan Semi|TSM|MediaTek|Bank Central Asia|BCA|Nu Holdings|Naspers|Prosus|Trip\\.com|TCOM|Contemporary Amperex|CATL|HDFC|Alibaba|BABA|Tencent|台积电|联发科|宁德|阿里|腾讯|携程|타이완|대만|알리바바|텐센트|엔비|트립)"
Q("us_master 일치(이름·티커)","select code,name_ko,name_en,kis_excd,is_etf from us_master where coalesce(name_en,'')~*%s or coalesce(name_ko,'')~*%s or code in ('TSM','HDB','NU','BABA','TCOM','TRIP','9988','0700','00700','9961','3750','300750','2330','2454','BBCA','NPSNY','NPN') order by name_en"%(repr(pat),repr(pat)))
Q("us_master 규모","select kis_excd,count(*) from us_master group by 1 order by 2 desc")
Q("v_global_ret 해당(시세 있음)","select mkt,kind,code,name,last_date,close,r1,r21 from v_global_ret where name ~* %s or code in ('TSM','HDB','NU','BABA','TCOM','9988','0700','00700','9961','3750','300750') order by mkt,code"%repr(pat))
open("410.md","w",encoding="utf-8").write("\n".join(L))
