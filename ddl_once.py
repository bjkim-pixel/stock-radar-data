"""테이블 구조 준비 SQL을 '필요할 때만' 실행하는 도우미 (2026-12-11).

예전에는 엔진/수집 스크립트가 돌 때마다 `alter table ... add column if not exists`
같은 준비 SQL을 매번 실행했음. 컬럼이 이미 있어도 ALTER는 테이블 전체 잠금을
잡기 때문에, 화면이 stocks 등을 읽는 중이면 최대 1분 넘게 기다리고 그동안 다른
읽기까지 막혔음. 또 구조 변경이 일어날 때마다 API 서버가 스키마를 다시 읽음.

여기서는 SQL 파일 안의 create table / create index / add column 대상이 이미
모두 있으면 파일 실행을 건너뜀. 하나라도 없으면 예전처럼 파일 전체를 실행함.
"""
import re

_TABLE = re.compile(r"create\s+table\s+if\s+not\s+exists\s+(?:public\.)?(\w+)", re.I)
_INDEX = re.compile(r"create\s+(?:unique\s+)?index\s+if\s+not\s+exists\s+(\w+)", re.I)
_ALTER = re.compile(r"alter\s+table\s+(?:public\.)?(\w+)\s+((?:add\s+column\s+if\s+not\s+exists[^;]*?))(?:;|$)", re.I | re.S)
_COL = re.compile(r"add\s+column\s+if\s+not\s+exists\s+(\w+)", re.I)


def _strip_comments(sql):
    return re.sub(r"--[^\n]*", "", sql)


def setup_needed(cur, sql):
    """sql이 만들려는 테이블·인덱스·컬럼 중 하나라도 없으면 True."""
    sql = _strip_comments(sql)
    for name in set(_TABLE.findall(sql)) | set(_INDEX.findall(sql)):
        cur.execute("select to_regclass(%s)", ("public." + name,))
        if cur.fetchone()[0] is None:
            return True
    for table, body in _ALTER.findall(sql):
        for col in _COL.findall(body):
            cur.execute(
                "select 1 from information_schema.columns "
                "where table_schema='public' and table_name=%s and column_name=%s",
                (table, col),
            )
            if cur.fetchone() is None:
                return True
    return False


def run_setup_once(cur, sql):
    """필요할 때만 준비 SQL 실행. 실행했으면 True."""
    if setup_needed(cur, sql):
        cur.execute(sql)
        return True
    return False
