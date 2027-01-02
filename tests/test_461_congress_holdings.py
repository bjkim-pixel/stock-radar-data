# -*- coding: utf-8 -*-
"""461_congress_holdings.py 후속 개선 단위 테스트 (2027-01-01).

실행: 레포 루트에서  python3 -m unittest tests.test_461_congress_holdings -v

검증하는 것
  1) 빈 커밋 방지 — as_of·generated_at 같은 실행 시각 메타만 다른 JSON 은 '같은 공시 본문'으로 본다.
     보유·PTR·수치가 하나라도 달라지면 '다른 본문'. 내용이 같은 파일은 다시 쓰지 않는다.
  2) OCR fallback 분기 — 텍스트 레이어가 있는 쪽은 OCR 하지 않고, 비어/짧은(스캔) 쪽만 OCR 한다.
  3) tesseract 미설치·시간초과·쪽 수 제한에서도 예외 없이 건너뛰고(graceful) 카운터만 올린다.
  4) OCR TSV → pymupdf words 좌표 변환(pt) 과 줄 텍스트 조립.
  5) 스캔 종이 서식 머리글 판별(ptr_header_kind)과 OCR 날짜 토큰 정리(ptr_date_iso).
"""
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest

try:
    import pymupdf
except ImportError:  # 구버전 이름
    try:
        import fitz as pymupdf
    except ImportError:
        # 461_congress_holdings.py 는 PDF 파싱에 pymupdf 가 필수다. CI 스냅샷 테스트처럼
        # pymupdf 를 설치하지 않는 곳(requests 만 설치)에서는 이 모듈 전체를 건너뛴다.
        raise unittest.SkipTest("pymupdf 미설치 — 461 의회 보유주식 PDF/OCR 테스트 건너뜀")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_spec = importlib.util.spec_from_file_location("congress461", os.path.join(ROOT, "461_congress_holdings.py"))
cg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cg)


def _reset_ocr(monkeypatch_bin=None):
    cg._OCR_BIN = monkeypatch_bin
    cg._OCR_WARNED.clear()
    for k in cg.OCR_STATS:
        cg.OCR_STATS[k] = 0 if k != "seconds" else 0.0


def _fake_tesseract(dirpath, body):
    p = os.path.join(dirpath, "fake_tesseract")
    with open(p, "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env python3\n" + textwrap.dedent(body))
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return p


def _blank_and_text_pdf(path):
    """1쪽=텍스트 있음, 2쪽=텍스트 없음(스캔 흉내) 인 PDF"""
    d = pymupdf.open()
    p1 = d.new_page(width=612, height=792)
    p1.insert_text((72, 100), "FULL ASSET NAME / TYPE OF TRANSACTION / Owner Asset Notification Amount "
                              "enough text layer characters to skip OCR on this page")
    d.new_page(width=612, height=792)
    d.save(path)
    d.close()


class EmptyCommitGuardTest(unittest.TestCase):
    def test_meta_only_change_is_not_a_content_change(self):
        old = {"as_of": "2027-01-01", "generated_at": "2027-01-01T01:00:00Z",
               "people": [{"id": "pelosi", "net_worth_est": 123}], "source": {"index_years": [2026, 2025]}}
        new = json.loads(json.dumps(old))
        new["as_of"] = "2027-01-02"
        new["generated_at"] = "2027-01-02T01:00:00Z"
        self.assertTrue(cg.same_disclosure_content(old, new))

    def test_any_data_change_is_a_content_change(self):
        old = {"as_of": "2027-01-01", "generated_at": "x", "people": [{"id": "pelosi", "net_worth_est": 123}]}
        new = json.loads(json.dumps(old))
        new["people"][0]["net_worth_est"] = 124
        self.assertFalse(cg.same_disclosure_content(old, new))

    def test_missing_or_non_dict_previous_file_means_write(self):
        self.assertFalse(cg.same_disclosure_content(None, {"as_of": "x", "people": []}))
        self.assertFalse(cg.same_disclosure_content([], {"people": []}))

    def test_write_text_if_changed_skips_identical(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "out.json")
            self.assertTrue(cg.write_text_if_changed(p, '{"a":1}'))
            self.assertFalse(cg.write_text_if_changed(p, '{"a":1}'))
            self.assertTrue(cg.write_text_if_changed(p, '{"a":2}'))
            with open(p, encoding="utf-8") as f:
                self.assertEqual(f.read(), '{"a":2}')


