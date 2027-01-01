#!/usr/bin/env python3
"""461_congress_holdings.py — 미국 하원 주요 인사 10명 보유주식 도넛·최근 거래(PTR)

자료원: U.S. House Clerk Financial Disclosures (공개·무료·공식)
  · 연도별 공시 인덱스  https://disclosures-clerk.house.gov/public_disc/financial-pdfs/{YEAR}FD.zip  (안의 {YEAR}FD.txt, 탭 구분)
  · PTR(정기 거래 보고) PDF  https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{YEAR}/{DocID}.pdf
  · 연간 재산공시(Annual FD) PDF  https://disclosures-clerk.house.gov/public_disc/financial-pdfs/{YEAR}/{DocID}.pdf
    (경로의 YEAR 는 제출 연도가 아니라 인덱스의 Year 컬럼 — 예: 2026-05-15 제출한 2025년도분은 .../financial-pdfs/2025/)
  · 8자리 DocID(2·1로 시작)=전자제출(텍스트 레이어 있음). 7자리=스캔본 → 1차에서는 건너뛰고 건수만 표시한다.

출력: docs/data/congress/us_house_holdings.json (GitHub Pages 정적 JSON — Supabase 미사용)
캐시: data/congress_cache.json (이미 내려받아 파싱한 DocID 결과 — 다음 실행은 새 DocID 만 PDF 를 받는다)

후속 개선(2027-01-01):
  · 텍스트 레이어가 비어/아주 짧은 스캔 쪽만 tesseract OCR 로 대신 읽는다(실패·타임아웃·미설치도 경고만 남기고 계속).
  · 공시 본문(보유·PTR·수치)이 기존 JSON 과 같으면 as_of·generated_at 만 바뀌어도 파일을 덮어쓰지 않는다(빈 커밋 방지).

대상 10명 선정(2026-12-31 기준, `--rank` 로 재현 가능):
  전자제출(8자리 DocID) PTR + 전자제출 연간 공시(8자리)가 모두 있고 2026 인덱스 PTR 이 4건 이상인 42명 후보 중
  '2026 인덱스 PTR 거래대금 추정(금액 구간 중점 합계)' 상위 9명 + 낸시 펠로시(필수 포함).
  Harshbarger(24건)·Khanna·McCaul 등은 PTR 이 스캔본(텍스트 레이어 없음)이라 제외.

사용법:
  python 461_congress_holdings.py                    # 오늘 기준 최근 2개 연도 인덱스로 갱신
  python 461_congress_holdings.py --rank 15          # 후보 순위표만 출력(선정 근거 확인, PDF 다수 다운로드)
  python 461_congress_holdings.py --pdf-dir DIR      # 개발용: 내려받은 PDF 가 있는 폴더를 먼저 찾음(없으면 내려받기)
"""
import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

try:
    import pymupdf
except ImportError:  # 구버전 이름
    import fitz as pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_PATH = os.path.join(HERE, "docs", "data", "congress", "us_house_holdings.json")
CACHE_PATH = os.path.join(HERE, "data", "congress_cache.json")
KST = dt.timezone(dt.timedelta(hours=9))
UA = "Mozilla/5.0 (X11; Linux x86_64) stock-holdings-watch"
BASE = "https://disclosures-clerk.house.gov/public_disc"

# 대상 10명 — (키, 인덱스 Last, StateDst, First 힌트, 한국어 이름, 정당)
# 정당은 인덱스에 없어 별도 확인값(2026-12 기준 현역). Status 는 최신 PTR PDF 의 "Status: Member" 로 검증한다.
PEOPLE = [
    ("pelosi",     "Pelosi",     "CA11", "Nancy",     "낸시 펠로시",         "D"),
    ("shreve",     "Shreve",     "IN06", "Jefferson", "제퍼슨 슈리브",       "R"),
    ("peters",     "Peters",     "CA50", "Scott",     "스콧 피터스",         "D"),
    ("cisneros",   "Cisneros",   "CA31", "Gilbert",   "길버트 시스네로스",   "D"),
    ("hern",       "Hern",       "OK01", "Kevin",     "케빈 헌",             "R"),
    ("delbene",    "DelBene",    "WA01", "Suzan",     "수잔 델베인",         "D"),
    ("gottheimer", "Gottheimer", "NJ05", "Josh",      "조시 고트하이머",     "D"),
    ("delaney",    "Delaney",    "MD06", "April McClain",     "에이프릴 맥클레인 덜레이니", "D"),
    ("biggs",      "Biggs",      "SC03", "Sheri",     "셰리 비그스",         "R"),
    ("cohen",      "Cohen",      "TN09", "Steve",     "스티브 코언",         "D"),
]
PARTY_KO = {"D": "민주당", "R": "공화당"}

# 하원 공시 자산 코드(https://fd.house.gov/reference/asset-type-codes.aspx) — 화면 표시용
ASSET_CODE_KO = {
    "4K": "401(k)·퇴직계좌", "5C": "529 학자금", "5F": "529 학자금", "5P": "529 학자금",
    "AB": "자산유동화증권", "BA": "현금·예금", "BK": "증권계좌", "CO": "수집품",
    "CS": "회사채", "CT": "가상화폐", "DB": "확정급여연금", "DO": "미수금",
    "DS": "델라웨어 신탁", "EF": "ETF", "EQ": "블라인드 신탁", "ET": "ETN",
    "FA": "농장", "FE": "외환", "FN": "고정연금", "FU": "선물",
    "GS": "국채·정부채", "HE": "헤지펀드·PE", "HN": "헤지펀드·PE", "IC": "투자클럽",
    "IH": "IRA(현금)", "IP": "지식재산권", "IR": "IRA", "MA": "관리계좌",
    "MF": "뮤추얼펀드", "MO": "광물·에너지 권리", "OI": "지분투자", "OL": "사업체 지분",
    "OP": "옵션", "OT": "기타", "PE": "연금", "PM": "귀금속", "PS": "비상장주식",
    "RE": "리츠", "RF": "리츠", "RN": "리츠", "RP": "부동산", "RS": "RSU",
    "SA": "주식매수청구권", "ST": "개별주식", "TR": "신탁", "VA": "변액연금",
    "VI": "변액보험", "WU": "보험",
}
# 도넛·보유종목 표에 넣는 '증권성' 자산 — 주식·ETF·펀드·리츠·비상장주식
SEC_CODES = {"ST", "EF", "MF", "ET", "RE", "RF", "RN", "RS", "PS"}
SEC_LABEL = "주식·ETF·펀드"

TRADE_LIMIT = 150          # JSON 에 담는 인물별 최근 거래 최대 건수
DONUT_SLICES = 7           # 도넛 개별 조각 최대 수(나머지는 '기타')
PTR_YEAR = 2026            # ptr_2026_* 통계·선정 기준이 되는 PTR 연도(2027년 집계로 바꿀 땐 필드명·화면 라벨도 함께)

