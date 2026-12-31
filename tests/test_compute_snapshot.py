# -*- coding: utf-8 -*-
"""05_compute.py · 05_metrics.sql Tablasco식 스냅샷 회귀 테스트.

실행 (저장소 루트 _sr/ 에서)
  cd tests && npm ci                 # 최초 1회 — PGlite(PostgreSQL WASM) 설치
  python3 -m unittest discover -s tests -v
  python3 -m unittest tests.test_compute_snapshot -v

스냅샷 갱신 (의도한 계산 변경일 때만)
  UPDATE_SNAPSHOTS=1 python3 -m unittest tests.test_compute_snapshot -v
  → tests/fixtures/compute_snapshot.json 이 현재 계산 결과로 덮어써진다.
  (다른 경로에 쓰려면 SNAPSHOT_PATH=/tmp/x.json 을 함께 지정)

검증 구조
  1) 05_compute.py 의 러너 로직(날짜 범위·보관 하한·lookback·% 이스케이프·STEP 분리)을
     직접 불러 검증한다.
  2) 합성·고정 픽스처(tests/fixtures/compute_fixture.py)를 메모리 내 PGlite에 적재하고,
     05_compute.py 가 실제로 만드는 STEP SQL(escape_percent 적용본)을 05_metrics.sql
     그대로 실행한다. 외부 DB·네트워크 호출 없음, 결정적.
  3) 결과(market_daily·sector_daily·daily_metrics·v4 게이트 집계)를 골든 JSON과
     abs_tol=1e-6 / rel_tol=1e-9 로 비교하고, 어긋나면 날짜·종목·컬럼·기대·실제·차이
     표를 출력한다.
"""
import contextlib
import copy
import datetime
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS_DIR)
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from snapshot_compare import (  # noqa: E402
    compare_snapshots, format_diff_table, load_snapshot, maybe_update_snapshot,
    update_snapshot, Diff, DEFAULT_ABS_TOL, DEFAULT_REL_TOL,
)
from fixtures import compute_fixture  # noqa: E402

COMPUTE_PY = os.path.join(ROOT, "05_compute.py")
METRICS_SQL = os.path.join(ROOT, "05_metrics.sql")
SCHEMA_SQL = os.path.join(TESTS_DIR, "fixtures", "minimal_schema.sql")
SNAPSHOT_PATH = os.path.join(TESTS_DIR, "fixtures", "compute_snapshot.json")
RUNNER_MJS = os.path.join(TESTS_DIR, "compute_sql_runner.mjs")


# ══════════════════════════════════════════════════════════════════════════
# 05_compute.py 를 DB·psycopg2 없이 불러오는 도우미
# ══════════════════════════════════════════════════════════════════════════
class _FakeCursor:
    def __init__(self, row):
        self._row = row

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.sql = sql

    def fetchone(self):
        return self._row


class _FakeConn:
    def __init__(self, row):
        self._row = row

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        return _FakeCursor(self._row)


_MODULE_SEQ = [0]


def load_compute_module(argv=None, db_url="postgresql://user:pw@localhost/test",
                        db_range=(datetime.date(2025, 6, 1), datetime.date(2026, 6, 30))):
    """05_compute.py 모듈을 실행해 반환한다. psycopg2 는 가짜 모듈로 대체."""
    _MODULE_SEQ[0] += 1
    name = f"_compute_under_test_{_MODULE_SEQ[0]}"
    fake_pg = types.ModuleType("psycopg2")
    fake_pg.connect = lambda url: _FakeConn(db_range)

    saved_argv = sys.argv
    saved_pg = sys.modules.get("psycopg2")
    saved_url = os.environ.get("SUPABASE_DB_URL")
    sys.modules["psycopg2"] = fake_pg
    if db_url is None:
        os.environ.pop("SUPABASE_DB_URL", None)
    else:
        os.environ["SUPABASE_DB_URL"] = db_url
    sys.argv = ["05_compute.py"] + list(argv or [])
    try:
        spec = importlib.util.spec_from_file_location(name, COMPUTE_PY)
        mod = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stdout(io.StringIO()):
            spec.loader.exec_module(mod)
        return mod
    finally:
        sys.argv = saved_argv
        if saved_pg is None:
            sys.modules.pop("psycopg2", None)
        else:
            sys.modules["psycopg2"] = saved_pg
        if saved_url is None:
            os.environ.pop("SUPABASE_DB_URL", None)
        else:
            os.environ["SUPABASE_DB_URL"] = saved_url