class OcrFallbackTest(unittest.TestCase):
    def setUp(self):
        self._orig_bin = cg._OCR_BIN
        self._orig_timeout = cg.OCR_PAGE_TIMEOUT
        self._orig_max = cg.OCR_MAX_PAGES
        self._orig_run = cg.OCR_RUN_MAX_PAGES

    def tearDown(self):
        cg._OCR_BIN = self._orig_bin
        cg.OCR_PAGE_TIMEOUT = self._orig_timeout
        cg.OCR_MAX_PAGES = self._orig_max
        cg.OCR_RUN_MAX_PAGES = self._orig_run
        cg._OCR_WARNED.clear()

    def _tsv(self, rows):
        head = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        return head + "".join("\t".join(r) + "\n" for r in rows)

    def test_parse_ocr_tsv_scales_to_pdf_points_and_groups_lines(self):
        tsv = self._tsv([
            ["5", "1", "1", "1", "1", "1", "100", "200", "60", "20", "95", "HELLO"],
            ["5", "1", "1", "1", "1", "2", "170", "200", "50", "20", "90", "WORLD"],
            ["5", "1", "1", "1", "2", "1", "100", "240", "40", "20", "80", "NEXT"],
            ["5", "1", "1", "1", "2", "2", "150", "240", "40", "20", "5", "noise"],   # 낮은 신뢰도 → 버림
        ])
        rect = pymupdf.Rect(0, 0, 612, 792)
        res = cg._parse_ocr_tsv(tsv, rect, 612 * 3, 792 * 3)   # 300dpi ≈ 3 배 픽셀
        self.assertEqual([w[4] for w in res.words], ["HELLO", "WORLD", "NEXT"])
        self.assertAlmostEqual(res.words[0][0], 100 / 3, places=3)   # px → pt
        self.assertEqual(res.text.splitlines(), ["HELLO WORLD", "NEXT"])

    def test_text_page_is_not_ocred_but_blank_page_falls_back(self):
        with tempfile.TemporaryDirectory() as td:
            pdf = os.path.join(td, "doc.pdf")
            _blank_and_text_pdf(pdf)
            tsv = self._tsv([["5", "1", "1", "1", "1", "1", "100", "200", "60", "20", "95", "OCRWORD"]])
            fake = _fake_tesseract(td, f"""
                import sys
                sys.stdout.write({tsv!r})
            """)
            _reset_ocr(fake)
            doc = cg.open_pdf(pdf)
            p1, p2 = doc[0], doc[1]
            self.assertIn("FULL ASSET NAME", p1.get_text())
            self.assertFalse(p1.used_ocr)
            self.assertIn("OCRWORD", p2.get_text())
            self.assertTrue(p2.used_ocr)
            self.assertEqual(doc.ocr_used, 1)
            self.assertEqual(cg.OCR_STATS["pages"], 1)

    def test_missing_tesseract_is_graceful(self):
        _reset_ocr(None)
        orig = cg.tesseract_cmd
        cg.tesseract_cmd = lambda: ""
        try:
            doc = object.__new__(cg.PdfDoc)
            doc.ocr_used, doc.name, doc._cap_warned, doc._budget_warned = 0, "x.pdf", False, False
            self.assertIsNone(doc.ocr_page(None, 1))
            self.assertEqual(cg.OCR_STATS["skipped"], 1)
            self.assertEqual(cg.OCR_STATS["failed"], 0)
        finally:
            cg.tesseract_cmd = orig

    def test_ocr_timeout_is_graceful(self):
        with tempfile.TemporaryDirectory() as td:
            pdf = os.path.join(td, "doc.pdf")
            _blank_and_text_pdf(pdf)
            fake = _fake_tesseract(td, """
                import time
                time.sleep(5)
            """)
            _reset_ocr(fake)
            cg.OCR_PAGE_TIMEOUT = 0.3
            doc = cg.open_pdf(pdf)
            self.assertEqual(doc[1].get_text(), "")
            self.assertEqual(cg.OCR_STATS["failed"], 1)
            self.assertEqual(cg.OCR_STATS["pages"], 0)

    def test_page_cap_skips_without_error(self):
        with tempfile.TemporaryDirectory() as td:
            pdf = os.path.join(td, "doc.pdf")
            _blank_and_text_pdf(pdf)
            fake = _fake_tesseract(td, "pass\n")
            _reset_ocr(fake)
            cg.OCR_MAX_PAGES = 0
            doc = cg.open_pdf(pdf)
            self.assertEqual(doc[1].get_text(), "")
            self.assertEqual(cg.OCR_STATS["skipped"], 1)
            self.assertEqual(cg.OCR_STATS["pages"], 0)

    def test_ocr_bad_exit_is_graceful(self):
        with tempfile.TemporaryDirectory() as td:
            pdf = os.path.join(td, "doc.pdf")
            _blank_and_text_pdf(pdf)
            fake = _fake_tesseract(td, """
                import sys
                sys.stderr.write("boom")
                sys.exit(1)
            """)
            _reset_ocr(fake)
            doc = cg.open_pdf(pdf)
            self.assertEqual(doc[1].get_text(), "")
            self.assertEqual(cg.OCR_STATS["failed"], 1)


class PtrHelperTest(unittest.TestCase):
    def _lines(self, rows):
        return [(i * 10.0, [(0.0, 0.0, 0.0, 0.0, t, 0, 0, 0) for t in r]) for i, r in enumerate(rows)]

    def test_ptr_header_kind(self):
        self.assertEqual(cg.ptr_header_kind(self._lines([["Owner", "Asset", "Date", "Notification", "Amount"]])), "efile")
        paper = self._lines([["FULL", "ASSET", "NAME", "TYPE", "OF", "TRANS", "ACTION"], ["AMOUNT", "OF", "TRANSACTION"]])
        self.assertEqual(cg.ptr_header_kind([(5.0, [(0, 0, 0, 0, "UNITED", 0, 0, 0), (30, 0, 0, 0, "STATES", 0, 0, 0)]),
                                             (15.0, [(0, 0, 0, 0, "FULL", 0, 0, 0), (20, 0, 0, 0, "ASSET", 0, 0, 0), (40, 0, 0, 0, "NAME", 0, 0, 0),
                                                     (100, 0, 0, 0, "AMOUNT", 0, 0, 0)])]), "paper")
        self.assertEqual(cg.ptr_header_kind(paper), "paper")
        self.assertIsNone(cg.ptr_header_kind(self._lines([["Hello", "World"]])))

    def test_ptr_date_iso_normalizes_ocr_tokens(self):
        self.assertEqual(cg.ptr_date_iso("03/09/2026"), "2026-03-09")
        self.assertEqual(cg.ptr_date_iso("11/20/26}"), "2026-11-20")
        self.assertEqual(cg.ptr_date_iso("12/02/26|__x"), "2026-12-02")
        self.assertEqual(cg.ptr_date_iso("nonsense"), "nonsense")


if __name__ == "__main__":
    unittest.main()
