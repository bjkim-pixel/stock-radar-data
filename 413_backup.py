#!/usr/bin/env python3
"""413_backup.py — 주간 백업: 다시 받을 수 없는 기록을 비밀번호로 잠가 GitHub Actions 보관함(90일)에 둔다. (2026-12-12)

무엇을: public 스키마의 모든 표(계산으로 다시 만드는 daily_metrics, 비밀값이 든 kis_token 제외).
  가상·실전 주문·체결, 왕복 거래, 전략 설정·버전, 일지, G 기록, 키움 계좌 기록, 수집 자료까지 한 시점으로 묶는다.
어떻게: 한 트랜잭션(REPEATABLE READ, 읽기 전용)에서 표마다 줄 수를 세고 CSV로 내보냄 → tar.gz →
  openssl AES-256(PBKDF2)로 잠금 → 잠근 파일을 다시 풀어 표마다 줄 수가 같은지 확인. 평문은 남기지 않는다.
필요: SUPABASE_DB_URL, BACKUP_PASSWORD(GitHub 저장소 Secrets — bj가 직접 등록, 잃으면 백업을 풀 수 없음)

되살리기(필요할 때):
  openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in stock-radar-backup-*.tar.gz.enc -out b.tar.gz -pass pass:비밀번호
  tar xzf b.tar.gz   → manifest.json(표·줄 수·컬럼) + tables/<표>.csv.gz
  표 구조는 저장소의 *.sql에 있고, 내용은 psql \\copy <표> from program 'gzip -dc tables/<표>.csv.gz' csv header
"""
import os, sys, csv, gzip, io, json, tarfile, tempfile, subprocess, datetime, shutil

EXCLUDE = {"daily_metrics", "kis_token"}
# 2026-12-20 Supabase 전송량 절감(bj 승인): 2027-04-29까지는 다시 모을 수 있는 시세·수집 표를 빼고 백업(한 번에 약 150MB → 약 45MB).
#   이 표들의 마지막 전체 사본은 2026-12-19 백업(stock-radar-backup-4, 90일 보관). 2027-04-30부터 자동으로 전체 백업으로 돌아감.
#   2026-12-31 bj 승인(A안): 전송량 절감 기간을 4월 말까지 연장(2027-01-10 → 2027-04-30). 거래 기록·전략·일지 등은 기존대로 매주 백업.
#   거래 기록·전략·일지·G 기록·키움 계좌·시간봉 등 다시 받을 수 없는 표는 그대로 백업. BACKUP_FULL=1 이면 기간 안에도 전체.
LIGHT_UNTIL = datetime.date(2027, 4, 30)
LIGHT_EXCLUDE = {"daily_price", "daily_flow", "us_daily", "daily_program", "signals", "etf_daily", "sector_surge_daily",
                 "gap_open", "stock_monthly", "us_master", "kis_short_daily", "f13_holding",
                 "etf_holdings_daily", "sector_daily", "global_series_daily", "etf_investor_daily"}
ITER = "200000"
KST = datetime.timezone(datetime.timedelta(hours=9))
csv.field_size_limit(1 << 30)


def openssl(args, password):
    env = dict(os.environ, BACKUP_PASSWORD=password)
    subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", ITER, "-salt", "-pass", "env:BACKUP_PASSWORD"] + args,
                   check=True, env=env)


def excluded_tables(today=None):
    """백업에서 뺄 표. 전송량 절감 기간(LIGHT_UNTIL 전날까지, KST)에는 다시 모을 수 있는 표도 뺀다."""
    today = today or datetime.datetime.now(KST).date()
    if os.environ.get("BACKUP_FULL") == "1" or today >= LIGHT_UNTIL:
        return set(EXCLUDE)
    return EXCLUDE | LIGHT_EXCLUDE