def render_like_psycopg2(sql, params):
    """psycopg2의 % 파라미터 치환을 그대로 흉내 낸다.

    escape_percent() 가 빠졌다면 SQL 안의 평범한 '%' 에서 psycopg2 와 똑같이
    ValueError('unsupported format character')를 내도록 해서, 이스케이프
    회귀까지 실제 실행 경로에서 잡는다. %% → %, %(name)s → 리터럴.
    """
    out, i, n = [], 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch != "%":
            out.append(ch)
            i += 1
            continue
        if i + 1 < n and sql[i + 1] == "%":
            out.append("%")
            i += 2
            continue
        if sql.startswith("%(", i):
            end = sql.find(")s", i + 2)
            if end != -1:
                key = sql[i + 2:end]
                if key not in params:
                    raise KeyError(key)
                v = params[key]
                if v is None:
                    out.append("NULL")
                elif isinstance(v, (int, float)):
                    out.append(str(v))
                else:
                    out.append("'" + str(v).replace("'", "''") + "'")
                i = end + 2
                continue
        snippet = sql[max(0, i - 25):i + 25].replace("\n", " ")
        raise ValueError(f"psycopg2 would reject unescaped '%' near: ...{snippet}...")
    return "".join(out)


def _node_bin():
    for cand in (os.environ.get("NODE_BIN"), shutil.which("node"),
                 os.path.join(os.path.dirname(ROOT), ".tools", "node-v22.12.0-linux-x64", "bin", "node")):
        if cand and os.path.exists(cand):
            return cand
    return None


# ══════════════════════════════════════════════════════════════════════════
# 스냅샷 SELECT — 결과를 json_agg 한 덩어리 JSON 으로 받는다(숫자 타입 보존)
# ══════════════════════════════════════════════════════════════════════════
SNAPSHOT_QUERIES = [
    ("market_daily", """
        select coalesce(json_agg(to_jsonb(x) order by x.trade_date, x.market), '[]'::json)::text as j
        from (
          select trade_date::text as trade_date, market, total_amount, foreign_net,
                 inst_net, individual_net, regime
          from market_daily
          where trade_date between %(start_date)s and %(end_date)s
        ) x
    """),
    ("sector_daily", """
        select coalesce(json_agg(to_jsonb(x) order by x.trade_date, x.sector), '[]'::json)::text as j
        from (
          select trade_date::text as trade_date, sector, market, avg_change_pct,
                 total_amount, foreign_net, inst_net, smart_net, stock_count,
                 rs20, rs_rank, rs5, rs5_rank, rs5_top5_streak
          from sector_daily
          where trade_date between %(start_date)s and %(end_date)s
        ) x
    """),
    ("daily_metrics", """
        select coalesce(json_agg(to_jsonb(x) order by x.trade_date, x.code), '[]'::json)::text as j
        from (
          select trade_date::text as trade_date, code,
                 ma5, ma10, ma20, ma60, ma120, above_ma20, ma_aligned,
                 amt_avg20, amt_ratio20, vol_avg20, vol_ratio20, quarter_amt,
                 high_period, high_period_date::text as high_period_date,
                 pct_from_high, is_new_high, near_high, high_60d,
                 data_span_days, high_label,
                 foreign_cum5, foreign_cum20, inst_cum5, inst_cum20,
                 smart_cum5, smart_cum20, smart_cum5_prev,
                 smart_cum5_cap_pct, smart_cum20_cap_pct,
                 foreign_slope, inst_slope, flow_lead,
                 consec_both_buy, consec_both_sell,
                 inst_lead_field, inst_lead_value,
                 vol_avg20_prev, vol_ratio20_prev, high_all_prev, is_new_high_all,
                 nonpersonal_net, weight_rank, cap_rank, pick_score,
                 rs20_vs_mkt, rs5_vs_mkt, rs20_pctl, rs5_pctl,
                 above_high_supply_eok
          from daily_metrics
          where trade_date between %(start_date)s and %(end_date)s
        ) x
    """),
    # 05_compute.py summary() 의 v4 조건별 통과 집계와 동일한 쿼리
    ("v4_gates", """
        select coalesce(json_agg(to_jsonb(x) order by x.trade_date), '[]'::json)::text as j
        from (
          select m.trade_date::text as trade_date,
                 count(*)::int as total_rows,
                 count(*) filter (where ma20 is not null)::int as ma20_rows,
                 count(*) filter (where is_new_high_all)::int as new_high_all_rows,
                 count(*) filter (where vol_ratio20_prev >= 200)::int as vol_ratio200_rows,
                 count(*) filter (where p.market_cap >= 2000000000000)::int as market_cap_ok_rows,
                 count(*) filter (where nonpersonal_net > 0)::int as nonpersonal_positive_rows
          from daily_metrics m
          join daily_price p on p.trade_date = m.trade_date and p.code = m.code
          where m.trade_date between %(start_date)s and %(end_date)s
          group by m.trade_date
        ) x
    """),
]


