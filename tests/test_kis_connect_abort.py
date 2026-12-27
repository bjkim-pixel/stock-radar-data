# -*- coding: utf-8 -*-
"""kis_http 연속 연결 실패 조기 중단 단위 테스트 (2026-12-24, draft PR 용).

실행: 레포 루트에서  python3 -m unittest tests.test_kis_connect_abort -v

검증하는 것
  1) ConnectTimeout·ConnectionError(연결 자체 불가)가 연속 K회면 ask_retry()(→ kis_retry.yml) 를 부르고 종료코드 3으로 끝난다.
  2) 임계치는 기본 5, KIS_CONNECT_ABORT_AFTER 환경변수로 조정.
  3) 정상 응답(200 뿐 아니라 404·500·rt_cd 오류 응답 포함)을 받으면 연속 횟수가 0으로 초기화된다.
  4) ReadTimeout 등 비연결 오류는 연속 횟수에 들어가지 않아 조기 중단이 나지 않는다.
  5) 03_daily_collect.py 가 kis_http 를 쓰고(requests.get 이 kis_http.get 으로 바뀜), 실제 수집 함수에서도 조기 중단이 걸린다.
"""
import importlib.util
import json
import os
import sys
import types
import unittest
from unittest import mock

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import kis_http

KIS_URL = f"https://{kis_http.KIS}:9443/uapi/domestic-stock/v1/quotations/inquire-price"