def dump(conn, outdir):
    """표마다 CSV.gz를 쓰고 manifest를 돌려준다."""
    cur = conn.cursor()
    cur.execute("set transaction isolation level repeatable read read only")
    cur.execute("""select table_name from information_schema.tables
                   where table_schema='public' and table_type='BASE TABLE' order by 1""")
    excl = excluded_tables()
    all_tables = [r[0] for r in cur.fetchall()]
    tables = [t for t in all_tables if t not in excl]
    only = {x.strip() for x in os.environ.get("BACKUP_ONLY", "").split(",") if x.strip()}
    if only:   # 2026-12-22: 표를 지우기 전 그 표만 잠가 보관할 때(수동 실행 입력 only, 비밀값 표 kis_token은 제외)
        tables = sorted((only & set(all_tables)) - {"kis_token"})
        if not tables:
            sys.exit(f"❌ BACKUP_ONLY 표를 찾지 못했습니다: {', '.join(sorted(only))}")
        print(f"  (표 지정 백업: {', '.join(tables)})", flush=True)
    os.makedirs(os.path.join(outdir, "tables"), exist_ok=True)
    man = {"created_kst": datetime.datetime.now(KST).isoformat(timespec="seconds"), "excluded": sorted(excl), "tables": {}}
    if excl != EXCLUDE:
        man["light"] = f"전송량 절감 기간(~{LIGHT_UNTIL - datetime.timedelta(days=1)}): 다시 모을 수 있는 표 {len(excl - EXCLUDE)}개 제외, 마지막 전체 사본은 2026-12-19 백업"
        print(f"  (가벼운 백업: 시세·수집 표 {len(excl - EXCLUDE)}개 제외, {LIGHT_UNTIL}부터 전체로 돌아감)", flush=True)
    for t in tables:
        cur.execute(f'select count(*) from public."{t}"')
        n = cur.fetchone()[0]
        cur.execute("""select column_name, data_type from information_schema.columns
                       where table_schema='public' and table_name=%s order by ordinal_position""", (t,))
        cols = [[c, d] for c, d in cur.fetchall()]
        path = os.path.join(outdir, "tables", f"{t}.csv.gz")
        with gzip.open(path, "wb", compresslevel=6) as f:
            cur.copy_expert(f'copy (select * from public."{t}") to stdout with csv header', f)
        man["tables"][t] = {"rows": n, "columns": cols}
        print(f"  {t}: {n:,}줄", flush=True)
    conn.rollback()
    with open(os.path.join(outdir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    return man


def count_csv_rows(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        return max(0, sum(1 for _ in csv.reader(f)) - 1)   # 머리줄 제외(따옴표 속 줄바꿈도 한 줄로 셈)


def pack_encrypt(srcdir, enc_path, password):
    plain = enc_path[:-4]
    with tarfile.open(plain, "w:gz") as tf:
        tf.add(os.path.join(srcdir, "manifest.json"), "manifest.json")
        tf.add(os.path.join(srcdir, "tables"), "tables")
    openssl(["-in", plain, "-out", enc_path], password)
    os.remove(plain)


def verify(enc_path, password, man):
    """잠근 파일을 다시 풀어 manifest와 표마다 줄 수를 비교. 틀린 표 목록을 돌려준다."""
    with tempfile.TemporaryDirectory() as td:
        plain = os.path.join(td, "b.tar.gz")
        openssl(["-d", "-in", enc_path, "-out", plain], password)
        with tarfile.open(plain, "r:gz") as tf:
            tf.extractall(td, filter="data")
        got = json.load(open(os.path.join(td, "manifest.json"), encoding="utf-8"))
        bad = []
        for t, info in man["tables"].items():
            p = os.path.join(td, "tables", f"{t}.csv.gz")
            n = count_csv_rows(p) if os.path.exists(p) else -1
            if n != info["rows"] or got["tables"].get(t, {}).get("rows") != info["rows"]:
                bad.append(f"{t}(DB {info['rows']} / 파일 {n})")
        return bad


def main():
    pw = os.environ.get("BACKUP_PASSWORD", "")
    if len(pw) < 8:
        sys.exit("❌ BACKUP_PASSWORD가 없거나 8자보다 짧습니다 — 저장소 Settings › Secrets and variables › Actions에 등록하세요. (평문 백업은 만들지 않습니다)")
    import psycopg2
    out = os.environ.get("BACKUP_OUT", "backup_out")
    os.makedirs(out, exist_ok=True)
    stamp = datetime.datetime.now(KST).strftime("%Y%m%d")
    tag = "-only" if os.environ.get("BACKUP_ONLY", "").strip() else ""
    enc = os.path.join(out, f"stock-radar-backup{tag}-{stamp}.tar.gz.enc")
    work = tempfile.mkdtemp(prefix="bk_")
    try:
        with psycopg2.connect(os.environ["SUPABASE_DB_URL"]) as conn:
            man = dump(conn, work)
        pack_encrypt(work, enc, pw)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    bad = verify(enc, pw, man)
    total = sum(v["rows"] for v in man["tables"].values())
    size = os.path.getsize(enc) / 1e6
    if bad:
        sys.exit(f"❌ 확인 실패 {len(bad)}개 표: " + ", ".join(bad[:10]))
    print(f"✅ 백업 완료: 표 {len(man['tables'])}개 · {total:,}줄 · {size:.1f}MB (잠금 후 다시 풀어 줄 수 일치 확인)")
    gh = os.environ.get("GITHUB_STEP_SUMMARY")
    if gh:
        open(gh, "a", encoding="utf-8").write(f"백업 {stamp}: 표 {len(man['tables'])}개 · {total:,}줄 · {size:.1f}MB · 확인 통과\n")


if __name__ == "__main__":
    # 실패 이유가 GitHub 화면(주석)에 바로 보이게 ::error::로 남긴다(비밀번호·접속 주소는 메시지에 넣지 않음)
    try:
        main()
    except SystemExit as e:
        if e.code not in (0, None):
            print(f"::error::{e.code}", flush=True)
        raise
    except Exception as e:
        import traceback; traceback.print_exc()
        msg = f"{type(e).__name__}: {e}".replace("\n", " ")[:300]
        for k in ("SUPABASE_DB_URL", "BACKUP_PASSWORD"):
            v = os.environ.get(k)
            if v: msg = msg.replace(v, "***")
        print(f"::error::{msg}", flush=True)
        sys.exit(1)