def build_snapshot(results, meta):
    return {
        "meta": dict(meta),
        "tables": {key: results[key] for key, _ in SNAPSHOT_QUERIES},
    }


def run_compute_sql_in_pglite(mutate_steps=None):
    """05_compute.py 러너 로직 + 05_metrics.sql 을 PGlite에서 실행하고 스냅샷을 만든다.

    mutate_steps: 회귀 민감도 확인용 — (title, sql) 목록을 받아 변형한 목록을 돌려주는
    함수. 주지 않으면 05_metrics.sql 원본 그대로 실행한다.
    """
    fixture = compute_fixture.build_fixture()
    meta = fixture["meta"]
    start_compact = meta["start_date"].replace("-", "")
    end_compact = meta["end_date"].replace("-", "")

    # 05_compute.py 가 실제로 호출될 때와 같은 인자(하루 시작~끝)로 모듈을 띄운다.
    mod = load_compute_module([start_compact, end_compact])
    params = dict(mod.PARAMS)
    assert params["start_date"] == meta["start_date"], (params, meta)
    assert params["end_date"] == meta["end_date"], (params, meta)
    assert params["lookback"] == meta["lookback"], (params, meta)

    # 05_compute.py 의 load_steps() 가 만든 (escape_percent 적용) STEP 을 그대로 실행한다.
    steps = mod.load_steps(METRICS_SQL)
    if mutate_steps is not None:
        steps = mutate_steps(steps)
    rendered_steps = [{"title": title, "sql": render_like_psycopg2(sql, params)}
                      for title, sql in steps]
    rendered_queries = [{"key": key, "sql": render_like_psycopg2(sql, params)}
                        for key, sql in SNAPSHOT_QUERIES]

    with open(SCHEMA_SQL, encoding="utf-8") as f:
        schema_sql = f.read()

    job = {
        "schemaSql": schema_sql,
        "tables": fixture["tables"],
        "steps": rendered_steps,
        "queries": rendered_queries,
    }

    node = _node_bin()
    if not node:
        raise unittest.SkipTest("node 없음 — PGlite 스냅샷 시험 건너뜀")

    tmpdir = tempfile.mkdtemp(prefix="compute_snap_")
    job_path = os.path.join(tmpdir, "job.json")
    out_path = os.path.join(tmpdir, "out.json")
    try:
        with open(job_path, "w", encoding="utf-8") as f:
            json.dump(job, f, ensure_ascii=False)
        proc = subprocess.run([node, RUNNER_MJS, job_path, out_path],
                              capture_output=True, text=True, timeout=300)
        if not os.path.exists(out_path):
            raise AssertionError(
                f"PGlite 실행기 출력 없음 (rc={proc.returncode})\n"
                f"stderr: {proc.stderr[-1500:]}\nhint: cd tests && npm ci")
        with open(out_path, encoding="utf-8") as f:
            out = json.load(f)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    if not out.get("ok"):
        err = out.get("error", "")
        if "Cannot find package '@electric-sql/pglite'" in err or "ERR_MODULE_NOT_FOUND" in err:
            raise AssertionError(
                "PGlite가 설치되지 않았습니다 — `cd tests && npm ci` 후 다시 실행하세요.\n"
                + err[-800:])
        raise AssertionError("PGlite 실행 실패:\n" + err[-2000:])

    snapshot_meta = {
        "fixture": "tests/fixtures/compute_fixture.py",
        "sql_file": "05_metrics.sql",
        "start_date": params["start_date"],
        "end_date": params["end_date"],
        "lookback": params["lookback"],
        "n_dates": meta["n_dates"],
        "n_price_rows": meta["n_price_rows"],
        "n_flow_rows": meta["n_flow_rows"],
        "restored_steps": [s["title"] for s in out["steps"]],
    }
    return {"snapshot": build_snapshot(out["results"], snapshot_meta),
            "steps": out["steps"], "inserted": out["inserted"],
            "elapsed_ms": out["elapsedMs"]}