class _AbortExit(BaseException):
    """테스트에서 os._exit(3) 대신 던지는 예외."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class _Resp:
    def __init__(self, status=200, content=b'{"rt_cd":"0","output":{"stck_prpr":"100"}}'):
        self.status_code = status
        self.content = content

    def json(self):
        return json.loads(self.content.decode("utf-8"))


def _ct(msg="Connection to openapi.koreainvestment.com timed out. (connect timeout=8)"):
    return requests.exceptions.ConnectTimeout(msg)


class _KisHttpBase(unittest.TestCase):
    def setUp(self):
        self._saved_env = os.environ.copy()
        os.environ["KIS_CONNECT_ABORT_AFTER"] = "3"
        self._reset()
        self.exit_codes, self.retry_calls = [], []

        def fake_die(code):
            self.exit_codes.append(code)
            raise _AbortExit(code)

        def fake_retry():
            self.retry_calls.append(True)
            return True

        self._patches = [
            mock.patch.object(kis_http, "_die", side_effect=fake_die),
            mock.patch.object(kis_http, "ask_retry", side_effect=fake_retry),
            mock.patch.object(kis_http._rate[kis_http.KIS], "wait", return_value=None),
            mock.patch.object(kis_http._rate[kis_http.DART], "wait", return_value=None),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        os.environ.clear()
        os.environ.update(self._saved_env)
        self._reset()   # atexit 의 _bye 가 kis_down() 으로 오해하지 않게

    @staticmethod
    def _reset():
        with kis_http._stl:
            kis_http._st.update({"fail": 0, "conn_fail": 0, "aborting": False, "probe": 0.0, "calls": 0})

    def _get(self):
        return kis_http.get(KIS_URL, headers={}, timeout=10)


class ConnectAbortTest(_KisHttpBase):
    def test_connect_timeout_streak_aborts_at_threshold(self):
        calls = []

        def fake_get(url, **kw):
            calls.append(kw.get("timeout"))
            raise _ct()

        with mock.patch.object(kis_http._ses, "get", side_effect=fake_get):
            for _ in range(2):
                with self.assertRaises(requests.exceptions.ConnectTimeout):
                    self._get()
                self.assertEqual(self.exit_codes, [])
            with self.assertRaises(_AbortExit) as cm:
                self._get()

        self.assertEqual(cm.exception.code, 3)
        self.assertEqual(self.exit_codes, [3])
        self.assertEqual(len(self.retry_calls), 1)          # kis_retry.yml 요청은 한 번만
        self.assertEqual(kis_http._st["conn_fail"], 3)
        self.assertEqual(calls[0], (8, 10))                 # 연결 타임아웃은 8초로 줄여 시도

    def test_connection_error_also_counts_as_connect_failure(self):
        # DNS 실패·연결 거부 등 ConnectionError 도 '연결 자체 불가' → 연속 횟수에 센다
        with mock.patch.object(kis_http._ses, "get", side_effect=requests.exceptions.ConnectionError("Name or service not known")):
            for _ in range(2):
                with self.assertRaises(requests.exceptions.ConnectionError):
                    self._get()
            with self.assertRaises(_AbortExit) as cm:
                self._get()
        self.assertEqual(cm.exception.code, 3)
        self.assertEqual(len(self.retry_calls), 1)

    def test_read_timeout_is_ignored(self):
        with mock.patch.object(kis_http._ses, "get", side_effect=requests.exceptions.ReadTimeout("Read timed out. (read timeout=10)")):
            for _ in range(5):
                with self.assertRaises(requests.exceptions.ReadTimeout):
                    self._get()
        self.assertEqual(kis_http._st["conn_fail"], 0)
        self.assertEqual(self.exit_codes, [])
        self.assertEqual(self.retry_calls, [])

    def test_many_read_timeouts_never_trigger_connect_abort(self):
        # 10연속이면 기존 DOWN_AFTER(빠른 실패)는 켜지지만(그 뒤 호출은 합성 ConnectionError),
        # 그 합성 오류도 연결 실패 횟수에 넣지 않으므로 새 조기 중단은 나지 않는다
        with mock.patch.object(kis_http._ses, "get", side_effect=requests.exceptions.ReadTimeout("slow")):
            for _ in range(14):
                with self.assertRaises(requests.exceptions.RequestException):
                    self._get()
        self.assertTrue(kis_http.kis_down())
        self.assertEqual(kis_http._st["conn_fail"], 0)
        self.assertEqual(self.exit_codes, [])
        self.assertEqual(self.retry_calls, [])

    def test_http_response_resets_streak(self):
        seq = iter([_ct("t1"), _ct("t2"), _Resp(200), _ct("t3"), _ct("t4")])

        def fake_get(url, **kw):
            x = next(seq)
            if isinstance(x, Exception):
                raise x
            return x

        with mock.patch.object(kis_http._ses, "get", side_effect=fake_get):
            for _ in range(2):
                with self.assertRaises(requests.exceptions.ConnectTimeout):
                    self._get()
            self.assertEqual(kis_http._st["conn_fail"], 2)
            r = self._get()
            self.assertEqual(r.status_code, 200)
            self.assertEqual(kis_http._st["conn_fail"], 0)   # 정상 응답 → 연속 횟수 초기화
            self.assertEqual(kis_http._st["fail"], 0)
            for _ in range(2):
                with self.assertRaises(requests.exceptions.ConnectTimeout):
                    self._get()
        # 앞의 2회 + 뒤의 2회 = 4회여도 '연속' 3회가 아니므로 중단하지 않는다
        self.assertEqual(self.exit_codes, [])
        self.assertEqual(kis_http._st["conn_fail"], 2)

    def test_http_error_response_also_counts_as_connected_and_resets(self):
        # 404·500·API 업무 오류 응답도 연결은 된 것 → 연속 횟수 초기화, 조기 중단 아님
        cases = [(404, b"not found"), (500, b"server error"), (200, b'{"rt_cd":"2","msg1":"NOT FOUND"}')]
        for status, content in cases:
            with self.subTest(status=status):
                self._reset()
                seq = iter([_ct("t1"), _ct("t2"), _Resp(status, content), _ct("t3"), _ct("t4")])

                def fake_get(url, **kw):
                    x = next(seq)
                    if isinstance(x, Exception):
                        raise x
                    return x

                with mock.patch.object(kis_http._ses, "get", side_effect=fake_get):
                    for _ in range(2):
                        with self.assertRaises(requests.exceptions.ConnectTimeout):
                            self._get()
                    r = self._get()
                    self.assertEqual(r.status_code, status)
                    self.assertEqual(kis_http._st["conn_fail"], 0)
                    for _ in range(2):
                        with self.assertRaises(requests.exceptions.ConnectTimeout):
                            self._get()
                self.assertEqual(self.exit_codes, [])

    def test_default_threshold_is_5_and_env_can_change_it(self):
        os.environ.pop("KIS_CONNECT_ABORT_AFTER", None)
        self.assertEqual(kis_http.connect_abort_after(), 5)
        os.environ["KIS_CONNECT_ABORT_AFTER"] = "abc"      # 잘못된 값이면 기본값
        self.assertEqual(kis_http.connect_abort_after(), 5)
        os.environ["KIS_CONNECT_ABORT_AFTER"] = "2"
        self.assertEqual(kis_http.connect_abort_after(), 2)

        os.environ.pop("KIS_CONNECT_ABORT_AFTER", None)
        with mock.patch.object(kis_http._ses, "get", side_effect=_ct()):
            for _ in range(4):
                with self.assertRaises(requests.exceptions.ConnectTimeout):
                    self._get()
            self.assertEqual(self.exit_codes, [])
            with self.assertRaises(_AbortExit) as cm:
                self._get()                                # 5번째에서 중단
        self.assertEqual(cm.exception.code, 3)

    def test_only_one_thread_fires_abort_and_retry(self):
        # 임계치에 동시에 닿아도 요청·알림은 한 번만(aborting 깃발)
        kis_http._connect_failed(_ct())                    # 1
        kis_http._connect_failed(_ct())                    # 2
        self.assertEqual(self.exit_codes, [])
        with self.assertRaises(_AbortExit):
            kis_http._connect_failed(_ct())                # 3 → 조기 중단
        self.assertEqual(self.exit_codes, [3])
        # 다른 스레드가 그 뒤에 또 실패를 보고해도 조용히 돌아간다 — 추가 요청·종료 없음
        kis_http._connect_failed(_ct())                    # 4
        kis_http._connect_failed(_ct())                    # 5
        self.assertEqual(len(self.retry_calls), 1)
        self.assertEqual(self.exit_codes, [3])


class AskRetryTest(unittest.TestCase):
    def _fake_pg(self, executed):
        fake_pg = types.ModuleType("psycopg2")

        class FakeCur:
            def execute(self, sql, params):
                executed.append((sql, params))

        class FakeCon:
            autocommit = False

            def cursor(self):
                return FakeCur()

            def close(self):
                pass

        fake_pg.connect = lambda db, connect_timeout=15: FakeCon()
        return fake_pg

    def test_ask_retry_dispatches_kis_retry_with_run_id(self):
        executed = []
        env = {"GITHUB_RUN_ID": "51532449734", "GITHUB_RUN_ATTEMPT": "1", "SUPABASE_DB_URL": "postgres://test/db"}
        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.dict(sys.modules, {"psycopg2": self._fake_pg(executed)}):
            self.assertTrue(kis_http.ask_retry())
        self.assertEqual(len(executed), 1)
        sql, params = executed[0]
        self.assertIn("gh_dispatch('kis_retry.yml'", sql)
        self.assertEqual(json.loads(params[0]), {"run_id": "51532449734"})

    def test_ask_retry_stops_after_second_attempt(self):
        executed = []
        env = {"GITHUB_RUN_ID": "51532449734", "GITHUB_RUN_ATTEMPT": "3", "SUPABASE_DB_URL": "postgres://test/db"}
        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.dict(sys.modules, {"psycopg2": self._fake_pg(executed)}):
            self.assertFalse(kis_http.ask_retry())
        self.assertEqual(executed, [])

    def test_ask_retry_does_nothing_without_run_id(self):
        executed = []
        env = {"GITHUB_RUN_ID": "", "SUPABASE_DB_URL": "postgres://test/db"}
        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.dict(sys.modules, {"psycopg2": self._fake_pg(executed)}):
            self.assertFalse(kis_http.ask_retry())
        self.assertEqual(executed, [])


def _load_daily_collect():
    """psycopg2 가 없는 환경에서도 03_daily_collect.py 를 불러올 수 있게 가짜 모듈을 넣고 exec."""
    if "psycopg2" not in sys.modules:
        pg = types.ModuleType("psycopg2")
        extras = types.ModuleType("psycopg2.extras")
        extras.execute_values = lambda *a, **k: None
        pg.extras = extras
        sys.modules["psycopg2"] = pg
        sys.modules["psycopg2.extras"] = extras
    path = os.path.join(ROOT, "03_daily_collect.py")
    spec = importlib.util.spec_from_file_location("daily_collect_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DailyCollectWiringTest(_KisHttpBase):
    @classmethod
    def setUpClass(cls):
        cls._env = os.environ.copy()
        cls._argv = list(sys.argv)
        os.environ.update({"KIS_APP_KEY": "test-key", "KIS_APP_SECRET": "test-secret",
                           "SUPABASE_DB_URL": "postgres://localhost/none"})
        sys.argv = ["03_daily_collect.py", "20261224"]     # 날짜 지정 → 장 마감 전 시간 제한 건너뜀
        cls.dc = _load_daily_collect()

    @classmethod
    def tearDownClass(cls):
        sys.argv = cls._argv
        os.environ.clear()
        os.environ.update(cls._env)

    def test_daily_collect_uses_shared_kis_http(self):
        self.assertIs(self.dc.requests.get, kis_http.get)

    def test_fetch_price_aborts_after_consecutive_connect_timeouts(self):
        with mock.patch.object(kis_http._ses, "get", side_effect=_ct()):
            with self.assertRaises(_AbortExit) as cm:
                self.dc.fetch_price("tok", "005930")        # 재시도 2회 포함 시도 3번 → 임계치 3 도달
        self.assertEqual(cm.exception.code, 3)
        self.assertEqual(self.exit_codes, [3])
        self.assertEqual(len(self.retry_calls), 1)

    def test_fetch_price_read_timeout_returns_none_without_abort(self):
        with mock.patch.object(kis_http._ses, "get", side_effect=requests.exceptions.ReadTimeout("read timed out")):
            self.assertIsNone(self.dc.fetch_price("tok", "005930"))
        self.assertEqual(self.exit_codes, [])
        self.assertEqual(self.retry_calls, [])
        self.assertEqual(kis_http._st["conn_fail"], 0)

    def test_fetch_price_response_resets_connect_streak(self):
        os.environ["KIS_CONNECT_ABORT_AFTER"] = "4"
        seq = iter([_ct("t1"), _ct("t2"), _Resp(200), _ct("t3"), _ct("t4"), _ct("t5")])

        def fake_get(url, **kw):
            x = next(seq)
            if isinstance(x, Exception):
                raise x
            return x

        with mock.patch.object(kis_http._ses, "get", side_effect=fake_get):
            # 1번째 호출: CT, CT → 세 번째 시도에서 정상 응답 → 연속 0으로 초기화
            self.assertEqual(self.dc.fetch_price("tok", "005930"), {"stck_prpr": "100"})
            self.assertEqual(kis_http._st["conn_fail"], 0)
            # 2번째 호출: CT 3번 연속 → 합 5번이지만 '연속' 3 < 4 → 중단 없음
            self.assertIsNone(self.dc.fetch_price("tok", "005930"))
        self.assertEqual(self.exit_codes, [])
        self.assertEqual(kis_http._st["conn_fail"], 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
