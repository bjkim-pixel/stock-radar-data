# -*- coding: utf-8 -*-
"""네이버증권 WISEreport 기업개요(3줄 요약) → public.stock_overview 업서트.  (SQL: 458_stock_overview.sql)

원천 : https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd={code}
파싱 : <li class="dot_cmp">…</li> 목록 (UTF-8). 태그 제거 + html.unescape + 공백 정리.
대상 : stocks 중 is_active & security_type='STOCK' (132_dividend_collect.py · 137_governance_collect.py 와 같은 기준).
       ETF·스팩 등 요약이 없는 종목은 0줄 → 건너뜀(행이 있으면 기존 값을 빈 값으로 덮어쓰지 않음).
DB   : 레포 표준과 같은 SUPABASE_DB_URL(psycopg2) 로 연결한다(워크플로 시크릿도 SUPABASE_DB_URL 뿐).
       테이블은 만들지 않는다 — 처음 한 번은 Supabase SQL Editor 에서 458_stock_overview.sql 을 먼저 실행.

사용법:
  python 458_stock_overview_collect.py                          # 활성 보통주 중 최근 7일 안에 갱신 안 된 종목만
  python 458_stock_overview_collect.py --stale-days 0            # 전부 다시
  python 458_stock_overview_collect.py --codes 005930,000660     # 이 종목만(지정한 종목은 stale 이어도 다시 수집)
  python 458_stock_overview_collect.py --limit 20 --delay 0.25   # 앞에서 20종목만
  python 458_stock_overview_collect.py --dry-run --codes 005930,000660,114800   # DB 없이 파싱 결과만 확인

결과 리포트: stock_overview_report.md (워크플로 publish-report 가 stock-overview-report 브랜치에 올림)
"""
import os, sys, re, time, json, html, argparse, datetime as dt

import requests

SRC = "wisereport"
BASE = "https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd={}"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
RX_LI = re.compile(r'<li[^>]*class="dot_cmp"[^>]*>(.*?)</li>', re.S | re.I)
RX_TAG = re.compile(r'<[^>]+>')
RX_WS = re.compile(r'\s+')
MAX_LINES = 5   # 보통 3줄. 사이트가 바뀌어 항목이 불어나도 카드가 길어지지 않게 상한


def decode(b):
    """WISEreport 는 UTF-8. 혹시 다른 인코딩으로 올 때만 euc-kr 로 대신 읽는다."""
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("euc-kr", "replace")


def parse_lines(text):
    """기업개요 <li class="dot_cmp"> 목록 → 문자열 배열. 빈 항목·중복은 뺀다."""
    out = []
    for raw in RX_LI.findall(text or ""):
        s = html.unescape(RX_TAG.sub(" ", raw))
        s = RX_WS.sub(" ", s).strip()
        if s and s not in out:
            out.append(s)
    return out[:MAX_LINES]


