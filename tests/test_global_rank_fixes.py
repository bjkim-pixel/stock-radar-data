# -*- coding: utf-8 -*-
"""글로벌 상승률 TOP 보정 시험 (2026-12-27) — 표준 라이브러리 unittest.

① web/index.html — v_global_ret 1,000행 잘림 수정: semiAll(1,000행씩 offset) + 정렬 고정(mkt,kind,code)
   실제 JS(semiAll·GRK_Q·grkAll)를 Node로 실행해 1,408행을 전부 받는지 확인한다.
② 176_us_collect.py — 누적 US 대상 필터(is_active_us: 상장폐지·상장폐지예정·코드변경 제외, 거래 중인 종목은 포함)
   · 자리표시 빈 행 필터(is_placeholder_row: 거래량 0 & 등락률 0)
   · 21_collect_global.py — ETF 보유 상위 15개 저장(HOLD_N) / 화면·등락률은 상위 5개(HOLD_UI)
③ 455_global_ret_fix.sql · 190_global_ret.sql — 묵은 시세 제외(last_date = mx.d),
   레버리지·인버스 판정은 ETF만 + PostgreSQL 단어 경계(\\m…\\M): CART·RBC·UUP false / SQQQ·SOXL·NVDL·252670 true

실행: python3 -m unittest discover -s tests -v   ( _sr/ 에서 )
"""
import ast
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def _python_funcs(path, names, extra_ns=None):
    """파이썬 파일에서 무거운 import 없이 지정한 함수(와 US_EXCDS 상수)만 떼어 실행한다."""
    src = _read(path)
    tree = ast.parse(src)
    nodes = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in names:
            nodes.append(n)
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ("US_EXCDS", "HOLD_N", "HOLD_UI") for t in n.targets):
            nodes.append(n)
    ns = {"json": json, "re": re}
    if extra_ns:
        ns.update(extra_ns)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), path, "exec"), ns)
    return ns


def _node_bin():
    for cand in (os.environ.get("NODE_BIN"), shutil.which("node"),
                 os.path.join(os.path.dirname(ROOT), ".tools", "node-v22.12.0-linux-x64", "bin", "node")):
        if cand and os.path.exists(cand):
            return cand
    return None