SELECTION_NOTE = {
    "as_of": "2026-12-31",
    "rule": "전자제출(텍스트 레이어) 2026년 PTR·연간 공시가 있는 하원의원 후보 42명 중 2026년 PTR 거래대금 추정(금액 구간 중점 합계) 상위 9명 + 낸시 펠로시(필수 포함)",
    "pool_checked": 42,
    "excluded_scanned": "Diana Harshbarger(PTR 24건)·Ro Khanna(11건)·Michael McCaul(7건)·Harold Rogers(11건) 등은 PTR PDF 가 스캔본(텍스트 레이어 없음)이라 제외",
}


# ─────────────────────────── 공통 유틸 ───────────────────────────
def http_get(url, timeout=40, retries=2):
    last = None
    for att in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (att + 1))
    raise RuntimeError(f"다운로드 실패 {url}: {last}")


def parse_mdY(s):
    """'12/29/2026' → date"""
    m, d, y = s.split("/")
    return dt.date(int(y), int(m), int(d))


def iso(s):
    try:
        return parse_mdY(s).isoformat()
    except Exception:  # noqa: BLE001
        return None


# ─────────────────────────── 스캔 PDF OCR fallback ───────────────────────────
# 전자제출 PDF 는 텍스트 레이어가 있어 pymupdf 만으로 읽는다. 쪽 텍스트가 비어 있거나 아주 짧은
# '스캔 쪽'만 그 쪽에 한해 tesseract 로 OCR 한다(쪽 단위 fallback). tesseract 가 없거나 실패·타임아웃이면
# 경고만 남기고 그 쪽을 빈 쪽으로 두고 계속한다 — 전체 워크플로를 깨지 않는다.
OCR_DPI = 300                 # 서식 글자가 작아 300dpi 로 래스터화
OCR_PSM = "4"                 # 표·열을 블록으로 나눠 읽는 모드(행/열 위치 유지에 유리)
OCR_MIN_PAGE_CHARS = 40       # 쪽 텍스트(공백 제외)가 이보다 짧으면 스캔 쪽으로 보고 OCR
OCR_MIN_CONF = 15             # tesseract 단어 신뢰도 하한(그 아래는 버림)
OCR_MAX_PAGES = 12            # 문서 하나당 OCR 할 최대 쪽 수
OCR_PAGE_TIMEOUT = 45         # 쪽당 tesseract 실행 제한(초)
OCR_DOC_BUDGET = 180          # 문서 하나당 OCR 전체 시간 제한(초)
OCR_RUN_MAX_PAGES = 30        # 실행 한 번에 OCR 할 전체 쪽 상한
OCR_STATS = {"pages": 0, "failed": 0, "skipped": 0, "seconds": 0.0}
_OCR_BIN = None
_OCR_WARNED = set()


def _try_install_tesseract():
    """GitHub Actions(ubuntu-latest)에서 tesseract 가 없을 때만 1회 자동 설치를 시도한다.
    워크플로 파일을 고칠 수 없는 경우의 대비책 — apt 실패·타임아웃도 예외를 내지 않는다(호출부가 경고 후 건너뜀).
    로컬(또는 CONGRESS_OCR_AUTO_INSTALL=0)에서는 아무것도 하지 않는다."""
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("CONGRESS_OCR_AUTO_INSTALL", "1") == "0":
        return False
    sudo = ["sudo"] if shutil.which("sudo") else []
    try:
        print("[OCR] tesseract 없음 — apt-get 로 설치 시도", file=sys.stderr)
        subprocess.run(sudo + ["apt-get", "update", "-qq"], capture_output=True, timeout=120)
        subprocess.run(sudo + ["apt-get", "install", "-y", "-qq", "--no-install-recommends",
                               "tesseract-ocr", "tesseract-ocr-eng"], capture_output=True, timeout=180)
    except Exception as e:  # noqa: BLE001
        print(f"[경고] OCR: tesseract 자동 설치 실패 — {e}", file=sys.stderr)
        return False
    return bool(shutil.which("tesseract"))


def tesseract_cmd():
    """tesseract 실행 파일 경로(환경변수 TESSERACT_CMD 우선). 없으면 "".
    GitHub Actions 에서만(스캔 쪽을 실제로 만났을 때) 자동 설치를 한 번 시도한다."""
    global _OCR_BIN
    if _OCR_BIN is None:
        _OCR_BIN = (os.environ.get("TESSERACT_CMD") or shutil.which("tesseract") or "").strip()
        if not _OCR_BIN and _try_install_tesseract():
            _OCR_BIN = (shutil.which("tesseract") or "").strip()
    return _OCR_BIN


def _ocr_warn(msg):
    """같은 OCR 경고는 한 번만 찍는다(Actions 로그가 반복 경고로 넘치지 않게)"""
    if msg in _OCR_WARNED:
        return
    _OCR_WARNED.add(msg)
    print(f"[경고] OCR: {msg}", file=sys.stderr)


class _OcrPage:
    """한 쪽 OCR 결과 — pymupdf words 8-튜플 목록 + 줄 단위 텍스트"""
    __slots__ = ("words", "text")

    def __init__(self, words, text):
        self.words = words
        self.text = text