def fetch(code, tries=3):
    last = None
    for i in range(tries):
        try:
            r = requests.get(BASE.format(code), timeout=20,
                             headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
            if r.status_code == 200:
                return decode(r.content)
            last = RuntimeError("HTTP %s" % r.status_code)
        except Exception as e:   # 연결 실패·타임아웃
            last = e
        time.sleep(1.0 + i)
    raise RuntimeError(str(last))


def main():
    ap = argparse.ArgumentParser(description="WISEreport 기업개요 3줄 요약 → stock_overview")
    ap.add_argument("--codes", default="", help="이 종목만(쉼표). 지정하면 오래된 종목 건너뛰기를 하지 않는다")
    ap.add_argument("--limit", type=int, default=0, help="앞에서 N종목만(0=제한 없음)")
    ap.add_argument("--stale-days", type=float, default=7.0, help="최근 N일 안에 갱신된 종목은 건너뜀(0=전부 다시)")
    ap.add_argument("--delay", type=float, default=0.25, help="종목 사이 대기(초)")
    ap.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 파싱 결과만 출력")
    ap.add_argument("--force", action="store_true", help="--stale-days 무시하고 전부 다시")
    a = ap.parse_args()

    codes = [c.strip() for c in a.codes.replace(" ", "").split(",") if c.strip()]
    conn = cur = None

    if a.dry_run:
        if not codes:
            sys.exit("--dry-run 에는 --codes 가 필요합니다 (예: --dry-run --codes 005930,000660,114800)")
    else:
        db = os.environ.get("SUPABASE_DB_URL")
        if not db:
            sys.exit("SUPABASE_DB_URL 환경변수가 없습니다 (GitHub Actions 시크릿 또는 로컬 환경변수로 지정하세요)")
        import psycopg2
        from psycopg2.extras import Json, execute_values
        conn = psycopg2.connect(db)
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute("select to_regclass('public.stock_overview')")
        if cur.fetchone()[0] is None:
            sys.exit("public.stock_overview 테이블이 없습니다 — Supabase SQL Editor에서 458_stock_overview.sql을 먼저 1회 실행하세요")
        if not codes:
            cur.execute("select code from public.stocks where is_active and security_type='STOCK' order by code")
            codes = [r[0] for r in cur.fetchall()]
            skipped = 0
            if a.stale_days and a.stale_days > 0 and not a.force:
                cur.execute("select code from public.stock_overview where updated_at >= now() - make_interval(secs => %s)",
                            (a.stale_days * 86400.0,))
                fresh = {r[0] for r in cur.fetchall()}
                kept = [c for c in codes if c not in fresh]
                skipped = len(codes) - len(kept)
                codes = kept
            print("대상 %d종목 (최근 %g일 내 갱신 %d종목 건너뜀)" % (len(codes), a.stale_days, skipped), flush=True)
        else:
            print("지정 종목 %d개" % len(codes), flush=True)

    if a.limit and a.limit > 0:
        codes = codes[:a.limit]

    t0 = time.time()
    ok = 0
    empty = []
    failed = []
    rows = []      # (code, [lines], summary_text)
    samples = {}
    for i, code in enumerate(codes, 1):
        try:
            lines = parse_lines(fetch(code))
            if not lines:
                empty.append(code)
                print("[%d/%d] %s 요약 없음 — 건너뜀(기존 값 유지)" % (i, len(codes), code), flush=True)
            else:
                rows.append((code, lines, " ".join(lines)[:4000]))
                if len(samples) < 5:
                    samples[code] = lines
                ok += 1
                print("[%d/%d] %s %d줄: %s" % (i, len(codes), code, len(lines), lines[0][:70]), flush=True)
        except Exception as e:
            failed.append(code)
            print("[%d/%d] %s FAIL %s" % (i, len(codes), code, e), flush=True)
        if a.delay and a.delay > 0 and i < len(codes):
            time.sleep(a.delay)

    upserted = 0
    if rows and not a.dry_run:
        try:
            execute_values(cur,
                """insert into public.stock_overview (code, summary_lines, summary_text, source, updated_at)
                   values %s
                   on conflict (code) do update set
                     summary_lines = excluded.summary_lines,
                     summary_text  = excluded.summary_text,
                     source        = excluded.source,
                     updated_at    = now()""",
                [(c, Json(ls), tx, SRC) for c, ls, tx in rows], page_size=200)
            upserted = len(rows)
        except Exception as e:
            print("업서트 실패:", e, flush=True)
            raise

    rep = ["# 종목상세 기업개요(WISEreport) 수집 결과", ""]
    rep.append("- 모드: %s" % ("dry-run (DB 쓰기 없음)" if a.dry_run else "업서트"))
    rep.append("- 대상 %d종목 · 요약 있음 %d · 요약 없음(건너뜀) %d · 실패 %d · 업서트 %d행 · %.1f초"
               % (len(codes), ok, len(empty), len(failed), upserted, time.time() - t0))
    if empty:
        rep.append("- 요약 없음(ETF·스팩·자료 없는 종목): " + ", ".join(empty[:80]) + (" …" if len(empty) > 80 else ""))
    if failed:
        rep.append("- 실패: " + ", ".join(failed[:80]))
    if conn is not None:
        cur.execute("select count(*), max(updated_at), pg_size_pretty(pg_total_relation_size('public.stock_overview')) from public.stock_overview")
        t = cur.fetchone()
        rep.append("- 표: %s행 · 최근 갱신 %s · 크기 %s" % (t[0], t[1], t[2]))
    if samples:
        rep += ["", "## 샘플(추출 3줄)", "```"]
        for c, ls in samples.items():
            rep.append("%s:" % c)
            for s in ls:
                rep.append("  - " + s)
        rep.append("```")
    rep.append("")
    text = "\n".join(rep)
    try:
        open("stock_overview_report.md", "w", encoding="utf-8").write(text)
    except Exception as e:
        print("리포트 파일 쓰기 실패:", e, flush=True)
    print("\n" + text)


if __name__ == "__main__":
    main()