# ══════════════════════════════════════════════════════════════════════════
# ① 05_compute.py 러너 로직 (DB 없이)
# ══════════════════════════════════════════════════════════════════════════
class TestComputeRunnerLogic(unittest.TestCase):
    def test_explicit_date_args_params(self):
        mod = load_compute_module(["20260626", "20260630"])
        self.assertEqual(mod.PARAMS["start_date"], "2026-06-26")
        self.assertEqual(mod.PARAMS["end_date"], "2026-06-30")
        start = datetime.date(2026, 6, 26)
        self.assertEqual(mod.PARAMS["lookback"],
                         (start - datetime.timedelta(days=mod.LOOKBACK_DAYS)).isoformat())
        self.assertEqual(mod.PARAMS["lookback_s"],
                         (start - datetime.timedelta(days=mod.LOOKBACK_SIGNAL)).isoformat())
        # 날짜를 명시하면 그 구간을 그대로 재계산하므로 삭제 하한 = start
        self.assertEqual(mod.PARAMS["cand_delete_floor"], "2026-06-26")

    def test_single_day_arg(self):
        mod = load_compute_module(["20260105"])
        self.assertEqual(mod.PARAMS["start_date"], "2026-01-05")
        self.assertEqual(mod.PARAMS["end_date"], "2026-01-05")
        self.assertEqual(mod.PARAMS["cand_delete_floor"], "2026-01-05")

    def test_retention_clamp_before_2026(self):
        mod = load_compute_module(["20251215", "20251220"])
        self.assertEqual(mod.PARAMS["start_date"], "2026-01-01", "보관 하한 2026-01-01 로 올려야 한다")
        self.assertEqual(mod.PARAMS["end_date"], "2025-12-20")
        self.assertEqual(mod.PARAMS["cand_delete_floor"], "2026-01-01")
        # lookback 은 보관 하한이 아니라 원래 요청 시작일 기준(start-400)이어야 한다
        # (05_compute.py 주석: 'lookback 계산엔 원래 start_date 영향 없음') — 다만 현재 코드는
        # START 를 올린 뒤 빼므로 클램프된 START 기준이다. 동작을 그대로 고정한다.
        self.assertEqual(mod.PARAMS["lookback"], "2024-11-27")

    def test_no_args_uses_db_range_and_yesterday_floor(self):
        mod = load_compute_module([], db_range=(datetime.date(2025, 6, 1), datetime.date(2026, 6, 30)))
        self.assertEqual(mod.PARAMS["start_date"], "2026-01-01")
        self.assertEqual(mod.PARAMS["end_date"], "2026-06-30")
        self.assertEqual(mod.PARAMS["cand_delete_floor"],
                         (datetime.date.today() - datetime.timedelta(days=1)).isoformat())

    def test_missing_db_url_exits(self):
        with self.assertRaises(SystemExit) as cm:
            load_compute_module(["20260626"], db_url=None)
        self.assertIn("SUPABASE_DB_URL", str(cm.exception))

    def test_iso_formats_compact_date(self):
        mod = load_compute_module(["20260626"])
        self.assertEqual(mod.iso("20260630"), "2026-06-30")

    def test_escape_percent_preserves_named_params(self):
        mod = load_compute_module(["20260626"])
        sql = "select '150%' as pct, %(start_date)s as s, 'a%b' as x, %(end_date)s as e"
        escaped = mod.escape_percent(sql)
        self.assertEqual(
            escaped,
            "select '150%%' as pct, %(start_date)s as s, 'a%%b' as x, %(end_date)s as e")
        rendered = render_like_psycopg2(escaped, mod.PARAMS)
        self.assertIn("'150%'", rendered)
        self.assertIn("'a%b'", rendered)
        self.assertIn("'2026-06-26'", rendered)
        # 이스케이프를 건너뛰면 psycopg2 와 같은 오류가 나야 한다
        with self.assertRaises(ValueError):
            render_like_psycopg2(sql, mod.PARAMS)

    def test_load_steps_splits_metrics_sql_into_three_steps(self):
        mod = load_compute_module(["20260626", "20260630"])
        steps = mod.load_steps(METRICS_SQL)
        self.assertEqual([t.split(" (")[0] for t, _ in steps],
                         ["market_daily", "sector_daily", "daily_metrics"])
        for title, sql in steps:
            self.assertTrue(sql.strip(), title)
            # escape_percent 가 적용돼 있어 psycopg2 흉내 렌더링이 통과해야 한다
            rendered = render_like_psycopg2(sql, mod.PARAMS)
            self.assertIn("2026-06-26", rendered)
            self.assertIn("2026-06-30", rendered)

    def test_load_steps_missing_file_exits(self):
        mod = load_compute_module(["20260626"])
        with self.assertRaises(SystemExit):
            mod.load_steps("/no/such/file.sql")