def _parse_ocr_tsv(tsv, rect, px_w, px_h):
    """tesseract TSV → _OcrPage. 단어 좌표(px)를 PDF pt 로 환산해 pymupdf words 형식으로 만든다."""
    sx = (rect.width / px_w) if px_w else (72.0 / OCR_DPI)
    sy = (rect.height / px_h) if px_h else (72.0 / OCR_DPI)
    words = []
    lines = {}
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    for row in reader:
        if (row.get("level") or "").strip() != "5":
            continue
        txt = (row.get("text") or "").strip()
        if not txt:
            continue
        try:
            if float(row.get("conf") or 0) < OCR_MIN_CONF:
                continue
            left = float(row["left"]) * sx
            top = float(row["top"]) * sy
            w = float(row["width"]) * sx
            h = float(row["height"]) * sy
            blk = int(row.get("block_num") or 0)
            par = int(row.get("par_num") or 0)
            ln = int(row.get("line_num") or 0)
            wn = int(row.get("word_num") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        words.append((left, top, left + w, top + h, txt, blk, ln, wn))
        key = (blk, par, ln)
        if key not in lines:
            lines[key] = []
        lines[key].append((left, top, txt))
    text = "\n".join(" ".join(x[2] for x in sorted(lines[k], key=lambda z: z[1]))
                     for k in sorted(lines, key=lambda k: min(z[1] for z in lines[k])))
    return _OcrPage(words, text)


class _PdfPageView:
    """pymupdf 쪽 래퍼 — 텍스트가 비어/짧은 스캔 쪽만 OCR 결과로 대체한다."""

    def __init__(self, owner, idx):
        self._owner = owner
        self._idx = idx
        self._page = owner.raw[idx]
        self._checked = False
        self._ocr = None

    @property
    def rect(self):
        return self._page.rect

    def _ensure(self):
        if not self._checked:
            self._checked = True
            raw = self._page.get_text("words") or []
            if len("".join(w[4] for w in raw).strip()) < OCR_MIN_PAGE_CHARS:
                self._ocr = self._owner.ocr_page(self._page, self._idx + 1)
        return self._ocr

    def get_text(self, kind="text"):
        ocr = self._ensure()
        if ocr is not None:
            return ocr.words if kind == "words" else ocr.text
        return self._page.get_text(kind)

    @property
    def used_ocr(self):
        """이 쪽을 OCR 결과로 읽었는가(pymupdf 텍스트 레이어가 비어/짧았는가)"""
        self._ensure()
        return self._ocr is not None


class PdfDoc:
    """pymupdf 문서 + 스캔 쪽 OCR fallback 래퍼(len·iteration·인덱스 접근은 pymupdf 문서와 같다)."""

    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)
        self.raw = pymupdf.open(path)
        self._t0 = time.time()
        self.ocr_used = 0
        self._cap_warned = False
        self._budget_warned = False

    def __len__(self):
        return len(self.raw)

    def __getitem__(self, i):
        return _PdfPageView(self, i)

    def __iter__(self):
        for i in range(len(self)):
            yield _PdfPageView(self, i)

    def ocr_page(self, page, page_no):
        tess = tesseract_cmd()
        if not tess:
            _ocr_warn("tesseract 없음 — 스캔 쪽은 건너뜁니다(GitHub Actions 에서는 자동 설치 1회 시도 후)")
            OCR_STATS["skipped"] += 1
            return None
        if self.ocr_used >= OCR_MAX_PAGES:
            if not self._cap_warned:
                self._cap_warned = True
                print(f"[경고] OCR 쪽 수 제한({OCR_MAX_PAGES}쪽) — {self.name} 남은 쪽 건너뜀", file=sys.stderr)
            OCR_STATS["skipped"] += 1
            return None
        if time.time() - self._t0 > OCR_DOC_BUDGET:
            if not self._budget_warned:
                self._budget_warned = True
                print(f"[경고] OCR 시간 제한({OCR_DOC_BUDGET}초) — {self.name} 남은 쪽 건너뜀", file=sys.stderr)
            OCR_STATS["skipped"] += 1
            return None
        if OCR_STATS["pages"] >= OCR_RUN_MAX_PAGES:
            _ocr_warn(f"실행 전체 OCR 쪽 상한({OCR_RUN_MAX_PAGES}쪽) 도달 — 뒤 스캔 쪽 건너뜀")
            OCR_STATS["skipped"] += 1
            return None
        t0 = time.time()
        img = None
        try:
            pix = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csGRAY)
            fd, img = tempfile.mkstemp(suffix=".png", prefix="congress_ocr_")
            os.close(fd)
            pix.save(img)
            proc = subprocess.run([tess, img, "stdout", "-l", "eng", "--psm", OCR_PSM, "tsv"],
                                  capture_output=True, text=True, timeout=OCR_PAGE_TIMEOUT)
            if proc.returncode != 0:
                raise RuntimeError(f"tesseract exit {proc.returncode}: {(proc.stderr or '')[:200]}")
            res = _parse_ocr_tsv(proc.stdout, page.rect, pix.width, pix.height)
            if not res.words:
                raise RuntimeError("OCR 단어 없음")
        except subprocess.TimeoutExpired:
            OCR_STATS["failed"] += 1
            _ocr_warn(f"쪽 OCR 시간 초과({OCR_PAGE_TIMEOUT}초) — {self.name} {page_no}쪽 건너뜀")
            return None
        except Exception as e:  # noqa: BLE001
            OCR_STATS["failed"] += 1
            _ocr_warn(f"쪽 OCR 실패 — {self.name} {page_no}쪽: {e}")
            return None
        finally:
            if img and os.path.exists(img):
                try:
                    os.remove(img)
                except OSError:
                    pass
        self.ocr_used += 1
        OCR_STATS["pages"] += 1
        OCR_STATS["seconds"] += time.time() - t0
        print(f"  [OCR] {self.name} {page_no}쪽 — 단어 {len(res.words)}개", file=sys.stderr)
        return res


def open_pdf(path):
    """PDF 열기 — 스캔 쪽 OCR fallback 이 붙은 래퍼"""
    return PdfDoc(path)


def lines_of(page):
    """PDF 쪽의 단어를 y 중심으로 줄로 묶는다. 반환: [(y중심, [(x0, 단어), ...]), ...]"""
    ws = page.get_text("words")  # x0,y0,x1,y1,word,block,line,word_no
    if not ws:
        return []
    ws = sorted(ws, key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines = []
    for w in ws:
        yc = (w[1] + w[3]) / 2
        if lines and abs(yc - lines[-1]["yc"]) < 4.0:
            L = lines[-1]
            L["w"].append(w)
            L["yc"] = (L["yc"] * L["n"] + yc) / (L["n"] + 1)
            L["n"] += 1
        else:
            lines.append({"yc": yc, "n": 1, "w": [w]})
    return [(L["yc"], sorted(L["w"], key=lambda w: w[0])) for L in lines]


def band(words, a, b):
    return " ".join(w[4] for w in words if a - 1 <= w[0] < b)


DATE_TOK_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2,4})(?!\d)")
NUM = r"[\d,]+(?:\.\d+)?"
RANGE_RE = re.compile(r"\$(" + NUM + r")\s*-\s*\$(" + NUM + r")")
OVER_RE = re.compile(r"(?:Over|over)\s*\$(" + NUM + r")")


def parse_amount_str(s):
    """'$1,001 - $15,000' / 'Over $1,000,000' / '$318.74' → (lo, hi). 구간이 덜 나온 줄은 (None, None)"""
    s = (s or "").strip()
    if not s:
        return None, None
    m = RANGE_RE.search(s)
    if m:
        return float(m.group(1).replace(",", "")), float(m.group(2).replace(",", ""))
    m = OVER_RE.search(s)
    if m:
        v = float(m.group(1).replace(",", ""))
        return v, v
    if s.rstrip().endswith("-"):
        return None, None
    m = re.search(r"\$(" + NUM + r")", s)
    if m:
        v = float(m.group(1).replace(",", ""))
        return v, v
    return None, None


def num(v):
    """float → JSON 정수(값이 정수면 int)"""
    if v is None:
        return None
    return int(v) if float(v).is_integer() else round(float(v), 2)


def ptr_date_iso(tok):
    """PTR 날짜 칸 토큰 → 'YYYY-MM-DD'. OCR 이 뒤에 붙인 기호('11/20/26}')는 떼고 두 자리 연도는 2000년대로 편다.
    형식이 맞지 않으면 원문 그대로 돌려준다."""
    s = (tok or "").strip()
    m = DATE_TOK_RE.match(s)
    if not m:
        return s
    mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y < 100:
        y += 2000
    try:
        return dt.date(y, mo, d).isoformat()
    except ValueError:
        return s


# ─────────────────────────── PTR(정기 거래 보고) 파서 ───────────────────────────
PTR_COLS = dict(owner=(50, 100), asset=(100, 255), type=(255, 318), date=(318, 378), notif=(378, 440), amount=(440, 522))
PTR_JUNK = ("Clerk of", "Filing ID", "For the complete list", "I CERTIFY", "Digitally Signed", "CERTIFY", "Verify",
            "Filing Status", "Supplemental",
            # 스캔(종이) 서식 머리글·첫 줄이 OCR 이어쓰기로 섞이는 것을 막는다
            "FULL ASSET NAME", "AMOUNT OF TRANSACTION", "TYPE OF TRANS", "DATE OF TRANS", "DATE NOTIFIED",
            "Periodic Transaction", "UNITED STATES HOUSE", "LEGISLATIVE RESOURCE", "HAND DELIVERED",
            "For Official Use", "Provide full name", "Example Mega", "Examp")
