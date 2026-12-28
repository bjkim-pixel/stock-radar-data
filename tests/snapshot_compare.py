# -*- coding: utf-8 -*-
"""Tablasco식 스냅샷 비교·diff 리포트 유틸리티.

골든 스냅샷(JSON)과 실제 계산 결과를 행(row) 단위로 맞춰 비교하고,
어긋난 셀을 표 형태로 정리한다. 외부 의존성 없음(표준 라이브러리만).

스냅샷 형태
  {"meta": {...}, "tables": {"<테이블>": [ {열: 값, ...}, ... ], ...}}

행 식별 키는 각 테이블의 키 열 조합이며, 기본값은 아래 KEY_COLUMNS 이다
(market_daily: trade_date+market, sector_daily: trade_date+sector+market,
 daily_metrics: trade_date+code, v4_gates: 단일 행).
"""
import json
import math
import os
import unicodedata
from dataclasses import dataclass, field

DEFAULT_KEY_COLUMNS = {
    "market_daily": ("trade_date", "market"),
    "sector_daily": ("trade_date", "sector", "market"),
    "daily_metrics": ("trade_date", "code"),
    "v4_gates": (),
}

DEFAULT_ABS_TOL = 1e-6
DEFAULT_REL_TOL = 1e-9


@dataclass
class Diff:
    table: str
    key: str
    column: str
    expected: object
    actual: object
    delta: object = None      # 숫자 차이(actual - expected), 숫자가 아니면 None
    note: str = ""

    def as_dict(self):
        d = {"table": self.table, "key": self.key, "column": self.column,
             "expected": self.expected, "actual": self.actual, "delta": self.delta}
        if self.note:
            d["note"] = self.note
        return d


@dataclass
class CompareResult:
    diffs: list = field(default_factory=list)
    cells_checked: int = 0
    rows_checked: int = 0

    @property
    def ok(self):
        return not self.diffs


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _row_key(row, key_cols):
    if not key_cols:
        return "-"
    return "/".join(str(row.get(c)) for c in key_cols)


def _values_equal(exp, act, abs_tol, rel_tol):
    """(같은가, 차이값) — bool/NULL 은 엄격히, 숫자는 허용 오차로 비교한다."""
    if exp is None or act is None:
        return exp is act, None
    if isinstance(exp, bool) or isinstance(act, bool):
        if isinstance(exp, bool) and isinstance(act, bool):
            return exp == act, None
        return False, None       # true vs 1 같은 타입 혼동은 오차가 아니라 오류
    if _is_number(exp) and _is_number(act):
        delta = act - exp
        if math.isclose(act, exp, rel_tol=rel_tol, abs_tol=abs_tol):
            return True, delta
        return False, delta
    if isinstance(exp, (int, float)) or isinstance(act, (int, float)):
        return False, None
    return exp == act, None