# ══════════════════════════════════════════════════════════════════════════
# ② 스냅샷 비교·diff 리포트 유틸리티
# ══════════════════════════════════════════════════════════════════════════
def _mini_snapshot():
    return {
        "meta": {"start_date": "2026-06-26", "end_date": "2026-06-30"},
        "tables": {
            "daily_metrics": [
                {"trade_date": "2026-06-30", "code": "000101", "ma20": 12345.67,
                 "above_ma20": True, "flow_lead": "FOREIGN_LEAD", "foreign_cum5": 5000000000},
                {"trade_date": "2026-06-30", "code": "000102", "ma20": 21000.0,
                 "above_ma20": False, "flow_lead": "DIVERGE", "foreign_cum5": -1000},
            ],
            "sector_daily": [
                {"trade_date": "2026-06-30", "sector": "반도체", "market": "ALL",
                 "rs20": 0.123456, "rs_rank": 1, "rs5_top5_streak": 3},
            ],
        },
    }


class TestSnapshotCompareUtility(unittest.TestCase):
    def test_identical_snapshots_have_no_diff(self):
        res = compare_snapshots(_mini_snapshot(), _mini_snapshot())
        self.assertTrue(res.ok)
        self.assertEqual(res.diffs, [])
        self.assertEqual(res.rows_checked, 3)
        self.assertIn("차이 없음", format_diff_table(res.diffs))

    def test_abs_tol_and_rel_tol_boundaries(self):
        exp = _mini_snapshot()
        act = _mini_snapshot()
        # abs_tol(1e-6) 안쪽 미세 차이는 통과
        act["tables"]["daily_metrics"][0]["ma20"] = 12345.67 + 5e-7
        res = compare_snapshots(exp, act, abs_tol=DEFAULT_ABS_TOL, rel_tol=DEFAULT_REL_TOL)
        self.assertTrue(res.ok, res.diffs)
        # abs_tol 밖 + rel_tol 밖이면 검출
        act["tables"]["daily_metrics"][0]["ma20"] = 12345.67 + 0.01
        res = compare_snapshots(exp, act)
        self.assertFalse(res.ok)
        d = res.diffs[0]
        self.assertEqual((d.table, d.key, d.column), ("daily_metrics", "2026-06-30/000101", "ma20"))
        self.assertAlmostEqual(d.delta, 0.01, places=9)
        # 큰 수는 rel_tol(1e-9) 로 통과: 1e9 * 5e-10 = 0.5 차이 허용
        exp2 = {"meta": {}, "tables": {"x": [{"trade_date": "2026-06-30", "code": "1", "v": 1e9}]}}
        act2 = {"meta": {}, "tables": {"x": [{"trade_date": "2026-06-30", "code": "1", "v": 1e9 + 0.5}]}}
        self.assertTrue(compare_snapshots(exp2, act2, abs_tol=1e-6, rel_tol=1e-9).ok)
        act2["tables"]["x"][0]["v"] = 1e9 + 5.0
        self.assertFalse(compare_snapshots(exp2, act2, abs_tol=1e-6, rel_tol=1e-9).ok)

    def test_diff_table_shows_table_date_code_column_expected_actual_delta(self):
        exp = _mini_snapshot()
        act = _mini_snapshot()
        act["tables"]["daily_metrics"][0]["ma20"] = 12400.0
        act["tables"]["daily_metrics"][0]["above_ma20"] = False
        act["tables"]["daily_metrics"][1]["flow_lead"] = "SYNC"
        act["tables"]["daily_metrics"].pop(1)   # 000102 행 누락
        act["tables"]["daily_metrics"].append(
            {"trade_date": "2026-06-30", "code": "000103", "ma20": 1.0, "above_ma20": True,
             "flow_lead": "NONE", "foreign_cum5": 0})
        act["tables"]["sector_daily"][0]["rs5_top5_streak"] = 4
        res = compare_snapshots(exp, act)
        self.assertFalse(res.ok)
        cols = {(d.key, d.column) for d in res.diffs}
        self.assertIn(("2026-06-30/000101", "ma20"), cols)
        self.assertIn(("2026-06-30/000101", "above_ma20"), cols)
        self.assertIn(("2026-06-30/000102", "(행)"), cols)          # 누락 행
        self.assertIn(("2026-06-30/000103", "(행)"), cols)          # 추가 행
        self.assertIn(("2026-06-30/반도체/ALL", "rs5_top5_streak"), cols)

        text = format_diff_table(res.diffs)
        self.assertIn("테이블", text)
        self.assertIn("날짜/키", text)
        self.assertIn("컬럼", text)
        self.assertIn("daily_metrics", text)
        self.assertIn("2026-06-30/000101", text)
        self.assertIn("ma20", text)
        self.assertIn("12345.67", text)
        self.assertIn("12400", text)
        self.assertIn("+54.33", text)             # 차이(actual - expected)
        self.assertIn("above_ma20", text)
        self.assertIn("true", text)
        self.assertIn("false", text)
        self.assertIn("누락", text)
        self.assertIn("추가", text)
        self.assertIn(f"총 {len(res.diffs)}건 차이", text)
        # max_rows 제한과 말줄임
        short = format_diff_table(res.diffs, max_rows=2)
        self.assertIn("외", short)

    def test_bool_vs_int_is_not_tolerated_as_number(self):
        exp = {"meta": {}, "tables": {"x": [{"trade_date": "d", "code": "c", "flag": True}]}}
        act = {"meta": {}, "tables": {"x": [{"trade_date": "d", "code": "c", "flag": 1}]}}
        res = compare_snapshots(exp, act)
        self.assertFalse(res.ok)
        self.assertEqual(res.diffs[0].column, "flag")

    def test_missing_column_and_missing_table_detected(self):
        exp = _mini_snapshot()
        act = _mini_snapshot()
        del act["tables"]["daily_metrics"][0]["ma20"]
        del act["tables"]["sector_daily"]
        res = compare_snapshots(exp, act)
        cols = {(d.table, d.column) for d in res.diffs}
        self.assertIn(("daily_metrics", "ma20"), cols)
        self.assertIn(("sector_daily", "(테이블)"), cols)

    def test_update_snapshot_only_when_env_flag_on(self):
        snap = _mini_snapshot()
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "snap.json")
            self.assertFalse(maybe_update_snapshot(path, snap, env={}))
            self.assertFalse(os.path.exists(path))
            self.assertFalse(maybe_update_snapshot(path, snap, env={"UPDATE_SNAPSHOTS": "0"}))
            self.assertTrue(maybe_update_snapshot(path, snap, env={"UPDATE_SNAPSHOTS": "1"}))
            self.assertEqual(load_snapshot(path), snap)
            # 다시 갱신하면 내용이 바뀌고 원자적 교체(tmp 잔여물 없음)
            snap2 = copy.deepcopy(snap)
            snap2["meta"]["end_date"] = "2026-07-01"
            update_snapshot(path, snap2)
            self.assertEqual(load_snapshot(path)["meta"]["end_date"], "2026-07-01")
            self.assertEqual(sorted(os.listdir(td)), ["snap.json"])