PTR_CODE_RE = re.compile(r"\[([A-Z0-9]{2})\]\s*$")


def ptr_header_kind(lines):
    """PTR 머리줄 종류 — 'efile'(전자제출 서식: Owner·Asset·Notification·Amount) / 'paper'(스캔 종이 서식) / None.
    종이 서식은 열 x 좌표가 전자제출 서식과 달라(PDF 마다 다름) 지금의 거래 행 파서를 그대로 쓸 수 없다."""
    for yc, ws in lines:
        toks = {w[4].strip() for w in ws}
        if {"Owner", "Asset", "Notification", "Amount"} <= toks:
            return "efile"
        up = " ".join(w[4] for w in ws).upper()
        if ("FULL ASSET" in up or "FULLASSET" in up) and ("AMOUNT" in up or "TYPE" in up):
            return "paper"
    return None


def parse_ptr(path):
    """PTR PDF → 거래 행 리스트.
    표 열 위치는 전자제출 서식 기준(Owner 65 · Asset 104 · Type 262 · Date 327 · Notif 381 · Amount 445).
    텍스트 레이어가 없는 스캔 쪽은 PdfDoc 이 OCR 결과로 대체해서 같은 좌표계(pt)로 돌려준다.
    단, OCR 로 읽은 쪽이 종이(스캔) 서식 레이아웃이면 열 좌표가 달라 잘못된 행이 나오므로 그 문서의 거래 행 파싱은 건너뜬다.
    거래 행의 기준줄 = Date 열과 Notification 열에 날짜가 둘 다 있는 줄. 자산명·금액은 다음 줄로 이어질 수 있고
    페이지를 넘어갈 수도 있어서 전체 쪽을 한 줄 목록으로 펼쳐 처리한다.
    """
    doc = open_pdf(path)
    all_lines = []
    ocr_layout = None
    paper_warned = False
    for pi, page in enumerate(doc):
        ls = lines_of(page)
        if page.used_ocr:
            kind = ptr_header_kind(ls)
            if kind:
                ocr_layout = kind
            if ocr_layout != "efile":
                # 스캔 종이 서식(또는 서식 미확인) — 전자제출 서식 열 좌표로 읽으면 엉뚱한 행이 나오므로 건너뜬다
                if ocr_layout == "paper" and not paper_warned:
                    paper_warned = True
                    print(f"[경고] OCR: {doc.name} — 종이(스캔) 서식 레이아웃이라 거래 행 파싱을 건너뜁니다(전자제출 서식 전용 열 좌표)",
                          file=sys.stderr)
                continue
        for yc, ws in ls:
            all_lines.append((pi + 1, ws))
    anchors = []
    for i, (pg, ws) in enumerate(all_lines):
        has_d = any(DATE_TOK_RE.match(w[4]) and 318 <= w[0] < 378 for w in ws)
        has_n = any(DATE_TOK_RE.match(w[4]) and 378 <= w[0] < 440 for w in ws)
        if has_d and has_n:
            anchors.append(i)
    rows = []
    for ai, li in enumerate(anchors):
        end = anchors[ai + 1] if ai + 1 < len(anchors) else len(all_lines)
        pg, ws0 = all_lines[li]
        owner = band(ws0, *PTR_COLS["owner"]).strip()
        asset0 = band(ws0, *PTR_COLS["asset"]).strip()
        typ = band(ws0, *PTR_COLS["type"]).strip()
        date = band(ws0, *PTR_COLS["date"]).strip()
        notif = band(ws0, *PTR_COLS["notif"]).strip()
        amt = band(ws0, *PTR_COLS["amount"]).strip()
        lo, hi = parse_amount_str(amt)
        asset_parts = [asset0]
        code = None
        mc = PTR_CODE_RE.search(asset0)
        if mc:
            code = mc.group(1)
        for k in range(li + 1, end):
            _, wsk = all_lines[k]
            joined = " ".join(w[4] for w in wsk)
            if any(j in joined for j in PTR_JUNK) or ("Notification" in joined and "Amount" in joined) or (joined.startswith("ID ") and "Owner" in joined):
                continue
            ab = band(wsk, *PTR_COLS["asset"]).strip()
            am = band(wsk, *PTR_COLS["amount"]).strip()
            if hi is None and am:
                amt = (amt + " " + am).strip()
                lo, hi = parse_amount_str(amt)
            if ab and code is None and not joined.lstrip().startswith(("Owner", "Asset", "ID ")):
                asset_parts.append(ab)
                mc2 = PTR_CODE_RE.search(ab)
                if mc2:
                    code = mc2.group(1)
        asset = re.sub(r"\s+", " ", " ".join(x for x in asset_parts if x)).strip()
        tk = re.findall(r"\(([A-Z][A-Z0-9.\-]{0,7})\)", asset)
        d = date.split()[0] if date else ""
        n = notif.split()[0] if notif else ""
        amt = re.sub(r"\s+", " ", amt).strip()
        if lo is None and hi is None and "$" not in amt:
            amt = ""     # 금액이 아닌 조각(스캔 체크박스 글자 등)은 버린다
        rows.append([ptr_date_iso(d) or d, typ.lstrip("- ").strip(), owner, asset, code, (tk[-1] if tk else None),
                     amt, num(lo), num(hi), ptr_date_iso(n) or n, pg])
    return rows


def ptr_meta(path):
    """최신 PTR PDF 머리에서 Status·State/District 확인(현역 검증)"""
    doc = open_pdf(path)
    txt = doc[0].get_text() if len(doc) else ""
    m = re.search(r"Status:\s*\n?\s*(.+)", txt)
    md = re.search(r"State/District:\s*\n?\s*([A-Z]{2}\d{2})", txt)
    mn = re.search(r"Name:\s*\n?\s*(.+)", txt)
    return dict(status=(m.group(1).strip().split("\n")[0] if m else ""),
                state_dst=(md.group(1) if md else ""),
                name=(mn.group(1).strip().split("\n")[0] if mn else ""))


# ─────────────────────────── 연간 재산공시(Schedule A) 파서 ───────────────────────────
FD_DEC = {"ʅ": "c", "ʊ": "h", "ʇ": "e", "ʆ": "d", "ʗ": "u", "ʎ": "l", "ʐ": "n", "ʈ": "f", "ʑ": "o",
          "ʔ": "r", "ʏ": "m", "ʃ": "a", "ʖ": "t", "ʋ": "i", "ʕ": "s", "ʉ": "g", "ʄ": "b", "ʒ": "p"}
FD_JUNK = ("Clerk of", "Filing ID", "Value of Asset", "Income Type", "Tx. >", "Digitally Signed",
           "For the complete list", "CERTIFY", "Filing Type:", "Filing Year:", "Filing Date:",
           "Name:", "Status:", "State/District:")
