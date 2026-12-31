# -*- coding: utf-8 -*-
"""05_metrics.sql 스냅샷 회귀 테스트용 결정적 합성 픽스처.

외부 네트워크·DB 없이 같은 입력이면 언제 어디서 실행해도 같은 값이 나오는
합성 종목·시세·수급을 만든다. 난수 모듈(random)을 쓰지 않고 종목코드·날짜로
부터 결정론적 사인/선형 함수만 사용하므로 Python 버전이 달라져도 동일하다.

커버하는 계산 경로
  - 이동평균 MA5/10/20/60/120 (120일 이력 충족 종목 + 미달 종목)
  - 거래대금·거래량 20일 평균/비율, 90일 누적 거래대금
  - 250일 신고가(high_period/high_period_date/is_new_high/near_high) + 52주 라벨
  - 전일까지 20일 평균 거래량(v4: vol_ratio20_prev 200% 돌파일)
  - 상장 이후 전일까지 최고 종가 돌파(is_new_high_all)
  - 수급 누적(5/20일), 5일 선형회귀 기울기(regr_slope), 연속 동반매수/매도
  - flow_lead(FOREIGN_LEAD/INST_LEAD/SYNC/DIVERGE/NONE), inst_lead_field
  - 시총 가중 순위(weight_rank/cap_rank/pick_score)
  - 개별 RS20/RS5 + 백분위(percent_rank)
  - 위쪽 매물대 24등분(above_high_supply_eok)
  - 업종 RS20/RS5·순위·5위 연속일(sector_daily), 3종목 미만 업종 제외, sector_override
  - 시장 레짐 RISK_ON / NEUTRAL / RISK_OFF
  - security_type != 'STOCK'(ETF) 제외, 일부 날짜 시세 결측·수급 행 결측
"""
import datetime
import math

END_DATE = datetime.date(2026, 6, 30)
N_DAYS = 270              # 52주 신고가 라벨(span>=250)까지 도달
WINDOW_DAYS = 3           # 스냅샷으로 비교할 마지막 거래일 수


def trading_dates(n=N_DAYS, end=END_DATE):
    """평일 기준 거래일 n개(결정적). 실제 휴장일은 고려하지 않는다."""
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= datetime.timedelta(days=1)
    return list(reversed(out))


# code, name, market, sector_krx, security_type, 계수(기본가, 일변화, 파동진폭, 파동주기)
STOCKS = [
    ("000101", "반도체테스트A", "KOSPI",  "반도체", "STOCK", (10000.0, 38.0, 260.0, 17.0)),
    ("000102", "반도체테스트B", "KOSPI",  "반도체", "STOCK", (20000.0, 22.0, 410.0, 23.0)),
    ("000103", "반도체테스트C", "KOSPI",  "반도체", "STOCK", (8000.0, -9.0, 150.0, 13.0)),
    ("000104", "반도체테스트D", "KOSPI",  "반도체", "STOCK", (15000.0, 12.0, 520.0, 19.0)),
    ("000201", "바이오테스트A", "KOSDAQ", "바이오", "STOCK", (30000.0, 55.0, 380.0, 29.0)),
    ("000202", "바이오테스트B", "KOSDAQ", "바이오", "STOCK", (12000.0, -14.0, 200.0, 11.0)),
    ("000203", "바이오테스트C", "KOSDAQ", "바이오", "STOCK", (5000.0, 3.0, 90.0, 7.0)),
    ("000301", "화학테스트A", "KOSPI",  "화학", "STOCK", (18000.0, 16.0, 300.0, 31.0)),
    ("000302", "화학테스트B", "KOSPI",  "화학", "STOCK", (9000.0, -4.0, 120.0, 15.0)),
    ("000303", "화학테스트C", "KOSPI",  "화학", "STOCK", (11000.0, 27.0, 210.0, 21.0)),
    ("000900", "ETF테스트",    "KOSPI",  "반도체", "ETF",  (25000.0, 11.0, 160.0, 17.0)),
]
SECTOR_OVERRIDES = [
    ("000303", "바이오", "테스트: 업종 보정으로 화학(2종목<3) → 바이오(4종목)로 이동"),
]
SKIP_PRICE = {("000104", 150)}          # 시세 결측 1일(창 계산은 행 기준)
SKIP_FLOW = {("000203", 243)}           # 수급 행 결측 1일(COALESCE 0 경로)
NO_FLOW_COLUMNS = {("000203", 244)}     # 수급 행은 있으나 모든 값 NULL인 날