def compare_snapshots(expected, actual, abs_tol=DEFAULT_ABS_TOL, rel_tol=DEFAULT_REL_TOL,
                      key_columns=None):
    """골든(expected)과 실제(actual) 스냅샷을 비교해 Diff 목록을 돌려준다.

    - 공통 열: 허용 오차(abs_tol/rel_tol)로 비교
    - expected 에만 있는 열: 실제에서 누락된 열로 기록 (열이 사라진 회귀)
    - actual 에만 있는 열: 기록하지 않음(추가 열은 회귀가 아님)
    - 행 누락/추가: column='(행)' 으로 기록
    """
    key_columns = key_columns or DEFAULT_KEY_COLUMNS
    res = CompareResult()

    exp_meta, act_meta = expected.get("meta", {}), actual.get("meta", {})
    for col in sorted(set(exp_meta) | set(act_meta)):
        res.cells_checked += 1
        ok, delta = _values_equal(exp_meta.get(col), act_meta.get(col), abs_tol, rel_tol)
        if not ok:
            res.diffs.append(Diff("(meta)", "-", col, exp_meta.get(col),
                                  act_meta.get(col), delta))

    exp_tables, act_tables = expected.get("tables", {}), actual.get("tables", {})
    for table in sorted(set(exp_tables) | set(act_tables)):
        if table not in act_tables:
            res.diffs.append(Diff(table, "-", "(테이블)", f"{len(exp_tables[table])}행", "없음",
                                  note="스냅샷 테이블 누락"))
            continue
        if table not in exp_tables:
            continue
        key_cols = key_columns.get(table, ("trade_date", "code"))
        exp_rows = {_row_key(r, key_cols): r for r in exp_tables[table]}
        act_rows = {_row_key(r, key_cols): r for r in act_tables[table]}

        for key in sorted(set(exp_rows) - set(act_rows)):
            res.diffs.append(Diff(table, key, "(행)", "있음", "누락", note="실제 결과에 행 없음"))
        for key in sorted(set(act_rows) - set(exp_rows)):
            res.diffs.append(Diff(table, key, "(행)", "없음", "추가", note="골든에 없는 새 행"))

        for key in sorted(set(exp_rows) & set(act_rows)):
            e_row, a_row = exp_rows[key], act_rows[key]
            res.rows_checked += 1
            for col in sorted(e_row):
                res.cells_checked += 1
                exp_v = e_row[col]
                if col not in a_row:
                    res.diffs.append(Diff(table, key, col, exp_v, "없음", note="실제 결과에서 열 누락"))
                    continue
                act_v = a_row[col]
                ok, delta = _values_equal(exp_v, act_v, abs_tol, rel_tol)
                if not ok:
                    res.diffs.append(Diff(table, key, col, exp_v, act_v, delta))
    return res


def _display_width(s):
    w = 0
    for ch in str(s):
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return w


def _pad(s, width, align="left"):
    s = str(s)
    gap = max(0, width - _display_width(s))
    return (" " * gap + s) if align == "right" else (s + " " * gap)


def _fmt(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if v != 0 and (abs(v) < 1e-4 or abs(v) >= 1e9):
            return f"{v:.6g}"
        return f"{v:.6f}".rstrip("0").rstrip(".") if "." in f"{v:.6f}" else str(v)
    return str(v)


def format_diff_table(diffs, max_rows=50, extra_note=""):
    """Diff 목록을 고정폭 표(날짜/종목·키/컬럼/기대/실제/차이)로 만든다."""
    if not diffs:
        return "✅ 스냅샷 차이 없음" + (f" — {extra_note}" if extra_note else "")
    headers = ["#", "테이블", "날짜/키", "컬럼", "기대", "실제", "차이"]
    rows = []
    for i, d in enumerate(diffs[:max_rows], 1):
        if d.delta is not None and _is_number(d.delta):
            delta = f"{d.delta:+.6g}"
        elif d.note:
            delta = d.note
        else:
            delta = "불일치"
        rows.append([str(i), d.table, d.key, d.column, _fmt(d.expected), _fmt(d.actual), delta])
    widths = [len(h) for h in headers]
    for r in rows:
        for i, c in enumerate(r):
            widths[i] = max(widths[i], _display_width(c))
    line = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    out = [line]
    out.append("| " + " | ".join(_pad(h, widths[i]) for i, h in enumerate(headers)) + " |")
    out.append(line)
    for r in rows:
        out.append("| " + " | ".join(_pad(c, widths[i], "right" if i in (0, 6) else "left")
                                     for i, c in enumerate(r)) + " |")
    out.append(line)
    if len(diffs) > max_rows:
        out.append(f"... 외 {len(diffs) - max_rows}건 (총 {len(diffs)}건)")
    else:
        out.append(f"총 {len(diffs)}건 차이" + (f" — {extra_note}" if extra_note else ""))
    return "\n".join(out)


def update_snapshot(path, snapshot):
    """골든 스냅샷 파일을 갱신한다(원자적 쓰기)."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    os.replace(tmp, path)
    return path


def maybe_update_snapshot(path, snapshot, env=None):
    """UPDATE_SNAPSHOTS=1 이면 골든을 갱신하고 True, 아니면 False."""
    env = os.environ if env is None else env
    if str(env.get("UPDATE_SNAPSHOTS", "")).strip().lower() in ("1", "true", "yes", "on"):
        update_snapshot(path, snapshot)
        return True
    return False


def load_snapshot(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)