FD_CODE_ONLY = re.compile(r"^(\[[A-Z0-9]{2}\])+$")
FD_CODE_RE = re.compile(r"\[([A-Z0-9]{2})\]\s*$")


def fd_dec(s):
    """공시 PDF 의 작은 대문자(작은 글꼴)는 IPA 문자로 추출된다 — Schedule/Location/Description 등을 읽기 위한 복원"""
    return "".join(FD_DEC.get(c, c) for c in s)


def fd_find_columns(doc):
    """연간 공시 Schedule A 표의 열 경계는 제출 서식마다 다르다 — 머리줄(Asset Owner Value …)의 단어 x 로 찾는다"""
    for page in doc:
        for yc, ws in lines_of(page):
            txt = [w[4] for w in ws]
            if "Asset" in txt and "Owner" in txt and "Value" in txt:
                def x_of(word, after=-1):
                    for w in ws:
                        if w[4] == word and w[0] > after:
                            return w[0]
                    return None
                ox = x_of("Owner"); vx = x_of("Value"); itx = x_of("Income")
                ix = x_of("Income", itx) if itx is not None else None
                tx = x_of("Tx.")
                if None not in (ox, vx, itx, ix, tx) and ox < vx < itx < ix < tx:
                    return dict(asset=(0, ox - 9), owner=(ox - 9, vx - 9), value=(vx - 9, itx - 9),
                                itype=(itx - 9, ix - 9), income=(ix - 9, tx - 9), tx=tx)
    return dict(asset=(0, 232), owner=(232, 272), value=(272, 356), itype=(356, 440), income=(440, 526), tx=526)


def parse_fd(path):
    """연간 재산공시 PDF → Schedule A(자산) 레코드 리스트.
    레코드 기준줄 = 금액(Value) 열이 '$'/'None'/'Over' 로 시작하고, 소유자(SP/JT/DC) 나 자산명이 있는 줄.
    자산명은 다음 줄로(코드 [XX] 가 나올 때까지), 금액은 다음 줄로 이어질 수 있고, 하위 보유(⇒)는 부모 줄과
    자식 줄이 한 자산을 이룬다(예: 'A. Advisory … ⇒' + 'Bank of Montreal … [CS]', 금액은 두 줄에 걸침).
    """
    doc = open_pdf(path)
    C = fd_find_columns(doc)
    rows = []
    for pi, page in enumerate(doc):
        for yc, ws in lines_of(page):
            joined = " ".join(w[4] for w in ws)
            ab = band(ws, *C["asset"]).strip()
            ob = band(ws, *C["owner"]).strip()
            vb = band(ws, *C["value"]).strip()
            starts_val = bool(vb) and (vb.startswith("$") or vb.startswith("None") or vb[:4].lower() == "over")
            first = ws[0][4] if ws else ""
            meta = bool(re.search(r"[\u0250-\u02af]", first))       # Location:/Description:/Filing Status: …
            junk = any(j in joined for j in FD_JUNK) or (joined.startswith("Asset") and "Owner" in joined)
            rows.append(dict(pg=pi + 1, joined=joined, dec=fd_dec(joined), ab=ab, ob=ob, vb=vb,
                             starts_val=starts_val, meta=meta, junk=junk))
    records = []
    schedule = None
    cur = None
    pre = []
    meta_wrap = False

    def finalize():
        nonlocal cur
        if not cur:
            return
        asset = re.sub(r"\s+", " ", " ".join(cur["asset"])).strip()
        val = " ".join(cur["val"]).strip()
        lo, hi = parse_amount_str(val)
        if lo is None and "None" in val:
            lo = hi = 0.0
        tk = re.findall(r"\(([A-Z][A-Z0-9.\-]{0,7})\)", asset)
        records.append([cur["page"], asset, cur["code"], (tk[-1] if tk else None), cur["owner"],
                        re.sub(r"\s+", " ", val), num(lo), num(hi)])
        cur = None

    def val_complete(rec):
        txt = " ".join(rec["val"]).strip()
        if not txt:
            return False
        if txt.startswith("None"):
            return True
        lo, hi = parse_amount_str(txt)
        return lo is not None and hi is not None

    def cur_open_val():
        if not cur or cur["meta"]:
            return False
        return bool(cur["val"]) and not val_complete(cur) and any("$" in v for v in cur["val"])

    def is_anchor(r):
        if not r["starts_val"]:
            return False
        if cur_open_val():
            return False
        if r["ob"]:
            return True
        if r["ab"] and not FD_CODE_ONLY.match(r["ab"]):
            return True
        if cur is None or cur["meta"]:
            return True
        return val_complete(cur)

    n = len(rows)
    for i, r in enumerate(rows):
        if r["dec"].startswith("Schedule "):
            m = re.match(r"Schedule ([A-Z]):", r["dec"])
            if m:
                schedule = m.group(1)
                if schedule != "A":
                    break
                continue
        if schedule != "A" or r["junk"]:
            continue
        if r["meta"]:
            if cur:
                cur["meta"] = True
            meta_wrap = True
            continue
        if is_anchor(r):
            pre_asset = pre[:]
            finalize()
            pre = []
            meta_wrap = False
            # 기준줄의 자산 칸에 새 자산명이 있으면, 앞서 코드 [XX] 로 끝난 '금액 칸이 비어 있던 레코드' 는
            # 따로 기록으로 남긴다. 기준줄의 자산 칸이 비었거나 코드뿐이면 앞 줄들은 이 레코드의 자산명 이어쓰기다.
            if r["ab"] and not FD_CODE_ONLY.match(r["ab"]):
                grp = []
                for part in pre_asset:
                    grp.append(part)
                    if FD_CODE_RE.search(part):
                        nm = re.sub(r"\s+", " ", " ".join(grp)).strip()
                        cd = FD_CODE_RE.search(part).group(1)
                        tk = re.findall(r"\(([A-Z][A-Z0-9.\-]{0,7})\)", nm)
                        records.append([r["pg"], nm, cd, (tk[-1] if tk else None), "", "", None, None])
                        grp = []
                rest = grp
            else:
                rest = pre_asset
            initial = rest + ([r["ab"]] if r["ab"] else [])
            code = None
            for part in initial:
                mc = FD_CODE_RE.search(part)
                if mc:
                    code = mc.group(1)
            cur = dict(page=r["pg"], asset=initial, owner=r["ob"], val=[r["vb"]], code=code, meta=False)
            continue
        if r["vb"] and cur and not cur["meta"] and cur_open_val():
            cur["val"].append(r["vb"])
        if r["ab"]:
            if meta_wrap:
                # 설명(Description) 이어쓰기 줄과 다음 레코드의 자산명 첫 줄을 가른다:
                # 다음 의미줄이 '코드만 있거나 자산명이 빈' 기준줄이면 → 다음 레코드의 자산명.
                nxt = None
                for k in range(i + 1, n):
                    if rows[k]["junk"] or rows[k]["dec"].startswith("Schedule "):
                        continue
                    nxt = rows[k]
                    break
                if nxt is not None and nxt["starts_val"] and (not nxt["ab"] or FD_CODE_ONLY.match(nxt["ab"])):
                    meta_wrap = False
                    pre.append(r["ab"])
            elif cur and not cur["meta"] and cur["code"] is None:
                cur["asset"].append(r["ab"])
                mc = FD_CODE_RE.search(r["ab"])
                if mc:
                    cur["code"] = mc.group(1)
            else:
                pre.append(r["ab"])
    finalize()
    return records