def _close_at(k, i, n):
    base, drift, amp, period = k
    px = base + drift * i + amp * math.sin((i + 3) / period * 2 * math.pi)
    if i == n - 1:
        # 마지막 날 종목별 이벤트: 급등(+8%대) / 급락 / 변동 없음
        if abs(drift) > 20:
            px *= 1.032 if drift > 0 else 0.972
        elif drift < 0:
            px *= 0.985
    return int(round(px))


def _volume_at(code_num, i, n, close, prev_close):
    base = 120000 + (code_num % 9) * 17000
    vol = int(round(base * (1.0 + 0.45 * math.sin((i + code_num) / 9.0))))
    if i == n - 1:
        # 000101: 전일까지 20일 평균 대비 200% 이상 거래량 폭증일
        if code_num == 101:
            vol = base * 5
        # 000201: 거래량 감소
        elif code_num == 201:
            vol = base // 3
    if prev_close and abs(close / prev_close - 1) > 0.02:
        vol = int(vol * 1.6)
    return max(vol, 1000)


def _flow_at(code_num, i, n):
    """종목·날짜별 순매수 거래대금(원). 부호가 뚜렷하게 갈리도록 구성."""
    scale = 1_000_000_000  # 10억
    sign_foreign = {101: 1, 102: 1, 103: -1, 104: 1, 201: 1, 202: -1, 203: 0, 301: 1, 302: -1, 303: 1, 900: 1}[code_num]
    sign_inst = {101: 1, 102: -1, 103: -1, 104: 0, 201: -1, 202: -1, 203: 0, 301: -1, 302: -1, 303: 1, 900: 1}[code_num]
    # 연속 동반매수/매도가 3일 이상 이어지는 구간 + 날짜별 잔물결
    wave = 1.0 + 0.25 * math.sin((i + code_num) / 6.0)
    f = int(round(sign_foreign * scale * wave * (1 + (code_num % 5) * 0.1)))
    inst = int(round(sign_inst * scale * (0.7 + (code_num % 3) * 0.2) * (1.0 + 0.2 * math.cos(i / 8.0))))
    if i == n - 1 and code_num in (101, 102):
        inst = abs(inst) if code_num == 101 else -abs(inst)
    individual = -(f + inst)   # 투자자 주체 순매수 합계 0
    fin = int(round(inst * 0.45))
    trust = int(round(inst * 0.30))
    pension = int(round(inst * 0.20))
    pe = inst - fin - trust - pension
    return {
        "foreign_net": f, "inst_net": inst, "fin_inv_net": fin,
        "inv_trust_net": trust, "pension_net": pension, "pe_net": pe,
        "individual_net": individual,
    }