# ══════════════════════════════════════════════════════════════════════════
# ③ 통합 — 05_compute.py 가 만든 SQL 을 PGlite에서 실제 실행해 골든과 비교
# ══════════════════════════════════════════════════════════════════════════
class TestComputeSnapshotRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            run = run_compute_sql_in_pglite()
        except unittest.SkipTest as e:
            raise unittest.SkipTest(str(e))
        cls.snapshot = run["snapshot"]
        cls.steps = run["steps"]
        cls.inserted = run["inserted"]
        cls.elapsed_ms = run["elapsed_ms"]

    def test_fixture_is_deterministic(self):
        a = compute_fixture.build_fixture()
        b = compute_fixture.build_fixture()
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertGreater(a["meta"]["n_price_rows"], 2000)

    def test_all_three_metric_steps_ran(self):
        self.assertEqual(
            [s["title"].split(" (")[0] for s in self.steps],
            ["market_daily", "sector_daily", "daily_metrics"])
        # daily_metrics STEP 이 스냅샷 창(3거래일×10종목)만 저장했는지 = affectedRows 30
        self.assertEqual(self.steps[2]["affectedRows"], 30)

    def test_snapshot_matches_golden_or_updates(self):
        path = os.environ.get("SNAPSHOT_PATH", SNAPSHOT_PATH)
        if maybe_update_snapshot(path, self.snapshot):
            return
        self.assertTrue(os.path.exists(path),
                        f"골든 스냅샷이 없습니다: {path}\n"
                        "의도한 새 기준이면 UPDATE_SNAPSHOTS=1 로 실행하세요.")
        golden = load_snapshot(path)
        res = compare_snapshots(golden, self.snapshot,
                                abs_tol=DEFAULT_ABS_TOL, rel_tol=DEFAULT_REL_TOL)
        self.assertTrue(
            res.ok,
            "05_metrics.sql 계산 결과가 골든 스냅샷과 다릅니다.\n"
            + format_diff_table(res.diffs, max_rows=80)
            + f"\n(비교 셀 {res.cells_checked:,}개 · 행 {res.rows_checked:,}개 · "
              f"abs_tol={DEFAULT_ABS_TOL}, rel_tol={DEFAULT_REL_TOL})")

    def test_snapshot_covers_core_indicators(self):
        tables = self.snapshot["tables"]
        dm = tables["daily_metrics"]
        sd = tables["sector_daily"]
        md = tables["market_daily"]
        gates = tables["v4_gates"]

        # STOCK 10종목 × 3거래일, ETF(000900)는 제외
        self.assertEqual(len(dm), 30)
        self.assertNotIn("000900", {r["code"] for r in dm})
        self.assertEqual(len(sd), 9)          # 3거래일 × 3업종(반도체·바이오·화학)
        self.assertEqual(len(md), 6)          # 3거래일 × 2시장

        last = [r for r in dm if r["trade_date"] == self.snapshot["meta"]["end_date"]]

        # 이동평균·거래대금 — 이력이 충분한 종목은 MA120 까지 채워진다
        r101 = next(r for r in last if r["code"] == "000101")
        for col in ("ma5", "ma10", "ma20", "ma60", "ma120"):
            self.assertIsNotNone(r101[col], col)
        self.assertGreaterEqual(r101["amt_ratio20"], 100.0)
        self.assertIsNotNone(r101["quarter_amt"])
        self.assertEqual(r101["data_span_days"], 270)
        self.assertEqual(r101["high_label"], "52주 신고가")

        # 신고가·거래량 폭증 플래그 (v4 조건 ②③)
        self.assertTrue(r101["is_new_high"])
        self.assertTrue(r101["is_new_high_all"])
        self.assertGreaterEqual(r101["vol_ratio20_prev"], 200.0)
        self.assertIsNotNone(r101["high_period_date"])

        # 시총 2조 이상(조건 ④) + 비개인 순매수(조건 ⑤)
        self.assertTrue(any(g["market_cap_ok_rows"] > 0 for g in gates))
        self.assertTrue(any(g["new_high_all_rows"] > 0 for g in gates))
        self.assertTrue(any(g["vol_ratio200_rows"] > 0 for g in gates))
        self.assertTrue(any(g["nonpersonal_positive_rows"] > 0 for g in gates))

        # 수급 누적·기울기·연속일·주도 주체
        self.assertIsNotNone(r101["foreign_cum5"])
        self.assertIsNotNone(r101["smart_cum20"])
        self.assertIsNotNone(r101["foreign_slope"])
        self.assertGreaterEqual(max(r["consec_both_buy"] for r in last), 2)
        self.assertGreaterEqual(max(r["consec_both_sell"] for r in last), 2)
        leads = {r["flow_lead"] for r in last}
        self.assertTrue({"FOREIGN_LEAD", "INST_LEAD", "SYNC", "DIVERGE"} & leads, leads)
        self.assertTrue({"fin_inv", "inv_trust", "pension", "pe"} &
                        {r["inst_lead_field"] for r in last})

        # 순위·개별 RS·백분위·매물대
        self.assertTrue(all(r["weight_rank"] is not None for r in last))
        self.assertTrue(any(r["rs20_pctl"] is not None for r in last))
        self.assertTrue(any(r["rs20_vs_mkt"] is not None for r in last))
        self.assertTrue(any(r["above_high_supply_eok"] not in (None, 0) for r in last))

        # 업종: sector_override 로 000303 이 화학→바이오로 이동(바이오 4종목),
        # 화학은 2종목(<3)이라 랭킹 제외(rs20/rs_rank NULL)
        by_sector = {r["sector"]: r for r in sd if r["trade_date"] == self.snapshot["meta"]["end_date"]}
        self.assertEqual(by_sector["바이오"]["stock_count"], 4)
        self.assertEqual(by_sector["화학"]["stock_count"], 2)
        self.assertIsNone(by_sector["화학"]["rs20"])
        self.assertIsNone(by_sector["화학"]["rs_rank"])
        for sec in ("반도체", "바이오"):
            self.assertIsNotNone(by_sector[sec]["rs20"], sec)
            self.assertIsNotNone(by_sector[sec]["rs_rank"], sec)
            self.assertIsNotNone(by_sector[sec]["rs5"], sec)
        ranked = sorted((r for r in by_sector.values() if r["rs_rank"] is not None),
                        key=lambda r: r["rs_rank"])
        self.assertEqual([r["rs_rank"] for r in ranked], [1, 2])
        self.assertGreaterEqual(ranked[0]["rs20"], ranked[1]["rs20"])
        self.assertGreaterEqual(max(r["rs5_top5_streak"] for r in sd), 1)

        # 시장 레짐 3종 모두 등장(픽스처가 지수/수급을 그렇게 구성)
        regimes = {r["regime"] for r in md}
        self.assertEqual(regimes, {"RISK_ON", "NEUTRAL", "RISK_OFF"})

    def test_calculation_regression_is_caught_with_diff_table(self):
        """05_metrics.sql 계산식이 한 글자라도 틀어지면 실제로 diff 리포트가 잡아낸다."""
        path = os.environ.get("SNAPSHOT_PATH", SNAPSHOT_PATH)
        if not os.path.exists(path):
            self.skipTest("골든 스냅샷 없음")
        golden = load_snapshot(path)

        def break_amt_ratio(steps):
            out, hit = [], 0
            for title, sql in steps:
                # amt_ratio20 반올림 자리를 2→0으로 바꾸는 회귀를 주입
                new_sql = sql.replace("round(trade_amount / amt_avg20 * 100, 2)",
                                      "round(trade_amount / amt_avg20 * 100, 0)")
                if new_sql != sql:
                    hit += 1
                out.append((title, new_sql))
            self.assertEqual(hit, 1, "회귀 주입 지점(amt_ratio20 반올림)을 찾지 못함")
            return out

        broken = run_compute_sql_in_pglite(mutate_steps=break_amt_ratio)["snapshot"]
        res = compare_snapshots(golden, broken)
        self.assertFalse(res.ok, "주입한 회귀를 잡아내지 못했다")
        bad_cols = {d.column for d in res.diffs}
        self.assertIn("amt_ratio20", bad_cols)
        self.assertTrue(all(d.table == "daily_metrics" for d in res.diffs if d.column == "amt_ratio20"))
        report = format_diff_table(res.diffs, max_rows=40)
        first = next(d for d in res.diffs if d.column == "amt_ratio20")
        self.assertIn("daily_metrics", report)
        self.assertIn(first.key, report)          # 날짜/종목
        self.assertIn("amt_ratio20", report)      # 컬럼
        self.assertIn("차이", report)
        self.assertIn(f"총 {len(res.diffs)}건 차이", report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