# ─────────────────────────── 인덱스·PDF 가져오기 ───────────────────────────
def load_index(year, pdf_dirs, refresh=False):
    fp = None
    if pdf_dirs:
        for d in pdf_dirs:
            cand = os.path.join(d, f"{year}FD.txt")
            if os.path.exists(cand):
                fp = cand
                break
    if fp is None:
        z = http_get(f"{BASE}/financial-pdfs/{year}FD.zip")
        with zipfile.ZipFile(io.BytesIO(z)) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".txt"))
            text = zf.read(name).decode("utf-8", "replace")
        time.sleep(0.3)
    else:
        text = open(fp, encoding="utf-8").read()
    rows = list(csv.DictReader(io.StringIO(text), delimiter="\t"))
    for r in rows:
        r["_year"] = str(year)
    return rows


class PdfStore:
    """PDF 를 먼저 --pdf-dir 에서 찾고, 없으면 House Clerk 에서 내려받아 임시 폴더에 둔다"""

    def __init__(self, local_dirs, workdir):
        self.local_dirs = local_dirs or []
        self.workdir = workdir
        self.downloaded = 0
        os.makedirs(workdir, exist_ok=True)

    def get(self, kind, year, docid):
        fn = f"{docid}.pdf"
        for d in self.local_dirs:
            for sub in ("", "pdfs", "ptr2025", "ann"):
                cand = os.path.join(d, sub, fn)
                if os.path.exists(cand) and os.path.getsize(cand) > 1000:
                    return cand
        out = os.path.join(self.workdir, fn)
        if os.path.exists(out) and os.path.getsize(out) > 1000:
            return out
        if kind == "ptr":
            url = f"{BASE}/ptr-pdfs/{year}/{docid}.pdf"
        else:
            url = f"{BASE}/financial-pdfs/{year}/{docid}.pdf"
        data = http_get(url)
        with open(out, "wb") as f:
            f.write(data)
        self.downloaded += 1
        time.sleep(0.4)
        return out


def efiled(docid):
    return len(docid) == 8


# ─────────────────────────── 사람별 데이터 만들기 ───────────────────────────
def is_sec(code):
    return code in SEC_CODES


def clean_asset(asset, code=None):
    s = re.sub(r"\s*\[[A-Z0-9]{2}\]\s*$", "", asset or "").strip()
    return s or (asset or "")


def display_name(asset, ticker=None):
    """하위 보유(⇒) 사슬에서 화면에 보여 줄 자산명 한 토막을 고른다.
    티커가 있으면 '(티커)' 가 붙은 토막, 없으면 자산 코드 '[XX]' 가 붙은 토막(없으면 가장 긴 토막)을 고르고
    코드 뒤에 이어 붙은 계좌·신탁 이름은 잘라 낸다(예: 'Microsoft … (MSFT) [ST] Morgan Stanley - Select UMA' → 'Microsoft … (MSFT)')."""
    s = asset or ""
    parts = [p.strip() for p in s.split("⇒") if p.strip()]
    if not parts:
        return clean_asset(s)
    pick = None
    if ticker:
        pick = next((p for p in parts if f"({ticker})" in p), None)
    if pick is None:
        pick = next((p for p in parts if re.search(r"\[[A-Z0-9]{2}\]", p)), None)
    if pick is None:
        pick = max(parts, key=len)
    pick = re.sub(r"\s*\[[A-Z0-9]{2}\].*$", "", pick).strip()
    return pick or clean_asset(s)


