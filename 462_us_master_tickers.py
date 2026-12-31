# -*- coding: utf-8 -*-
"""462_us_master_tickers.py — 미 의회 보유주식(#cgrs) 종목 링크용 '우리 DB(us_master) 미국 종목·ETF' 정적 목록

docs/data/congress/us_master_tickers.json 을 public.us_master 에서 다시 만든다(읽기 전용 SELECT).
웹앱(web/index.html)은 Supabase를 읽을 수 있으면 ovsList()의 실시간 us_master 목록을 먼저 쓰고,
월 egress 한도 초과(402) 등으로 못 읽을 때만 이 정적 파일을 폴백으로 쓴다.
(대상: kis_excd in NAS·NYS·AMS — 해외 종목 상세(#ovs·#ovse)가 있는 미국 종목만)

사용(SUPABASE_DB_URL 필요):
  SUPABASE_DB_URL=... python 462_us_master_tickers.py
  · GitHub Actions congress_holdings.yml 에는 Supabase 비밀이 없어 자동 실행하지 않는다.
    us_master 구성이 크게 바뀌었을 때 DB 접속이 되는 곳에서 한 번 돌려 커밋하면 된다.
"""
import os, sys, json, datetime
import psycopg2

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "docs", "data", "congress", "us_master_tickers.json")
KST = datetime.timezone(datetime.timedelta(hours=9))
US_EXCDS = ("NAS", "NYS", "AMS")


def main():
    url = os.environ.get("SUPABASE_DB_URL", "")
    if not url:
        sys.exit("SUPABASE_DB_URL 환경변수가 필요합니다.")
    conn = psycopg2.connect(url)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("select code, coalesce(is_etf, false) from public.us_master where kis_excd = any(%s) order by code", (list(US_EXCDS),))
    rows = cur.fetchall()
    conn.close()
    if not rows:
        sys.exit("us_master 에서 미국 종목을 0개 읽었습니다 — 기존 파일을 덮어쓰지 않고 중단합니다.")
    stocks = sorted(str(c) for c, etf in rows if not etf)
    etfs = sorted(str(c) for c, etf in rows if etf)
    out = {
        "as_of": datetime.datetime.now(KST).strftime("%Y-%m-%d"),
        "source": "Supabase public.us_master (kis_excd in NAS/NYS/AMS)",
        "count": len(stocks) + len(etfs),
        "etf_count": len(etfs),
        "stocks": ",".join(stocks),
        "etfs": ",".join(etfs),
        "note": "Supabase REST(us_master)가 응답하지 않을 때 미 의회 보유주식 탭(#cgrs)의 상세 페이지 링크 대상을 정하는 폴백 목록. 앱은 ovsList()가 성공하면 그 목록을 우선 사용한다. 462_us_master_tickers.py 로 다시 만든다.",
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"us_master 미국 종목 {len(rows)}개(주식 {len(stocks)} · ETF {len(etfs)}) → docs/data/congress/us_master_tickers.json")


if __name__ == "__main__":
    main()