def build_fixture():
    dates = trading_dates()
    n = len(dates)
    iso_dates = [d.isoformat() for d in dates]

    def listed_shares_of(code):
        # 시총 2조 이상(v4 조건 ④)을 만족하는 대형주 2종목 포함
        if code == "000101":
            return 300_000_000
        if code == "000201":
            return 150_000_000
        return 1_000_000 + int(code) % 97 * 10_000

    stocks_rows = []
    for code, name, market, sector, sec_type, _k in STOCKS:
        stocks_rows.append([
            code, name, market, sec_type, sector, None, None,
            listed_shares_of(code), False, False, None, True,
            iso_dates[0], iso_dates[-1],
        ])

    price_rows, flow_rows = [], []
    running_net = {m: {d: 0 for d in iso_dates} for m in ("KOSPI", "KOSDAQ")}
    for code, name, market, sector, sec_type, k in STOCKS:
        code_num = int(code) % 1000
        listed = listed_shares_of(code)
        prev = None
        for i, d in enumerate(dates):
            if (code, i) in SKIP_PRICE:
                continue
            close = _close_at(k, i, n)
            if prev is None:
                pct = 0.0
            else:
                pct = round((close / prev - 1) * 100, 4)
            vol = _volume_at(code_num, i, n, close, prev)
            amount = close * vol
            mcap = close * listed
            price_rows.append([
                iso_dates[i], code, close, close, close, close,
                close - (prev or close), pct, vol, amount, mcap, listed, "TEST", False,
            ])
            prev = close
            # 시장 합계(레짐 판정용)는 STOCK + KOSPI/KOSDAQ 만(ETF 제외)
            if sec_type == "STOCK" and market in ("KOSPI", "KOSDAQ"):
                fl = _flow_at(code_num, i, n)
                running_net[market][iso_dates[i]] += fl["foreign_net"] + fl["inst_net"]

            if (code, i) in SKIP_FLOW:
                continue
            if (code, i) in NO_FLOW_COLUMNS:
                flow_rows.append([iso_dates[i], code, None, None, None, None, None, None, None, "TEST", False])
            else:
                fl = _flow_at(code_num, i, n)
                flow_rows.append([
                    iso_dates[i], code, fl["foreign_net"], fl["inst_net"], fl["fin_inv_net"],
                    fl["inv_trust_net"], fl["pension_net"], fl["pe_net"], fl["individual_net"],
                    "TEST", False,
                ])

    # 레짐 3종을 모두 만들도록 스냅샷 창 마지막 3일에 지수 값을 미리 심는다.
    #   D-3 KOSPI : 지수>MA20 + 순매수>0 → RISK_ON
    #   D-3 KOSDAQ: 지수 NULL          → NEUTRAL (미수집 경로)
    #   D-2 KOSPI : 지수<MA20 + 순매수>0 → NEUTRAL (한 조건만)
    #   D-2 KOSDAQ: 지수<MA20 + 순매수<0 → RISK_OFF
    #   D-1       : 지수 시드 없음       → NEUTRAL
    start_i = n - WINDOW_DAYS
    seed_rows = []
    for offset, market in ((0, "KOSPI"), (0, "KOSDAQ"), (1, "KOSPI"), (1, "KOSDAQ")):
        d = iso_dates[start_i + offset]
        net = running_net[market][d]
        if offset == 0 and market == "KOSPI":
            seed_rows.append([d, market, 2700.0, None, None, 2650.0])
        elif offset == 0 and market == "KOSDAQ":
            seed_rows.append([d, market, None, None, None, None])
        else:
            seed_rows.append([d, market, 2600.0, None, None, 2650.0])
        # net 부호가 설계와 반대로 뒤집히면 픽스처가 레짐 커버리지를 잃으므로 미리 알린다
        if offset == 0 and market == "KOSPI":
            assert net > 0, f"KOSPI {d} 순매수 합계가 양수여야 RISK_ON 검증"
        if offset == 0 and market == "KOSDAQ":
            assert net < 0, f"KOSDAQ {d} 순매수 합계가 음수여야 NULL 지수→NEUTRAL 검증"
        if offset == 1 and market == "KOSPI":
            assert net > 0, f"KOSPI {d} 순매수 합계가 양수여야 NEUTRAL(한 조건) 검증"
        if offset == 1 and market == "KOSDAQ":
            assert net < 0, f"KOSDAQ {d} 순매수 합계가 음수여야 RISK_OFF 검증"

    return {
        "meta": {
            "end_date": iso_dates[-1],
            "start_date": iso_dates[start_i],
            "lookback": (dates[start_i] - datetime.timedelta(days=400)).isoformat(),
            "n_dates": n,
            "n_price_rows": len(price_rows),
            "n_flow_rows": len(flow_rows),
        },
        "tables": [
            {
                "name": "stocks",
                "columns": ["code", "name", "market", "security_type", "sector_krx",
                            "sector_kis", "sector_kis_lcls", "listed_shares",
                            "is_admin_issue", "is_trade_halt", "market_warn", "is_active",
                            "first_seen", "last_seen"],
                "rows": stocks_rows,
            },
            {
                "name": "sector_override",
                "columns": ["code", "sector_override", "note"],
                "rows": [list(r) for r in SECTOR_OVERRIDES],
            },
            {
                "name": "daily_price",
                "columns": ["trade_date", "code", "open", "high", "low", "close",
                            "change", "change_pct", "volume", "trade_amount",
                            "market_cap", "listed_shares", "source", "is_partial"],
                "rows": price_rows,
            },
            {
                "name": "daily_flow",
                "columns": ["trade_date", "code", "foreign_net", "inst_net", "fin_inv_net",
                            "inv_trust_net", "pension_net", "pe_net", "individual_net",
                            "source", "is_partial"],
                "rows": flow_rows,
            },
            {
                "name": "market_daily",
                "columns": ["trade_date", "market", "index_close", "index_change",
                            "index_change_pct", "index_ma20"],
                "rows": seed_rows,
            },
        ],
    }


if __name__ == "__main__":
    import json
    fx = build_fixture()
    print(json.dumps(fx["meta"], ensure_ascii=False, indent=2))