def person_data(cfg, rows_all, cache, store, years, today):
    key, last, sdist, first_hint, ko, party = cfg
    mine = [r for r in rows_all if r["Last"] == last and r["StateDst"] == sdist]
    ptrs = [r for r in mine if r["FilingType"] == "P"]
    ons = [r for r in mine if r["FilingType"] == "O"]

    ptr_e = sorted([r for r in ptrs if efiled(r["DocID"])], key=lambda r: parse_mdY(r["FilingDate"]))
    ptr_scan = [r for r in ptrs if not efiled(r["DocID"])]
    on_e = sorted([r for r in ons if efiled(r["DocID"])], key=lambda r: parse_mdY(r["FilingDate"]))
    on_scan = [r for r in ons if not efiled(r["DocID"])]

    ptr_cache = cache.setdefault("ptr", {})
    ann_cache = cache.setdefault("annual", {})
    trades = []
    ptr_2026_rows = 0
    ptr_2026_amount = 0.0
    ptr_2026_filings = 0
    filings_meta = []
    for r in ptr_e:
        docid = r["DocID"]
        year = r["_year"]
        ent = ptr_cache.get(docid)
        if ent is None:
            path = store.get("ptr", year, docid)
            ent = {"f": iso(r["FilingDate"]), "y": int(year), "rows": parse_ptr(path)}
            ptr_cache[docid] = ent
        filings_meta.append({"docid": docid, "year": int(year), "filed": ent["f"], "rows": len(ent["rows"])})
        for row in ent["rows"]:
            d, typ, owner, asset, code, ticker, amt, lo, hi, notif, page = row
            trades.append(dict(d=d, t=typ, o=owner, n=asset, k=ticker, c=code, a=amt, l=lo, h=hi, nf=notif,
                               f=ent["f"], id=docid, y=ent["y"], p=page))
            if year == str(PTR_YEAR):
                ptr_2026_rows += 1
                if lo is not None and hi is not None:
                    ptr_2026_amount += (lo + hi) / 2
    ptr_2026_filings = sum(1 for f in filings_meta if f["year"] == PTR_YEAR)

    # 연간 재산공시: 가장 최근 전자제출 O 공시
    annual = None
    holdings = []
    donut = []
    net_est = sec_est = 0.0
    net_lo = net_hi = 0.0
    if on_e:
        o = on_e[-1]
        docid = o["DocID"]
        ent = ann_cache.get(docid)
        if ent is None:
            path = store.get("fd", o["_year"], docid)
            ent = {"f": iso(o["FilingDate"]), "y": int(o["Year"]), "recs": parse_fd(path)}
            ann_cache[docid] = ent
        recs = ent["recs"]
        for page, asset, code, ticker, owner, val, lo, hi in recs:
            if lo is None or hi is None:
                continue
            est = (lo + hi) / 2
            net_lo += lo
            net_hi += hi
            net_est += est
            if is_sec(code):
                sec_est += est
        groups = {}
        for page, asset, code, ticker, owner, val, lo, hi in recs:
            if not is_sec(code) or lo is None or hi is None:
                continue
            est = (lo + hi) / 2
            if est <= 0:
                continue
            dname = display_name(asset, ticker)
            gkey = ticker or dname.lower()
            g = groups.setdefault(gkey, dict(name=dname, ticker=ticker, code=code,
                                             est=0.0, lo=0.0, hi=0.0, owners=[], n=0))
            g["est"] += est
            g["lo"] += lo
            g["hi"] += hi
            g["n"] += 1
            if owner and owner not in g["owners"]:
                g["owners"].append(owner)
            if len(dname) < len(g["name"]):
                g["name"] = dname
        glist = sorted(groups.values(), key=lambda g: -g["est"])
        for i, g in enumerate(glist[:12]):
            holdings.append(dict(name=g["name"], ticker=g["ticker"], code=g["code"],
                                 cat=ASSET_CODE_KO.get(g["code"], g["code"] or "기타"),
                                 est=int(round(g["est"])), lo=int(round(g["lo"])), hi=int(round(g["hi"])),
                                 pct=round(g["est"] / sec_est * 100, 1) if sec_est else 0,
                                 owners="·".join(g["owners"])))
        for g in glist[:DONUT_SLICES]:
            donut.append(dict(label=(g["ticker"] or g["name"][:18] + ("…" if len(g["name"]) > 18 else "")),
                              name=g["name"], ticker=g["ticker"], code=g["code"],
                              est=int(round(g["est"])), pct=round(g["est"] / sec_est * 100, 1) if sec_est else 0))
        rest = glist[DONUT_SLICES:]
        if rest:
            rest_est = sum(g["est"] for g in rest)
            donut.append(dict(label=f"기타 {len(rest)}종목", name=f"그 밖의 {SEC_LABEL} {len(rest)}종목",
                              ticker=None, code=None, est=int(round(rest_est)),
                              pct=round(rest_est / sec_est * 100, 1) if sec_est else 0, rest=True))
        annual = dict(year=ent["y"], filed=ent["f"], docid=docid,
                      url=f"{BASE}/financial-pdfs/{o['_year']}/{docid}.pdf",
                      n_assets=len(recs), scanned_skipped=len(on_scan))

    # 최근 거래: 최신 거래일 순
    trades.sort(key=lambda t: (t["d"] or "", t["nf"] or "", t["id"] or ""), reverse=True)
    trades_total = len(trades)
    latest = trades[0]["d"] if trades else None
    trades_out = trades[:TRADE_LIMIT]

    # 현역 검증: 가장 최근 PTR PDF 머리(Status/State) 와 최신 공시일
    status = None
    state_dst_pdf = None
    if ptr_e:
        path = store.get("ptr", ptr_e[-1]["_year"], ptr_e[-1]["DocID"])
        mt = ptr_meta(path)
        status, state_dst_pdf = mt["status"], mt["state_dst"]

    latest_filed = max([iso(r["FilingDate"]) for r in ptr_e] + ([annual["filed"]] if annual else []), default=None)
    return dict(
        id=key, name=(f"{first_hint} {last}").strip(),
        name_ko=ko, party=party, party_ko=PARTY_KO.get(party, party),
        state=sdist[:2], district=sdist[2:], state_dst=sdist, chamber="House",
        incumbency={"status": status, "state_dst_pdf": state_dst_pdf,
                    "verified_member": (status == "Member" and state_dst_pdf == sdist) if status else None},
        latest_filed=latest_filed, latest_trade=latest,
        ptr_filings_total=len(ptrs), ptr_filings_efiled=len(ptr_e), ptr_scanned_skipped=len(ptr_scan),
        ptr_2026_filings=ptr_2026_filings, ptr_2026_rows=ptr_2026_rows,
        ptr_2026_amount_est=int(round(ptr_2026_amount)),
        trades_total=trades_total, trades_shown=len(trades_out), trade_limit=TRADE_LIMIT,
        annual=annual, net_worth_est=int(round(net_est)), net_worth_lo=int(round(net_lo)), net_worth_hi=int(round(net_hi)),
        securities_est=int(round(sec_est)), securities_pct=round(sec_est / net_est * 100, 1) if net_est else 0,
        holdings=holdings, donut=donut, trades=trades_out,
        ptr_index=[{"docid": f["docid"], "filed": f["filed"], "year": f["year"], "rows": f["rows"]} for f in filings_meta],
    )


# ─────────────────────────── 선정 순위(재현용) ───────────────────────────
def rank_candidates(rows_all, store, cache, top_n=15):
    from collections import defaultdict
    ptrs = [r for r in rows_all if r["FilingType"] == "P"]
    ons = [r for r in rows_all if r["FilingType"] == "O"]
    on_e = set((r["Last"], r["StateDst"]) for r in ons if efiled(r["DocID"]))
    by = defaultdict(list)
    for r in ptrs:
        by[(r["Last"], r["StateDst"])].append(r)
    pool = []
    for k, v in by.items():
        if len(v) >= 4 and all(efiled(r["DocID"]) for r in v) and k in on_e:
            pool.append(k)
    ptr_cache = cache.setdefault("ptr", {})
    stats = []
    for k in pool:
        amt = 0.0
        rows_n = 0
        for r in by[k]:
            ent = ptr_cache.get(r["DocID"])
            if ent is None:
                ent = {"f": iso(r["FilingDate"]), "y": int(r["_year"]), "rows": parse_ptr(store.get("ptr", r["_year"], r["DocID"]))}
                ptr_cache[r["DocID"]] = ent
            for row in ent["rows"]:
                rows_n += 1
                if row[7] is not None and row[8] is not None:
                    amt += (row[7] + row[8]) / 2
        stats.append((k[0], k[1], len(by[k]), rows_n, amt))
    stats.sort(key=lambda s: -s[4])
    print(f"{'이름':<14}{'주':<6}{'PTR':>4}{'행':>6}{'거래대금추정':>16}")
    for name, st, n, rows_n, amt in stats[:top_n]:
        print(f"{name:<14}{st:<6}{n:>4}{rows_n:>6}{amt/1e6:>13.1f}M")
    return stats


# ─────────────────────────── main ───────────────────────────
VOLATILE_JSON_KEYS = ("as_of", "generated_at")


def disclosure_content(d):
    """실행 시각 메타(as_of·generated_at)를 뺀 공시 본문 — 빈 커밋 방지 비교용"""
    if not isinstance(d, dict):
        return d
    return {k: v for k, v in d.items() if k not in VOLATILE_JSON_KEYS}