# ══════════════════════════════════════════════════════════════════════════
# ① 프론트 — 1,000행 페이지네이션
# ══════════════════════════════════════════════════════════════════════════
class TestGlobalRankPagination(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = _read("web/index.html")

    def test_grk_query_uses_paged_helper_with_fixed_order(self):
        self.assertNotIn('q("v_global_ret"', self.html, "v_global_ret 를 한 번에(limit=2000) 조회하면 안 된다")
        m = re.search(r'const GRK_Q="([^"]+)";', self.html)
        self.assertIsNotNone(m, "GRK_Q 상수")
        self.assertIn("order=mkt.asc,kind.asc,code.asc", m.group(1))
        self.assertRegex(self.html, r'const grkAll=\(\)=>semiAll\("v_global_ret",GRK_Q\);')
        self.assertIn("G.rows=await grkAll();", self.html)
        self.assertIn("S.grk.rows=await grkAll();", self.html, "내 종목 탭 선조회도 같은 페이지네이션을 써야 한다")

    def test_semiAll_runs_against_1000_row_limit_in_node(self):
        node = _node_bin()
        if not node:
            self.skipTest("node 없음 — JS 실행 시험 건너뜀")
        semi = re.search(r"async function semiAll\(view,params\)\{[^\n]*\}", self.html)
        q = re.search(r'const GRK_Q="[^"]+";', self.html)
        allf = re.search(r"const grkAll=\(\)=>semiAll\([^\n]*\);", self.html)
        self.assertTrue(semi and q and allf, "semiAll·GRK_Q·grkAll 을 찾지 못함")
        js = """
const ROWS = Array.from({length: 1408}, (_, i) => ({i}));
const calls = [];
async function q(view, params) {
  calls.push([view, params]);
  if (view !== "v_global_ret") throw new Error("wrong view: " + view);
  const p = new URLSearchParams(params);
  if (p.get("order") !== "mkt.asc,kind.asc,code.asc") throw new Error("order missing: " + params);
  const lim = Math.min(Number(p.get("limit")) || 1000, 1000);   // PostgREST max_rows = 1000
  const off = Number(p.get("offset")) || 0;
  return ROWS.slice(off, off + lim);
}
""" + semi.group(0) + "\n" + q.group(0) + "\n" + allf.group(0) + """
grkAll().then(r => process.stdout.write(JSON.stringify({n: r.length, first: r[0].i, last: r[r.length - 1].i, calls})))
      .catch(e => { console.error(e); process.exit(1); });
"""
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
            tf.write(js)
            path = tf.name
        try:
            out = subprocess.run([node, path], capture_output=True, text=True, timeout=30)
            self.assertEqual(out.returncode, 0, out.stderr[:500])
            res = json.loads(out.stdout)
        finally:
            os.unlink(path)
        self.assertEqual(res["n"], 1408, "1,408행 전부 받아야 한다(1,000행에서 잘리지 않아야)")
        self.assertEqual((res["first"], res["last"]), (0, 1407))
        self.assertEqual(len(res["calls"]), 2, "1,000행 2회 요청")
        self.assertIn("limit=1000&offset=0", res["calls"][0][1])
        self.assertIn("limit=1000&offset=1000", res["calls"][1][1])
        self.assertTrue(all("order=mkt.asc,kind.asc,code.asc" in c[1] for c in res["calls"]))


# ══════════════════════════════════════════════════════════════════════════
# ② 수집 — US 누적 대상 · 자리표시 행 · ETF 보유 상위 개수
# ══════════════════════════════════════════════════════════════════════════
class TestUsCollectFilters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = _read("176_us_collect.py")
        cls.ns = _python_funcs("176_us_collect.py", {"num", "dt", "_si", "is_active_us", "is_placeholder_row"})

    def active(self, excd, info):
        return self.ns["is_active_us"](excd, info)

    def test_active_us_excludes_delisted_and_delisting(self):
        # 2026-12-27 us_master.info.si 실측값 그대로
        self.assertFalse(self.active("NAS", {"si": {"lstg_abol_item_yn": "Y", "ovrs_stck_tr_stop_dvsn_cd": "02", "ovrs_stck_stop_rson_cd": "05"}}), "AES·XBOX: 상장폐지 Y")
        self.assertFalse(self.active("NAS", {"si": {"lstg_abol_item_yn": "N", "ovrs_stck_tr_stop_dvsn_cd": "02", "ovrs_stck_stop_rson_cd": "05"}}), "MKTX·OGN: 상장폐지(예정) 05")
        self.assertFalse(self.active("NYS", {"si": {"ovrs_stck_tr_stop_dvsn_cd": "02", "ovrs_stck_stop_rson_cd": "06"}}), "BKH: 종목코드·거래소변경 06")

    def test_active_us_keeps_stocks_that_still_trade(self):
        # KIS tr_stop 02/06 이어도 실제로 거래 중인 종목 — 수집 대상에서 빼면 또 끊긴다
        for code, si in {
            "IBIT": {"ovrs_stck_tr_stop_dvsn_cd": "02", "ovrs_stck_stop_rson_cd": "03", "lstg_abol_item_yn": "N"},
            "BSOL/ETHA/GLNK": {"ovrs_stck_tr_stop_dvsn_cd": "02", "ovrs_stck_stop_rson_cd": "03"},
            "IEP/UAN(PTP)": {"ovrs_stck_tr_stop_dvsn_cd": "06", "ovrs_stck_stop_rson_cd": "07"},
        }.items():
            self.assertTrue(self.active("NAS", {"si": si}), code)
        self.assertTrue(self.active("NYS", {"si": {"ovrs_stck_tr_stop_dvsn_cd": "01", "ovrs_stck_stop_rson_cd": ""}}), "정상 01")
        self.assertTrue(self.active("AMS", None), "info 없음 → 정상으로 본다")
        self.assertTrue(self.active("NAS", {"si": {"ovrs_stck_tr_stop_dvsn_cd": "02", "ovrs_stck_stop_rson_cd": "04"}}), "급등락 일시정지 04 는 계속 수집")
        self.assertTrue(self.active("NAS", json.dumps({"si": {"ovrs_stck_tr_stop_dvsn_cd": "01"}})), "info 가 문자열이어도")

    def test_active_us_only_us_exchanges(self):
        self.assertFalse(self.active("HKS", {"si": {}}))
        self.assertFalse(self.active("TSE", {"si": {}}))
        self.assertFalse(self.active("SHS", {"si": {}}))

    def test_placeholder_rows_skipped(self):
        ph = self.ns["is_placeholder_row"]
        self.assertTrue(ph({"xymd": "20261224", "clos": "167.12", "tvol": "0", "rate": "0.00"}), "MKTX 12-19~24 빈 행")
        self.assertTrue(ph({"xymd": "20261224", "clos": "15.04", "tvol": "0", "rate": "0"}), "AES 빈 행")
        self.assertFalse(ph({"xymd": "20261224", "clos": "17.86", "tvol": "12982400", "rate": "22.83"}), "실제 거래 행")
        self.assertFalse(ph({"xymd": "20261224", "clos": "1.00", "tvol": "100", "rate": "0"}), "거래량 있으면 저장")
        self.assertFalse(ph({"xymd": "20261224", "clos": "1.00", "tvol": "0", "rate": "5.12"}), "등락률 있으면 저장")

    def test_collector_wires_filters(self):
        self.assertIn("cum = [c for c, ex, _s, _n, info in mrows if is_active_us(ex, info) and c not in targets]", self.src)
        self.assertIn("and not is_placeholder_row(r)", self.src)
        self.assertIn("select code,kis_excd,kis_sym,name_ko,info from us_master", self.src)

    def test_holdings_top15_saved_top5_shown(self):
        g = _read("21_collect_global.py")
        self.assertIn("HOLD_N = 15", g)
        self.assertIn("HOLD_UI = 5", g)
        self.assertIn("return rows[:HOLD_N] or None", g)
        self.assertIn("got = rows[:HOLD_N]; break", g)
        self.assertIn('for x in H.get("US:" + t, [])[:HOLD_UI]]', g)
        self.assertIn("for h in v[:HOLD_UI]}", g)
        self.assertIn("[:G.HOLD_UI]", _read("109_global_stock_pack.py"))
        self.assertIn(".slice(0,5)", _read("web/index.html"))


# ══════════════════════════════════════════════════════════════════════════
# ③ SQL — 묵은 시세 제외 + 레버리지·인버스 오탐
# ══════════════════════════════════════════════════════════════════════════
def _pg_to_py_regex(p):
    """PostgreSQL ARE 단어 경계 \\m … \\M 을 파이썬 \\b 로 옮긴다."""
    return p.replace(r"\m", r"\b").replace(r"\M", r"\b")


class TestGlobalRetSql(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fix = _read("455_global_ret_fix.sql")
        cls.base = _read("190_global_ret.sql")
        cls.fix_inv = re.search(r"~\* '\\m\(([^()]*BEAR[^()]*)\)\\M' then 'I'", cls.fix)
        cls.fix_lev = re.search(r"~\* '\\m\(([^()]*BULL[^()]*)\)\\M'\) then 'L'", cls.fix)
        assert cls.fix_inv and cls.fix_lev, "레버리지·인버스 이름 정규식을 찾지 못함"
        pats = [cls.fix_inv.group(1), cls.fix_lev.group(1)]
        cls.pats = pats
        assert len(pats) >= 2, pats
        cls.inv_re = re.compile(_pg_to_py_regex(r"\m(" + pats[0] + r")\M"), re.I)
        cls.lev_re = re.compile(_pg_to_py_regex(r"\m(" + pats[1] + r")\M"), re.I)

    @staticmethod
    def _lev(is_etf, name_en, etp=None, lvrg=None, inv_re=None, lev_re=None):
        """455_global_ret_fix.sql 의 us 분기 CASE 를 그대로 옮긴 판정."""
        num = bool(etp is not None and re.fullmatch(r"-?[0-9.]+", str(etp)))
        if num and float(etp) < 0: return "I"
        if is_etf and inv_re.search(name_en or ""): return "I"
        if num and float(etp) > 1: return "L"
        if is_etf and (lvrg == "Y" or lev_re.search(name_en or "")): return "L"
        return None

    def classify(self, is_etf, name_en, etp=None, lvrg=None):
        return self._lev(is_etf, name_en, etp, lvrg, self.inv_re, self.lev_re)

    def test_name_rules_are_etf_only_and_word_bounded(self):
        self.assertRegex(self.fix, r"when m\.is_etf and coalesce\(m\.name_en, ''\) ~\* '\\m\([^)]*BEAR[^)]*\)\\M' then 'I'")
        self.assertRegex(self.fix, r"when m\.is_etf and \(.*or coalesce\(m\.name_en, ''\) ~\* '\\m\([^)]*BULL[^)]*\)\\M'\) then 'L'")
        self.assertNotIn("~* '(BEAR|INVERSE|SHORT)'", self.fix)
        self.assertNotIn("~* '(BULL|ULTRA|2X|3X)'", self.fix)

    def test_false_positives_fixed(self):
        self.assertIsNone(self.classify(False, "MAPLEBEAR INC"), "CART 메이플베어")
        self.assertIsNone(self.classify(False, "RBC BEARINGS INC."), "RBC 베어링스")
        self.assertIsNone(self.classify(True, "INVESCO DB US DLR INDEX TR BULLISH FD ETF", etp="1.000000"), "UUP (BULLISH, 배수 1)")

    def test_true_leverage_inverse_still_caught(self):
        self.assertEqual(self.classify(True, "PROSHARES ULTRAPRO SHORT QQQ", etp="-3.000000"), "I", "SQQQ")
        self.assertEqual(self.classify(True, "DIREXION DAILY SEMICONDUCTOR BULL 3X ETF", etp="3.000000"), "L", "SOXL")
        self.assertEqual(self.classify(True, "GRANITESHARES ETF TRUST 2X LONG NVDA DAILY ETF", etp="2.000000"), "L", "NVDL")
        self.assertEqual(self.classify(True, "PROSHARES TRUST SHORT 7-10YR TREAS", etp="-1.000000"), "I", "TBX")
        self.assertEqual(self.classify(True, "[1570]NEXT FUNDS NIKKEI 225 LEVERAGED INDEX EXCHANGE TRADED", etp="2.000000"), "L", "1570.T")
        # 배수(etp)가 비어 있어도 이름 규칙(ETF·단어 경계)으로 잡아야 한다
        self.assertEqual(self.classify(True, "PROSHARES ULTRASHORT QQQ"), "I", "ULTRASHORT")
        self.assertEqual(self.classify(True, "DIREXION DAILY SEMICONDUCTOR BULL 3X SHARES"), "L")
        self.assertEqual(self.classify(True, "PROSHARES ULTRAPRO QQQ"), "L", "ULTRAPRO")
        self.assertIsNone(self.classify(True, "INVESCO DB US DLR INDEX TR BULLISH FD ETF"), "UUP 배수 없어도 불리시는 레버리지 아님")

    def test_kr_etf_rule_252670(self):
        kr_i = re.compile(r"인버스|곱버스")
        kr_l = re.compile(r"레버리지|2X|3X")
        def kr_lev(name):
            return "I" if kr_i.search(name) else "L" if kr_l.search(name) else None
        self.assertEqual(kr_lev("KODEX 200선물인버스2X"), "I", "252670")
        self.assertEqual(kr_lev("KODEX 레버리지"), "L", "122630")
        self.assertIsNone(kr_lev("KODEX 200"))

    def test_stale_date_filter(self):
        for name, sql in (("455", self.fix), ("190", self.base)):
            code = re.sub(r"--[^\n]*", "", sql)   # 주석 제외한 실제 SQL
            self.assertIn("where g.last_date = mx.d", code, name)
            self.assertNotIn("mx.d - 7", code, name)

    def test_455_updates_live_view_and_refreshes_cache(self):
        self.assertIn("to_regclass('public.v_global_ret_live')", self.fix)
        self.assertIn("create or replace view %s", self.fix)
        self.assertIn("delete from public.vc_meta where name = 'grk'", self.fix)
        self.assertIn("refresh_view_caches()", self.fix)
        self.assertIn("from public.vc_global_ret", _read("449_view_fast.sql"))

    def test_455_definition_matches_190(self):
        def norm(s):
            s = re.sub(r"--[^\n]*", "", s)
            return re.sub(r"\s+", " ", s).strip().rstrip(";").strip()
        m = re.search(r"\$def\$\s*(with krd as .*?)\s*\$def\$;", self.fix, re.S)
        self.assertIsNotNone(m, "455 의 $def$ 본문")
        b = re.search(r"(with krd as .*?where g\.last_date = mx\.d;?)", self.base, re.S)
        self.assertIsNotNone(b, "190 의 뷰 본문")
        self.assertEqual(norm(m.group(1)), norm(b.group(1)), "190_global_ret.sql 과 455 의 뷰 정의가 같아야 한다")


if __name__ == "__main__":
    unittest.main(verbosity=2)