def same_disclosure_content(old, new):
    """기존 JSON 과 새 JSON 이 실행 시각 메타를 빼면 완전히 같은가"""
    return isinstance(old, dict) and disclosure_content(old) == disclosure_content(new)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def write_text_if_changed(path, text):
    """기존 파일과 내용이 같으면 건드리지 않는다. 실제로 썼으면 True"""
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rank", type=int, default=0, help="후보 순위표만 출력(선정 근거 확인)")
    ap.add_argument("--years", default="", help="인덱스 연도(쉼표). 기본: 올해·작년")
    ap.add_argument("--pdf-dir", action="append", default=[], help="먼저 찾아볼 PDF 폴더(반복 가능)")
    ap.add_argument("--workdir", default=os.environ.get("CONGRESS_PDF_DIR", os.path.join(HERE, ".congress_pdfs")),
                    help="내려받은 PDF 임시 폴더")
    ap.add_argument("--out", default=OUT_PATH)
    ap.add_argument("--cache", default=CACHE_PATH)
    ap.add_argument("--no-cache", action="store_true", help="캐시를 읽지 않고 전부 다시 파싱")
    ap.add_argument("--ocr-probe", default="", help="개발용: 지정한 PDF 한 건을 OCR fallback 포함으로 읽어 추출량만 출력")
    args = ap.parse_args()

    if args.ocr_probe:
        probe = args.ocr_probe
        doc = open_pdf(probe)
        pages = list(doc)
        words = sum(len(pg.get_text("words") or []) for pg in pages)
        chars = sum(len((pg.get_text() or "").strip()) for pg in pages)
        print(f"OCR probe {os.path.basename(probe)} — 쪽 {len(pages)} · 단어 {words} · 문자 {chars} · OCR 사용 {doc.ocr_used}쪽")
        rows = parse_ptr(probe)
        print(f"  parse_ptr 거래 행 {len(rows)}건")
        for r in rows[:5]:
            print("  ", r)
        print(f"  OCR 통계 — 쪽 {OCR_STATS['pages']} · 실패 {OCR_STATS['failed']} · 건너뜀 {OCR_STATS['skipped']} · {OCR_STATS['seconds']:.1f}초")
        return

    today = dt.datetime.now(KST).date()
    years = [int(y) for y in args.years.split(",") if y.strip()] if args.years else [today.year, today.year - 1]
    rows_all = []
    loaded_years = []
    for y in years:
        try:
            rows_all += load_index(y, args.pdf_dir)
            loaded_years.append(y)
        except RuntimeError as e:
            if "HTTP Error 404" not in str(e):
                raise
            print(f"[경고] {y}FD.zip 아직 없음(404) — {y}년 인덱스 건너뜀", file=sys.stderr)
    # 연초에는 올해 FD 인덱스가 아직 공개되지 않는다(예: 2027-01-01의 2027FD.zip) → 기본 2개 연도가 찰 때까지 그 전 해로 내려가며 보충
    if not args.years:
        y = min(years) - 1
        while len(loaded_years) < 2 and y >= today.year - 3:
            try:
                rows_all += load_index(y, args.pdf_dir)
                loaded_years.append(y)
            except RuntimeError as e:
                if "HTTP Error 404" not in str(e):
                    raise
                print(f"[경고] {y}FD.zip 아직 없음(404) — {y}년 인덱스 건너뜀", file=sys.stderr)
            y -= 1
    if not loaded_years:
        raise RuntimeError(f"인덱스 연도를 하나도 불러오지 못함: {years}")
    years = loaded_years
    store = PdfStore(args.pdf_dir, args.workdir)
    cache = {"ptr": {}, "annual": {}}
    if os.path.exists(args.cache) and not args.no_cache:
        try:
            cache = json.load(open(args.cache, encoding="utf-8"))
            cache.setdefault("ptr", {})
            cache.setdefault("annual", {})
        except Exception as e:  # noqa: BLE001
            print("캐시 무시:", e, file=sys.stderr)

    if args.rank:
        rank_candidates(rows_all, store, cache, top_n=args.rank)
        with open(args.cache, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
        return

    people = [person_data(cfg, rows_all, cache, store, years, today) for cfg in PEOPLE]
    people.sort(key=lambda p: -p["ptr_2026_amount_est"])

    # 캐시 정리 — 지금 대상에게 쓰는 DocID 만 남긴다(ptr_index 는 캐시 정리용 내부 값이라 JSON 에는 넣지 않는다)
    used_ptr = {d["docid"] for p in people for d in p["ptr_index"]}
    for p in people:
        p.pop("ptr_index", None)
    used_ann = {p["annual"]["docid"] for p in people if p["annual"]}
    cache["ptr"] = {k: v for k, v in cache["ptr"].items() if k in used_ptr}
    cache["annual"] = {k: v for k, v in cache["annual"].items() if k in used_ann}

    latest_idx = max((iso(r["FilingDate"]) for r in rows_all if r["FilingType"] == "P" and iso(r["FilingDate"])), default=None)
    out = {
        "title": "미국 하원 주요 인사 보유주식·최근 거래",
        "as_of": today.isoformat(),
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {
            "name": "U.S. House Clerk Financial Disclosures",
            "index": "https://disclosures-clerk.house.gov/FinancialDisclosure",
            "ptr_pdf": f"{BASE}/ptr-pdfs/{{year}}/{{docid}}.pdf",
            "fd_pdf": f"{BASE}/financial-pdfs/{{year}}/{{docid}}.pdf",
            "index_years": years,
            "latest_ptr_filing_in_index": latest_idx,
        },
        "disclaimer": "금액은 공시된 금액 구간의 중점 기준 추정치입니다(실제 금액 아님). 연간 재산공시는 제출일 기준 가장 최근 것이며, 거래 보고(PTR)는 거래 후 최대 30~45일 늦게 공시됩니다. 투자 권유가 아닌 참고 자료입니다.",
        "selection": dict(SELECTION_NOTE, ranking=[dict(name=p["name"], state_dst=p["state_dst"],
                                                          ptr_2026=p["ptr_2026_filings"], rows=p["ptr_2026_rows"],
                                                          amount_est=p["ptr_2026_amount_est"]) for p in people]),
        "people": people,
    }
    # ① 빈 커밋 방지 — as_of·generated_at 만 바뀌고 공시 본문(보유·PTR·수치)이 그대로면 기존 JSON 을 그대로 둔다.
    #    본문이 하나라도 달라졌으면 as_of·generated_at 을 새로 붙여 정상 저장(=봇 커밋·푸시).
    out_text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    prev_out = read_json(args.out)
    if same_disclosure_content(prev_out, out):
        print(f"변동 없음 — 공시 본문이 기존 파일과 같아 덮어쓰지 않음(as_of {prev_out.get('as_of')} 유지)")
    else:
        write_text_if_changed(args.out, out_text)
        print(f"저장 {args.out} ({len(out_text.encode('utf-8'))/1024:.0f}KB) — 공시 내용 변경")
    cache_text = json.dumps(cache, ensure_ascii=False, separators=(",", ":"))
    cache_wrote = write_text_if_changed(args.cache, cache_text)
    print(f"캐시 {args.cache} ({len(cache_text.encode('utf-8'))/1024:.0f}KB) {'갱신' if cache_wrote else '변동 없음'}"
          f" · PDF 새로 받음 {store.downloaded}건 · 인원 {len(people)}명"
          f" · OCR {OCR_STATS['pages']}쪽(실패 {OCR_STATS['failed']} · 건너뜀 {OCR_STATS['skipped']})")
    for p in people:
        print(f"  {p['name']:<16} {p['state_dst']:<5} PTR {p['ptr_2026_filings']:>2}건/{p['ptr_2026_rows']:>4}행 "
              f"${p['ptr_2026_amount_est']/1e6:>6.1f}M · 순자산추정 ${p['net_worth_est']/1e6:>6.1f}M · 거래 {p['trades_total']:>4}건"
              f" · 주식ETF ${p['securities_est']/1e6:>5.1f}M({p['securities_pct']:>4.1f}%) · 현역 {p['incumbency']['verified_member']}")


if __name__ == "__main__":
    main()
