# -*- coding: utf-8 -*-
"""
STOCK RADAR · 전략별 가상 포지션 엔진 (추세추종 / 종가베팅 / AI추천)
==========================================================================
06_signals.sql이 만든 V4_CAND_TREND_3 / V4_CAND_CLOSEBET_3(3단계 통과 종목)
를 받아, 포지션 상태가 있어야만 판정할 수 있는 매수·불타기·매도를 처리합니다.
AI추천(AIPICK)은 06_signals.sql 후보가 아니라 ai_brief 테이블의 '추천 종목(picks)'을 입력으로 씁니다.

세 전략은 완전히 독립적으로 운용됩니다 — 추세추종이 산 종목은 추세추종
규칙으로만 팔고, 종가베팅/AI추천이 산 종목은 각자 규칙으로만 팝니다.
같은 종목을 여러 전략이 동시에 보유할 수도 있습니다(서로 다른 포지션으로
취급).

  06_signals.sql  → V4_CAND_TREND_3 / V4_CAND_CLOSEBET_3
  06_portfolio.py → V4_BUY_TREND / V4_BUY_CLOSEBET / V4_BUY_AIPICK (실제 가상매수)
                    V4_PYRAMID_TREND                       (+20%마다 불타기, 무제한)
                    V4_SELL_TREND / V4_CRASH_SELL_TREND    (고점 대비 단계형 트레일링 손절,
                                                             단 손익분기 보호선 적용 — 아래 참조)
                    V4_SELL_CLOSEBET                       (매수 익일 시가 전량 매도)
                    V4_SELL_AIPICK                         (고점 대비 단계형 트레일링 — 추세추종과 같은 손절선)

  ⚠ 2026-09-08 손익분기 보호선(breakeven floor) 추가 — 배경: 6월까지 지수 9000대
    상승장에선 -7% 트레일링도 종종 수익으로 마감했지만, 7월 급락 이후 6000~7000대
    횡보장에서는 이 전략이 잡는 종목의 평균 고점 상승폭이 9~11%대뿐이라 -7%가
    상승폭 대부분을 깎아먹어 "수익 구간을 다 지나서 손해보고 파는" 거래가 반복됨
    (과거 데이터 검증: 고점 +5%↑ 찍고도 결국 마이너스로 마감한 거래 12건, 합계
    -14,926,803원 — 이 규칙이 있었다면 대략 +832,957원으로 바뀌었을 것으로 추정).
    고점이 매수가 대비 BREAKEVEN_TRIGGER_PCT(+5%) 이상 찍은 적이 있으면, 그 뒤로는
    "트레일링선"과 "매수가×(1+0.3%)" 중 더 높은 쪽을 손절선으로 씀 — 즉 한 번
    +5%를 넘긴 거래는 손절선이 매수가 위로 올라감(왕복거래비용 0.24%는 +0.3%가
    커버). 이 청산은 새 사유코드 BREAKEVEN_STOP으로 기록됨.
    ⚠ 2026-09-15 정정 — "손실로 뒤집히지 않도록 보호"는 사실이 아님: 이 엔진은
      일봉 배치라 청산이 손절선이 아니라 "그날 종가"에 체결된다. 갭하락으로
      종가가 손절선보다 한참 밑이면 그 차이만큼 손실이 난다(실거래 BREAKEVEN_STOP
      3건이 전부 손실, 평균 -6.9%·최악 -15.3%였던 이유). 일봉 구조상 배치에서는
      해결할 수 없어, relay-server가 장중에 같은 손절선을 실시간 감시해 이탈
      즉시 알림을 보내도록 보완했다(relay-server/server.js virtualStopLine).

  ⚠ 2026-09-10 단계형 트레일링(STOP_TIERS) 도입 — 배경: "전략성과2"(상따 실시간
    엔진)가 쓰는 "고점수익이 커질수록 트레일링 폭을 좁혀 이익을 더 단단히
    지킨다"는 방식이 낫다는 사용자 피드백을 반영. 상따 원안은 틱 단위 실시간
    체결가 기준(0~5%→진입가 하드캡, 5~10%→고점-2%, 10~20%→고점-1.5%, 20%+→
    고점-1%)이라 그대로 가져오면 일봉 하루 변동폭만으로도 수시로 털릴 만큼
    타이트합니다. 그래서 폭은 일봉 기준에 맞게 넉넉히 넓히되 "갈수록 좁아지는"
    구조는 그대로 가져왔습니다.
      고점수익 < 5%  : 고점 대비 -7% (기존과 동일 — 사용자가 이 구간은 안 건드리기로 함)
      고점수익 5~15% : 고점 대비 -5%
      고점수익 15~30%: 고점 대비 -4%
      고점수익 ≥ 30% : 고점 대비 -3%
    손익분기 보호선(위 문단)은 그대로 유지해, 트레일링선이 이 보호선보다
    낮아지는 경계 구간에서도 "+5% 찍은 뒤 손실 마감"은 계속 막습니다.
    (사용자 확인: 상따의 "프로그램 반전 선제청산"은 이번엔 추세추종에 추가하지
    않기로 함 — 일봉 배치라 상따처럼 분 단위로 반전을 잡을 수 없어 실익이 적음)

  ⚠ 2026-09-15 Breadth 국면 레이어 도입 + 백테스트 정렬 — 배경: 2026-06~09
    실거래에서 추세추종 -4,907만원(승률 33%), 종가베팅 -562만원이 나왔는데,
    백테스트(v5 +2.72억·승률 42.6%)와 구현이 세 곳에서 어긋나 있었음.
      ① 일별 매수 한도: 백테스트 5종목 → 구현 "한도 없음"(실제 하루 8종목까지)
      ② peak 기준: 백테스트 "최고 종가" → 구현 "당일 고가"(더 빨리 손절됨)
      ③ v5의 Breadth 국면 배수가 아예 미구현 — 파이프라인 어디에도 B20이 없었음
    ①②는 백테스트 기준으로 되돌리고, ③은 breadth_regime()으로 이식했다.
    종가베팅도 "중간 국면 매수중단"(백테스트상 MDD율 -15.4%→-1.9%)을 적용.

매수 금액 — 시가총액 구간별 차등 (불타기 포함, ENTRY_AMOUNT_TIERS)
  · 시가총액 5조원 미만          : 1천만원
  · 시가총액 5조원 이상 10조원 미만 : 2천만원
  · 시가총액 10조원 이상          : 3천만원

전략별 규칙
  추세추종 (TREND)
    · 매수: 3단계 통과 종목 중 pick_score 상위 MAX_BUYS_PER_DAY(5)개까지,
            시총 구간별 금액 × Breadth 국면 배수(아래 2026-09-15 항목 참조)
    · 불타기: 최초 매수가 대비 +20%마다 같은 시총 구간 금액만큼 추가매수 (횟수 제한 없음)
    · 매도: 매수 다음날부터 보유 중 최고 "종가"(peak) 대비 단계형 트레일링 손절
            (고점수익 <5% -7% / 5~15% -5% / 15~30% -4% / 30%↑ -3%)
    · 타임 스톱(2026-09-15 추가): 진입 후 4거래일이 지나도록 고점수익이 +1.5%에
            못 미치면 그날 종가에 청산(exit_reason = TIME_STOP). 실제 가상매매
            99건 재시뮬레이션에서 7건이 걸렸고 4건 개선(+2.8~7.8%p), 3건 무변화,
            손해 0건. 표본이 작아 효과 크기는 미확정이며 "승자를 자르지 않는다"는
            점만 검증됨. TIME_STOP_DAYS = 0 으로 끌 수 있음.

  종가베팅 (CLOSEBET)
    · 매수: 3단계 통과 종목 전부, 시총 구간별 금액(위 참조).
            단 Breadth 중간 국면(B20 20~60%)에는 매수하지 않음(2026-09-15 추가)
    · 불타기: 없음
    · 매도: 매수 익일 정규장 시가에 무조건 전량 매도 (보유기간 1거래일 고정)

  AI추천 (AIPICK, 2026-11-06 신설 — 성과 저조로 폐기한 종가베팅2 자리를 대체)
    · 매수: AI 브리핑(ai_brief, status=ok)의 그날 '추천 종목(picks)' 전부. 추천이 생성된 회차
            (0=장중 · 1=16시 · 2=18시)의 추천 당시 가격(picks[].close)에 매수. 같은 날 여러
            회차에 같은 종목이 나오면 가장 먼저 추천된 회차 가격으로 1회만 매수.
            금액은 다른 전략과 같은 시총 구간별 금액(1천만/2천만/3천만원).
    · 불타기·타임스톱: 없음
    · 매도: 추세추종과 같은 단계형 트레일링 — 고점(종가 기준) 대비 -7%(고점수익 5%미만 =
            사실상 매수가 -7%) → 5~15% -5% → 15~30% -4% → 30%↑ -3%, 고점 +5% 이후엔 손익분기
            보호선(매수가+0.3%). 판정은 일봉 종가 기준.
    · 입력: ai_brief 는 06_portfolio.py 가 아니라 post_compute.yml(AI 브리핑 생성 직후)에서
            `python 06_portfolio.py --aipick-only` 로 AI추천 포지션만 다시 계산합니다.

포트폴리오 두 종류
  VIRTUAL : 엔진이 자동 운용. 매 실행 시 전 기간을 처음부터 재생성하므로
            (결정론적) 직접 수정하지 마세요. strategy 컬럼으로 TREND/CLOSEBET/AIPICK 구분.
  REAL    : 사용자가 positions에 직접 넣은 실제 보유분(전략 구분 없음, 기존
            추세추종형 트레일링 손절 규칙 그대로 적용). 엔진은 peak_price
            갱신과 신호 생성만 합니다. ⚠ 손절 조건이 걸리면 REAL 포지션도
            CLOSED로 바꿉니다 — 실제로 팔지 않으셨다면 포지션을 다시 넣어주세요.

사용법
  python 06_portfolio.py                    # DB에 있는 전체 기간
  python 06_portfolio.py 20260101 20260818  # 날짜 범위 지정 (신호 생성 구간)
  python 06_portfolio.py --aipick-only      # AI추천(AIPICK) 포지션·신호만 다시 계산 (AI 브리핑 생성 직후)

⚠ VIRTUAL 포트폴리오는 항상 가장 이른 후보 발생일부터 전 기간을 재생성합니다.
   포지션이 과거 상태에 의존하기 때문에 부분 재계산이 불가능하기 때문입니다.
   날짜 인자는 "신호를 어느 구간에 기록할지"만 제한합니다.

환경변수
  SUPABASE_DB_URL
"""
import os, sys, time, datetime, json
import psycopg2
from psycopg2.extras import execute_values, Json
from px_cache import fetch_rows

DB_URL = os.environ.get("SUPABASE_DB_URL", "")
if not DB_URL:
    sys.exit("❌ SUPABASE_DB_URL 환경변수를 설정하세요.")

KST = datetime.timezone(datetime.timedelta(hours=9))


def market_close_ts(day):
    """peak_at의 배치 계산용 근사치 — 정확한 장중 시각을 모르므로 그날 15:30 KST로 채움.
    (relay-server가 장중에 실시간으로 기록한 정확한 시각은 이 배치가 그 날을
    재계산하는 순간 이 근사치로 대체됨 — 62_positions_peak_at.sql 참고)"""
    return datetime.datetime.combine(day, datetime.time(15, 30), tzinfo=KST)

# ── 파라미터 ──────────────────────────────────────────────────────────────────
ENTRY_AMOUNT     = 10_000_000    # 시총 5조원 미만 매수 금액 (원) · 폴백 기본값
# 시가총액 구간별 1회 매수/불타기 금액 — (하한 시가총액, 금액) 내림차순 탐색
ENTRY_AMOUNT_TIERS = [
    (10_000_000_000_000, 30_000_000),   # 10조원 이상 → 3천만원
    (5_000_000_000_000,  20_000_000),   # 5조원 이상 10조원 미만 → 2천만원
    (0,                   10_000_000),  # 5조원 미만 → 1천만원
]


def entry_amount_for(market_cap):
    """시가총액 구간에 따른 1회 매수/불타기 금액."""
    mc = float(market_cap) if market_cap else 0
    for floor, amount in ENTRY_AMOUNT_TIERS:
        if mc >= floor:
            return amount
    return ENTRY_AMOUNT


# ── Breadth 국면 레이어 (2026-09-15 신설, 백테스트 v5의 2층 구조를 이식) ─────
# 전일 B20(시총 2조↑ 종목 중 20일선 위 비율)으로 국면을 나눠,
#  · 추세추종은 "종목당 매수금액"에 배수를 곱하고,
#  · 종가베팅은 중간 국면에서 아예 매수하지 않습니다.
# 근거(백테스트):
#  · v5 추세추종 — 배수 적용으로 총손익 2.07억 → 2.72억, MDD율 -7.4% → -5.5%
#  · 종가베팅  — 국면별 건당수익 과매도 +0.89% / 중간 -0.06% / 추세 +1.16%.
#                중간 국면을 빼면 MDD율 -15.4% → -1.9%, 위험조정 1.53 → 13.09
# 국면 판정은 "전일" B20을 씁니다(당일 종가로 판단하면 미래 참조가 됨).
BREADTH_OVERSOLD_MAX = 20.0      # B20 < 20  : 과매도
BREADTH_TREND_MIN    = 60.0      # B20 >= 60 : 추세
BREADTH_MULTIPLIER   = {"OVERSOLD": 1.0, "MIDDLE": 0.5, "TREND": 1.5}
# 종가베팅은 중간 국면에서 매수 중단(위 검증 결과)
CLOSEBET_SKIP_REGIMES = {"MIDDLE"}


def breadth_regime(b20):
    """B20(%) → 'OVERSOLD' | 'MIDDLE' | 'TREND' | None(데이터 없음)."""
    if b20 is None:
        return None
    if b20 < BREADTH_OVERSOLD_MAX:
        return "OVERSOLD"
    if b20 >= BREADTH_TREND_MIN:
        return "TREND"
    return "MIDDLE"


def prev_breadth_regime(breadth, day):
    """해당 거래일 직전 거래일의 국면. 전일 데이터가 없으면 None을 돌려주고,
    호출부는 None일 때 '기존과 동일하게(배수 1.0, 매수 허용)' 동작합니다 —
    국면 데이터 결측 때문에 매매가 통째로 멈추는 일이 없도록."""
    prevs = [d for d in breadth if d < day]
    if not prevs:
        return None
    return breadth_regime(breadth[max(prevs)])


# 2026-09-10: 고점수익(peak_gain) 구간별 트레일링 폭 — 갈수록 좁혀서 이익을
# 더 단단히 지킵니다("전략성과2" 상따 실시간 엔진의 단계형 트레일링을 일봉
# 배치에 맞게 폭을 넓혀 이식 — 위 모듈 docstring 2026-09-10 항목 참고).
# (peak_gain 상한, 그 구간에서 쓸 고점 대비 트레일링%) 오름차순 — 처음 맞는
# 구간을 사용.
STOP_TIERS = [
    (0.05,  -0.07),   # 고점수익 <5%   : 고점 대비 -7% (기존과 동일)
    (0.15,  -0.05),   # 고점수익 5~15% : 고점 대비 -5%
    (0.30,  -0.04),   # 고점수익 15~30%: 고점 대비 -4%
    (None,  -0.03),   # 고점수익 ≥30%  : 고점 대비 -3%
]
CRASH_PCT        = -0.10         # 추세추종: 급락 안전장치 (라벨만 다름, 결과 동일 — <5%tier에서만 의미 있음)
MAX_BUYS_PER_DAY = 5             # 2026-09-15 복원 — 백테스트 v3~v5가 전제한 "일별 최대 5종목"
PYRAMID_STEP     = 0.20          # 추세추종 불타기 트리거 간격 (최초 매수가 대비, 반복 무제한)
COST_ONE_WAY     = 0.0012        # 편도 거래비용 (왕복 0.24%)

# 2026-09-15 타임 스톱 — 진입 후 N거래일이 지나도록 고점수익이 기준에 못 미치면
# 그날 종가에 청산. 실제 가상매매 99건 재시뮬레이션 근거는 process_day_trend 참고.
# TIME_STOP_DAYS = 0 으로 두면 규칙이 꺼진다.
TIME_STOP_DAYS         = 4       # 진입일 다음 거래일을 1일차로 셈
TIME_STOP_MIN_PEAK_PCT = 1.5     # 이 고점수익(%)에 못 미치면 청산


def trail_pct_for(peak_gain):
    """고점수익(peak_gain, 소수 — 0.05=5%) 구간에 맞는 트레일링 폭(음수)을 반환."""
    for ceiling, pct in STOP_TIERS:
        if ceiling is None or peak_gain < ceiling:
            return pct
    return STOP_TIERS[-1][1]


# 2026-09-08 손익분기 보호선(breakeven floor): 고점이 매수가 대비 이 비율 이상
# 오른 적이 있으면, 그 뒤로는 트레일링선(위 STOP_TIERS로 정해지는 고점 기준선)과
# 손익분기선(매수가×(1+BREAKEVEN_FLOOR_PCT)) 중 더 높은 쪽을 손절선으로 사용합니다.
# 즉 한 번 +5%를 넘긴 거래는 그 뒤로 손실로 뒤집히지 않도록 보호합니다.
BREAKEVEN_TRIGGER_PCT = 0.05      # 고점이 매수가 대비 +5% 이상 찍은 적 있으면 활성화
BREAKEVEN_FLOOR_PCT   = 0.003     # 활성화 시 매수가 +0.3%(왕복비용 0.24% 커버) 밑으로는 손절선이 안 내려감

CAND_SIGNAL = {"TREND": "V4_CAND_TREND_3", "CLOSEBET": "V4_CAND_CLOSEBET_3"}

# VIRTUAL 신호는 매 실행 시 전 기간을 재생성하므로 "지우고 다시 넣기"가 안전합니다.
VIRTUAL_SIGNAL_TYPES = [
    "V4_BUY_TREND", "V4_PYRAMID_TREND", "V4_SELL_TREND", "V4_CRASH_SELL_TREND",
    "V4_BUY_CLOSEBET", "V4_SELL_CLOSEBET",
    "V4_BUY_AIPICK", "V4_SELL_AIPICK",
]
AIPICK_SIGNAL_TYPES = ["V4_BUY_AIPICK", "V4_SELL_AIPICK"]
# 폐지된 전략(종가베팅2)의 신호(가상매매 + 후보) — 실행 때마다 지웁니다.
LEGACY_SIGNAL_TYPES = ["V4_BUY_CLOSEBET2", "V4_SELL_CLOSEBET2", "V4_CAND_CLOSEBET2_1", "V4_CAND_CLOSEBET2_2"]

# REAL 신호는 다릅니다. 한 번 청산된 REAL 포지션은 다음 실행 때 OPEN이 아니라서
# 다시 계산되지 않는데, VIRTUAL과 똑같이 "이번에 안 나왔으니 stale"로 지워버리면
# 실제 매도 이력이 재실행 한 번에 사라집니다. 그래서 REAL은 UPSERT만 하고
# 절대 일괄 삭제하지 않습니다.
REAL_SIGNAL_TYPES = ["V4_BUY_REAL", "V4_PYRAMID_REAL",
                     "V4_SELL_REAL", "V4_CRASH_SELL_REAL"]


def iso(d):
    return f"{d[:4]}-{d[4:6]}-{d[6:]}"


args = [a for a in sys.argv[1:] if not a.startswith("--")]

# VIRTUAL 포트폴리오 시뮬레이션 하한선. 이 날짜 이전 백테스트 이력은 의미가
# 없다고 판단해 이 날짜부터만 가상매매를 재구성합니다(과거 이력은 자동 삭제).
# 날짜를 더 당기고 싶으면 이 상수만 바꾸면 됩니다.
SIM_START = datetime.date(2026, 6, 1)

SIM_FROM = None
for _a in sys.argv[1:]:
    if _a.startswith("--sim-from="):
        SIM_FROM = datetime.date.fromisoformat(iso(_a.split("=", 1)[1]))
DRY_RUN = "--dry-run" in sys.argv
AIPICK_ONLY = "--aipick-only" in sys.argv     # AI추천 포지션·신호만 재계산(추세추종·종가베팅·REAL은 건드리지 않음)


# ── 데이터 로드 ───────────────────────────────────────────────────────────────
def load_all(cur):
    """전략별 3단계 후보·종가·시가·종목명을 한 번에 읽어 메모리에 올립니다."""
    candidates = {"TREND": {}, "CLOSEBET": {}, "AIPICK": {}}
    for strat, sigtype in CAND_SIGNAL.items():
        cur.execute("""
            SELECT sg.trade_date, sg.code, sg.reason, s.name
            FROM signals sg
            JOIN stocks s ON s.code = sg.code
            WHERE sg.signal_type = %s
            ORDER BY sg.trade_date, (sg.reason->>'pick_score')::numeric
        """, (sigtype,))
        for d, code, reason, name in cur.fetchall():
            candidates[strat].setdefault(d, []).append({
                "code": code,
                "name": name,
                "pick_score": float(reason.get("pick_score") or 1e9),
                "close": int(reason.get("close") or 0),
                "reason": reason,
            })

    # 2026-12-17: 전체 이력을 매번 받지 않고 바뀐 날짜만 받음(px_cache — Supabase 전송량 절감). 결과는 같음.
    _, _px_rows = fetch_rows(cur, "pf_close_open_high", """
        SELECT p.trade_date, p.code, p.close, p.open, p.high
        FROM daily_price p
        JOIN stocks s ON s.code = p.code
        WHERE s.security_type = 'STOCK' AND p.close > 0
    """)
    closes, opens, highs = {}, {}, {}
    for d, code, close, open_, high in _px_rows:
        closes.setdefault(d, {})[code] = int(close)
        if open_:
            opens.setdefault(d, {})[code] = int(open_)
        # 고가가 없으면(결측) 종가로 대체 — peak 추적이 끊기지 않도록
        highs.setdefault(d, {})[code] = int(high) if high else int(close)

    cur.execute("SELECT code, name FROM stocks")
    names = dict(cur.fetchall())

    # AI추천: ai_brief 의 추천 종목(picks). 같은 날 여러 회차에 같은 종목이 나오면 가장 이른 회차만.
    cur.execute("""
        SELECT trade_date, round, created_at, result->'picks'
        FROM ai_brief
        WHERE status = 'ok' AND trade_date >= %s AND result ? 'picks'
        ORDER BY trade_date, round
    """, (SIM_START,))
    raw = cur.fetchall()
    pick_codes = sorted({p.get("code") for _, _, _, pk in raw for p in (pk or []) if p.get("code")})
    mcaps = {}
    if pick_codes:
        cur.execute("""
            SELECT trade_date, code, market_cap FROM daily_price
            WHERE trade_date >= %s AND code = ANY(%s) AND market_cap IS NOT NULL
        """, (SIM_START, pick_codes))
        mcaps = {(d, c): float(m) for d, c, m in cur.fetchall()}
    for d, rnd, created, picks in raw:
        seen = {x["code"] for x in candidates["AIPICK"].get(d, [])}
        for rank, p in enumerate(picks or [], 1):
            code = p.get("code")
            if not code or code in seen:
                continue
            seen.add(code)
            try:
                px = int(round(float(p.get("close") or 0)))
            except (TypeError, ValueError):
                px = 0
            candidates["AIPICK"].setdefault(d, []).append({
                "code": code, "name": p.get("name") or names.get(code, code),
                "pick_score": rnd * 10 + rank,          # 회차 먼저, 그다음 AI 순위
                "close": px,
                "reason": {"round": int(rnd), "rank": rank, "sector": p.get("sector"),
                           "chg": p.get("chg"), "score": p.get("score"),
                           "picked_at": created.astimezone(KST).strftime("%H:%M") if created else None,
                           "market_cap": mcaps.get((d, code))},
            })

    # 2026-09-15: Breadth(B20) 국면 — 시총 2조원 이상 종목 중 20일선 위 비율.
    # 백테스트 v5의 2층 구조("무엇을 살지"는 1층, "얼마나 살지"는 이 2층)와
    # 종가베팅 검증의 "중간 국면 매수중단"이 모두 이 지표를 씁니다. 그동안
    # 파이프라인에 아예 구현돼 있지 않아 두 전략 모두 국면 구분 없이 매매했고,
    # 이것이 2026-06~09 실거래 손실의 핵심 원인으로 지목됐습니다.
    cur.execute("""
        SELECT p.trade_date,
               count(*) FILTER (WHERE m.above_ma20) * 100.0 / nullif(count(*), 0)
        FROM daily_price p
        JOIN daily_metrics m ON m.trade_date = p.trade_date AND m.code = p.code
        JOIN stocks s        ON s.code = p.code
        WHERE s.security_type = 'STOCK'
          AND p.market_cap >= 2000000000000
          AND m.above_ma20 IS NOT NULL
        GROUP BY p.trade_date
    """)
    breadth = {d: (float(v) if v is not None else None) for d, v in cur.fetchall()}

    return candidates, closes, opens, highs, names, breadth


# ── 신호 누적기 ───────────────────────────────────────────────────────────────
class SignalBuffer:
    def __init__(self):
        self.rows = []
        self.keys = set()

    def add(self, trade_date, code, signal_type, grade, score, reason, text):
        key = (trade_date, code, signal_type)
        if key in self.keys:
            return          # 같은 날 같은 종목 같은 타입은 1건 (unique 제약)
        self.keys.add(key)
        self.rows.append((trade_date, code, signal_type, grade,
                          round(score, 2), Json(reason), text))


# ── 포지션 ────────────────────────────────────────────────────────────────────
class Position:
    __slots__ = ("portfolio", "strategy", "code", "name", "entry_date", "entry_price",
                 "avg_price", "quantity", "invested", "tranches", "peak_price",
                 "peak_date", "peak_at", "pyramid_blocked", "status", "exit_date",
                 "exit_price", "exit_reason", "realized_pnl", "return_pct",
                 "market_cap")

    def __init__(self, portfolio, strategy, code, name, entry_date, entry_price,
                 quantity, invested, pyramid_blocked=False, tranches=1,
                 avg_price=None, peak_price=None, peak_date=None, peak_at=None, market_cap=None):
        self.portfolio = portfolio
        self.strategy = strategy
        self.code = code
        self.name = name
        self.entry_date = entry_date
        self.entry_price = entry_price
        self.avg_price = avg_price if avg_price is not None else float(entry_price)
        self.quantity = quantity
        self.invested = invested
        self.tranches = tranches
        self.peak_price = peak_price if peak_price is not None else entry_price
        self.peak_date = peak_date or entry_date
        self.peak_at = peak_at or market_close_ts(self.peak_date)
        self.pyramid_blocked = pyramid_blocked
        self.status = "OPEN"
        self.exit_date = self.exit_price = self.exit_reason = None
        self.realized_pnl = self.return_pct = None
        self.market_cap = market_cap    # 불타기 시 같은 시총 구간 매수금액 적용용 (DB에는 저장 안 함)

    def close_out(self, date, price, reason):
        proceeds = self.quantity * price
        cost = (self.invested + proceeds) * COST_ONE_WAY
        self.status = "CLOSED"
        self.exit_date = date
        self.exit_price = price
        self.exit_reason = reason
        self.realized_pnl = int(round(proceeds - self.invested - cost))
        self.return_pct = round(self.realized_pnl / self.invested * 100, 4) if self.invested else None

    def as_row(self):
        return (self.portfolio, self.strategy, self.code, self.status, self.entry_date,
                self.entry_price, round(self.avg_price, 2), self.quantity,
                self.invested, self.tranches, self.peak_price, self.peak_date, self.peak_at,
                self.pyramid_blocked, self.exit_date, self.exit_price,
                self.exit_reason, self.realized_pnl, self.return_pct)


# ── 추세추종: 하루 처리 (트레일링 손절 + 무제한 불타기 + 신규매수) ────────────
def process_day_trend(day, open_pos, day_closes, day_highs, day_candidates, stopped_codes,
                      sig, suffix, allow_buy, breadth_mult=1.0, day_seq=None):
    closed = []

    # 1) 매도 판정 — peak도 판정도 모두 "당일 종가" 기준(아래 2026-09-15 주석 참고).
    #    매수 당일은 판정 제외.
    for code, pos in list(open_pos.items()):
        if pos.entry_date >= day:
            continue
        close = day_closes.get(code)
        if close is None:
            continue                       # 거래정지 등 — 판정 보류
        # 2026-09-15: peak 갱신 기준을 "당일 고가"에서 "당일 종가"로 변경.
        # 고가 기준은 장중 잠깐 찍고 되밀린 가격까지 고점으로 인정해 트레일링선을
        # 실제보다 높게 잡았고(= 더 빨리 손절), 백테스트(+2.72억)는 줄곧 "보유 중
        # 최고 종가" 기준이었다. 판정도 종가, 고점도 종가로 기준을 통일한다.
        if close > pos.peak_price:
            pos.peak_price = close
            pos.peak_date = day
            pos.peak_at = market_close_ts(day)
        dd = close / pos.peak_price - 1
        peak_gain = pos.peak_price / pos.entry_price - 1
        # 2026-09-10: 고점수익 구간별로 트레일링 폭이 달라짐(STOP_TIERS) — 갈수록
        # 좁아져 이익을 더 단단히 지킴. 손익분기 보호선은 그대로 유지(아래).
        trail_pct = trail_pct_for(peak_gain)
        breakeven_active = peak_gain >= BREAKEVEN_TRIGGER_PCT
        breakeven_floor = pos.entry_price * (1 + BREAKEVEN_FLOOR_PCT) if breakeven_active else None
        trail_stop = pos.peak_price * (1 + trail_pct)
        stop_line = max(trail_stop, breakeven_floor) if breakeven_active else trail_stop
        if close <= stop_line:
            crash = dd <= CRASH_PCT
            used_breakeven = breakeven_active and breakeven_floor > trail_stop
            reason_code = "BREAKEVEN_STOP" if used_breakeven else (
                "CRASH_STOP_10" if crash else f"TRAIL_STOP_{int(round(abs(trail_pct) * 100))}")
            pos.close_out(day, close, reason_code)
            closed.append(pos)
            del open_pos[code]
            stopped_codes.add(code)        # 이후 재진입 시 불타기 중단
            sig.add(day, code,
                    ("V4_CRASH_SELL_TREND" if (crash and not used_breakeven) else "V4_SELL_TREND") + suffix,
                    "SELL",
                    min(100.0, abs(dd) * 1000),
                    {
                        "portfolio":    pos.portfolio,
                        "strategy":     "TREND",
                        "entry_date":   pos.entry_date.isoformat(),
                        "entry_price":  pos.entry_price,
                        "avg_price":    round(pos.avg_price, 2),
                        "peak_price":   pos.peak_price,
                        "peak_date":    pos.peak_date.isoformat(),
                        "close":        close,
                        "drawdown_pct": round(dd * 100, 2),
                        "peak_gain_pct": round(peak_gain * 100, 2),
                        "trail_pct":    round(trail_pct * 100, 2),
                        "tranches":     pos.tranches,
                        "quantity":     pos.quantity,
                        "invested":     pos.invested,
                        "realized_pnl": pos.realized_pnl,
                        "return_pct":   float(pos.return_pct or 0),
                        "exit_reason":  reason_code,
                    },
                    f"[추세추종] {pos.name} 전량매도 · 고점 {pos.peak_price:,}원 대비 "
                    f"{dd*100:.1f}% · 실현 {pos.return_pct:.1f}% "
                    f"({pos.realized_pnl:,}원)"
                    + ("  ※급락 안전장치" if crash else ""))
            continue

        # 1-b) 타임 스톱 — 진입 후 TIME_STOP_DAYS 거래일이 지나도록 고점수익이
        #      TIME_STOP_MIN_PEAK_PCT에 못 미치면 그날 종가에 청산한다.
        #      "신고가 돌파 후 즉시 따라붙지 못하는 종목은 결국 -7% 손절로 끝난다"는
        #      관찰에서 나온 규칙. 2026-06-01~09-15 실제 가상매매 99건으로
        #      재시뮬레이션한 결과 7건이 조기 청산되고 그중 4건이 +2.8~7.8%p 개선,
        #      3건은 어차피 같은 날 손절될 자리라 변화 없음, 손해를 본 건은 0건이었다
        #      (합계 +22.1%p). N=4는 X=1.0~2.0 구간 전체에서 동일한 결과가 나오는
        #      평탄한 구역이라 파라미터 민감도가 낮아 그 한가운데 값을 택했다.
        #      표본이 7건뿐이라 효과 크기는 단정할 수 없고, "승자를 자르지 않는다"는
        #      점만 검증된 규칙이다.
        if day_seq is not None and TIME_STOP_DAYS:
            di, ei = day_seq.get(day), day_seq.get(pos.entry_date)
            if di is not None and ei is not None and di - ei == TIME_STOP_DAYS:
                if peak_gain * 100 < TIME_STOP_MIN_PEAK_PCT:
                    pos.close_out(day, close, "TIME_STOP")
                    closed.append(pos)
                    del open_pos[code]
                    stopped_codes.add(code)
                    sig.add(day, code, "V4_SELL_TREND" + suffix, "SELL", 50.0,
                            {
                                "portfolio":     pos.portfolio,
                                "strategy":      "TREND",
                                "entry_date":    pos.entry_date.isoformat(),
                                "entry_price":   pos.entry_price,
                                "avg_price":     round(pos.avg_price, 2),
                                "peak_price":    pos.peak_price,
                                "peak_date":     pos.peak_date.isoformat(),
                                "close":         close,
                                "peak_gain_pct": round(peak_gain * 100, 2),
                                "days_held":     di - ei,
                                "tranches":      pos.tranches,
                                "quantity":      pos.quantity,
                                "invested":      pos.invested,
                                "realized_pnl":  pos.realized_pnl,
                                "return_pct":    float(pos.return_pct or 0),
                                "exit_reason":   "TIME_STOP",
                            },
                            f"[추세추종] {pos.name} 전량매도 · 진입 {di-ei}거래일 경과 "
                            f"고점수익 {peak_gain*100:.1f}% (기준 {TIME_STOP_MIN_PEAK_PCT}% 미달) · "
                            f"실현 {pos.return_pct:.1f}% ({pos.realized_pnl:,}원)  ※타임 스톱")

    # 2) 불타기 — 최초 매수가 대비 +20%마다, 횟수 제한 없음
    for code, pos in open_pos.items():
        if pos.entry_date >= day or pos.pyramid_blocked:
            continue
        close = day_closes.get(code)
        if close is None:
            continue
        gain = close / pos.entry_price - 1
        target = int(gain // PYRAMID_STEP)     # 무제한 — 상한 없음
        # Breadth 국면 배수는 불타기 금액에도 동일하게 적용한다(백테스트 v5 규정).
        amount = int(round(entry_amount_for(pos.market_cap) * breadth_mult))
        while pos.tranches - 1 < target:
            qty = amount // close
            if qty <= 0:
                break
            add_cost = qty * close
            pos.avg_price = (pos.avg_price * pos.quantity + add_cost) / (pos.quantity + qty)
            pos.quantity += qty
            pos.invested += add_cost
            pos.tranches += 1
            sig.add(day, code, "V4_PYRAMID_TREND" + suffix, "BUY",
                    min(100.0, 50 + gain * 100),
                    {
                        "portfolio":     pos.portfolio,
                        "strategy":      "TREND",
                        "tranche":       pos.tranches,
                        "trigger_gain":  round((pos.tranches - 1) * PYRAMID_STEP * 100, 1),
                        "actual_gain":   round(gain * 100, 2),
                        "entry_price":   pos.entry_price,
                        "close":         close,
                        "add_qty":       qty,
                        "add_amount":    add_cost,
                        "avg_price":     round(pos.avg_price, 2),
                        "total_qty":     pos.quantity,
                        "total_invested": pos.invested,
                        "breadth_mult":   breadth_mult,
                    },
                    f"[추세추종] {pos.name} 불타기 {pos.tranches-1}회차 · 최초가 대비 "
                    f"+{gain*100:.1f}% · {close:,}원 {qty:,}주 추가 "
                    f"(평단 {pos.avg_price:,.0f}원)")

    # 3) 신규 매수 — 3단계 통과 후보 중 pick_score 상위 MAX_BUYS_PER_DAY개까지.
    # 2026-09-15: 예전에는 "후보 전부, 한도 없음"이었는데 백테스트(v3~v5)는 줄곧
    # "일별 최대 5종목"을 전제로 검증된 값이었다. 실거래에서는 하루 8종목까지
    # 매수된 날이 있어 백테스트와 노출 규모 자체가 달랐으므로 한도를 복원한다.
    if allow_buy:
        picks = [c for c in day_candidates if c["code"] not in open_pos]
        picks.sort(key=lambda c: c["pick_score"])
        bought_today = 0
        for cand in picks:
            if bought_today >= MAX_BUYS_PER_DAY:
                break
            close = day_closes.get(cand["code"]) or cand["close"]
            if not close:
                continue
            mcap = cand["reason"].get("market_cap")
            # Breadth 국면 배수 — 백테스트 v5의 2층 구조(위 breadth_regime 주석 참고)
            amount = int(round(entry_amount_for(mcap) * breadth_mult))
            qty = amount // close
            if qty <= 0:
                continue                   # 주당 매수금액 초과 — 매수 불가
            invested = qty * close
            # 2026-09-15: peak 시작점을 "매수 당일 고가"에서 "매수 종가"로 되돌림.
            # 고가 기준은 장중 급등 후 되밀린 날 종가에 매수하면 고점이 이미 위에
            # 찍힌 채로 시작해 다음날 조금만 밀려도 손절되는 문제가 있었고(실거래
            # TRAIL_STOP_7 31건 전패의 일부가 이 경우), 무엇보다 백테스트는 줄곧
            # "보유 중 최고 종가" 기준이었다. 기준을 백테스트와 일치시킨다.
            pos = Position("VIRTUAL", "TREND", cand["code"], cand["name"], day, close,
                           qty, invested,
                           pyramid_blocked=cand["code"] in stopped_codes,
                           peak_price=close,
                           peak_at=market_close_ts(day),
                           market_cap=mcap)
            bought_today += 1
            open_pos[cand["code"]] = pos
            # 2026-09-12 수정: stopped_codes는 이전엔 여기서 한 번도 안 지워져서,
            # 한 번 손절된 종목은 이 시뮬레이션 전체 기간(수개월) 동안 재진입할
            # 때마다 영원히 불타기가 막혔음(원래 의도는 "손절 직후 바로 다음
            # 재진입 1회만" 막는 것 — 위 pyramid_blocked에 이미 반영). 여기서
            # 소비 처리해 다음번 재진입부터는 다시 허용하고, 이 포지션이 나중에
            # 또 손절되면 그때 다시 add()되어 그 다음 재진입 1회만 막습니다.
            stopped_codes.discard(cand["code"])
            r = cand["reason"]
            sig.add(day, cand["code"], "V4_BUY_TREND", "BUY",
                    min(100.0, max(0.0, 100.0 - cand["pick_score"] / 3.0)),
                    {
                        "portfolio":       "VIRTUAL",
                        "strategy":        "TREND",
                        "pick_score":      cand["pick_score"],
                        "rs20_vs_mkt":     r.get("rs20_vs_mkt"),
                        "vol_ratio20_prev": r.get("vol_ratio20_prev"),
                        "market_cap":      r.get("market_cap"),
                        "entry_price":     close,                  "quantity":        qty,
                        "invested":        invested,
                        "pyramid_blocked": pos.pyramid_blocked,
                        "breadth_mult":    breadth_mult,
                    },
                    f"[추세추종] {cand['name']} 3단계 신규매수(개별RS+정배열) · {close:,}원 {qty:,}주 "
                    f"({invested:,}원) · 개별RS "
                    f"{r.get('rs20_vs_mkt')}%p · 우선순위 {cand['pick_score']:.1f}"
                    + (f" · 국면배수 x{breadth_mult:g}" if breadth_mult != 1.0 else ""))

    return closed


# ── 종가베팅: 하루 처리 (매수 익일 시가 전량 매도 · 불타기 없음) ─────────────
def process_day_closebet(day, open_pos, day_closes, day_opens, day_candidates, sig, allow_buy, regime=None):
    closed = []

    # 1) 매도 판정 — 매수 다음 거래일 시가에 무조건 전량 매도
    for code, pos in list(open_pos.items()):
        if pos.entry_date >= day:
            continue
        openp = day_opens.get(code)
        if openp is None:
            openp = day_closes.get(code)   # 시가 데이터가 없으면 종가로 대체
        if openp is None:
            continue                       # 거래정지 등 — 판정 보류(다음날 재시도)
        pos.close_out(day, openp, "NEXT_OPEN_EXIT")
        closed.append(pos)
        del open_pos[code]
        sig.add(day, code, "V4_SELL_CLOSEBET", "SELL",
                min(100.0, max(0.0, 50 + float(pos.return_pct or 0))),
                {
                    "portfolio":    pos.portfolio,
                    "strategy":     "CLOSEBET",
                    "entry_date":   pos.entry_date.isoformat(),
                    "entry_price":  pos.entry_price,
                    "exit_price":   openp,
                    "quantity":     pos.quantity,
                    "invested":     pos.invested,
                    "realized_pnl": pos.realized_pnl,
                    "return_pct":   float(pos.return_pct or 0),
                    "exit_reason":  "NEXT_OPEN_EXIT",
                },
                f"[종가베팅] {pos.name} 익일시가 전량매도 · {openp:,}원 · "
                f"실현 {pos.return_pct:.1f}% ({pos.realized_pnl:,}원)")

    # 2) 신규 매수 — 3단계 통과 후보 전부(기보유 제외), 한도 없음, 불타기 없음
    if allow_buy:
        picks = [c for c in day_candidates if c["code"] not in open_pos]
        picks.sort(key=lambda c: c["pick_score"])
        for cand in picks:
            close = day_closes.get(cand["code"]) or cand["close"]
            if not close:
                continue
            mcap = cand["reason"].get("market_cap")
            amount = entry_amount_for(mcap)
            qty = amount // close
            if qty <= 0:
                continue
            invested = qty * close
            pos = Position("VIRTUAL", "CLOSEBET", cand["code"], cand["name"], day, close,
                           qty, invested, market_cap=mcap)
            open_pos[cand["code"]] = pos
            r = cand["reason"]
            sig.add(day, cand["code"], "V4_BUY_CLOSEBET", "BUY",
                    min(100.0, max(0.0, 100.0 - cand["pick_score"] / 3.0)),
                    {
                        "portfolio":       "VIRTUAL",
                        "strategy":        "CLOSEBET",
                        "pick_score":      cand["pick_score"],
                        "sector":          r.get("sector"),
                        "sector_rs_rank":  r.get("sector_rs_rank"),
                        "foreign_net":     r.get("foreign_net"),
                        "inst_net":        r.get("inst_net"),
                        "pgtr_net_amt":    r.get("pgtr_net_amt"),
                        "market_cap":      r.get("market_cap"),
                        "entry_price":     close,
                        "quantity":        qty,
                        "invested":        invested,
                    },
                    f"[종가베팅] {cand['name']} 3단계 신규매수(신고가+수급) · {close:,}원 {qty:,}주 "
                    f"({invested:,}원) · {r.get('sector')} RS "
                    f"{r.get('sector_rs_rank')}위 · 익일 시가 전량매도 예정")

    return closed


# ── AI추천: 하루 처리 (추천 당시 가격 매수 · 추세추종과 같은 트레일링 매도 · 불타기/타임스톱 없음) ──
ROUND_LABEL = {0: "장중", 1: "16시", 2: "18시"}


def process_day_aipick(day, open_pos, day_closes, day_candidates, sig, allow_buy=True):
    closed = []

    # 1) 매도 판정 — 일봉 종가 기준 고점 갱신 + 단계형 트레일링 + 손익분기 보호선(추세추종과 동일). 매수 당일은 제외.
    for code, pos in list(open_pos.items()):
        if pos.entry_date >= day:
            continue
        close = day_closes.get(code)
        if close is None:
            continue
        if close > pos.peak_price:
            pos.peak_price = close
            pos.peak_date = day
            pos.peak_at = market_close_ts(day)
        dd = close / pos.peak_price - 1
        peak_gain = pos.peak_price / pos.entry_price - 1
        trail_pct = trail_pct_for(peak_gain)
        breakeven_active = peak_gain >= BREAKEVEN_TRIGGER_PCT
        breakeven_floor = pos.entry_price * (1 + BREAKEVEN_FLOOR_PCT) if breakeven_active else None
        trail_stop = pos.peak_price * (1 + trail_pct)
        stop_line = max(trail_stop, breakeven_floor) if breakeven_active else trail_stop
        if close <= stop_line:
            used_breakeven = breakeven_active and breakeven_floor > trail_stop
            reason_code = "BREAKEVEN_STOP" if used_breakeven else f"TRAIL_STOP_{int(round(abs(trail_pct) * 100))}"
            pos.close_out(day, close, reason_code)
            closed.append(pos)
            del open_pos[code]
            sig.add(day, code, "V4_SELL_AIPICK", "SELL", min(100.0, abs(dd) * 1000),
                    {
                        "portfolio":     pos.portfolio,
                        "strategy":      "AIPICK",
                        "entry_date":    pos.entry_date.isoformat(),
                        "entry_price":   pos.entry_price,
                        "peak_price":    pos.peak_price,
                        "peak_date":     pos.peak_date.isoformat(),
                        "close":         close,
                        "drawdown_pct":  round(dd * 100, 2),
                        "peak_gain_pct": round(peak_gain * 100, 2),
                        "trail_pct":     round(trail_pct * 100, 2),
                        "quantity":      pos.quantity,
                        "invested":      pos.invested,
                        "realized_pnl":  pos.realized_pnl,
                        "return_pct":    float(pos.return_pct or 0),
                        "exit_reason":   reason_code,
                    },
                    f"[AI추천] {pos.name} 전량매도 · 고점 {pos.peak_price:,}원 대비 {dd*100:.1f}% · "
                    f"실현 {pos.return_pct:.1f}% ({pos.realized_pnl:,}원)")

    # 2) 신규 매수 — 그날 AI 추천 종목 전부(기보유 제외), 추천 회차 가격, 시총 구간별 금액
    if allow_buy:
        picks = [c for c in day_candidates if c["code"] not in open_pos]
        picks.sort(key=lambda c: c["pick_score"])
        for cand in picks:
            close = cand["close"] or day_closes.get(cand["code"])
            if not close:
                continue
            r = cand["reason"]
            mcap = r.get("market_cap")
            qty = entry_amount_for(mcap) // close
            if qty <= 0:
                continue
            invested = qty * close
            pos = Position("VIRTUAL", "AIPICK", cand["code"], cand["name"], day, close,
                           qty, invested, peak_price=close, peak_at=market_close_ts(day),
                           market_cap=mcap)
            open_pos[cand["code"]] = pos
            rl = ROUND_LABEL.get(r.get("round"), str(r.get("round")))
            sig.add(day, cand["code"], "V4_BUY_AIPICK", "BUY",
                    min(100.0, max(0.0, 100.0 - r.get("rank", 5) * 10)),
                    {
                        "portfolio":   "VIRTUAL",
                        "strategy":    "AIPICK",
                        "round":       r.get("round"),
                        "rank":        r.get("rank"),
                        "picked_at":   r.get("picked_at"),
                        "sector":      r.get("sector"),
                        "market_cap":  mcap,
                        "entry_price": close,
                        "quantity":    qty,
                        "invested":    invested,
                    },
                    f"[AI추천] {cand['name']} 신규매수({rl} 추천 {r.get('rank')}순위) · "
                    f"추천가 {close:,}원 {qty:,}주 ({invested:,}원) · {r.get('sector') or ''}")

    return closed


# ── REAL(사용자 실보유) — 추세추종형 트레일링 손절 규칙만 유지 ───────────────
def process_day_real(day, open_pos, day_closes, day_highs, sig):
    """REAL 포지션은 전략 구분 없이 기존 v4 트레일링 손절 규칙만 적용합니다."""
    return process_day_trend(day, open_pos, day_closes, day_highs, [], set(), sig, "_REAL", allow_buy=False)


# ── 메인 ──────────────────────────────────────────────────────────────────────
def main():
    t0 = time.time()
    conn = psycopg2.connect(DB_URL)
    conn.autocommit = False

    with conn.cursor() as cur:
        cur.execute("SET statement_timeout = '10min'")
        candidates, closes, opens, highs, names, breadth = load_all(cur)

        if not candidates["TREND"] and not candidates["CLOSEBET"] and not (AIPICK_ONLY and candidates["AIPICK"]):
            print("⚠ V4_CAND_TREND_3 / V4_CAND_CLOSEBET_3 후보가 없습니다. 06_signals.sql을 먼저 실행하세요.")
            conn.rollback()
            return

        all_days = sorted(closes.keys())
        first_cand_days = [min(candidates[s].keys()) for s in ("TREND", "CLOSEBET", "AIPICK") if candidates[s]]
        first_cand = min(first_cand_days)
        effective_start = max(first_cand, SIM_START)
        if SIM_FROM:
            effective_start = max(effective_start, SIM_FROM)
        sim_days = [d for d in all_days if d >= effective_start]
        if not sim_days:
            sys.exit(f"❌ {effective_start} 이후 거래일이 없습니다.")

        if len(args) >= 2:
            rec_from = datetime.date.fromisoformat(iso(args[0]))
            rec_to   = datetime.date.fromisoformat(iso(args[1]))
        else:
            rec_from, rec_to = sim_days[0], sim_days[-1]

        print(f"▶ 시뮬레이션 구간: {sim_days[0]} ~ {sim_days[-1]} ({len(sim_days)}거래일)")
        print(f"   신호 기록 구간: {rec_from} ~ {rec_to}")

        sig = SignalBuffer()

        # ── VIRTUAL: 전 기간 재생성, 전략별 독립 운용 ─────────────────────
        if AIPICK_ONLY:
            cur.execute("DELETE FROM positions WHERE portfolio = 'VIRTUAL' AND strategy = 'AIPICK'")
            print(f"   [--aipick-only] 기존 AI추천 포지션 {cur.rowcount:,}건 삭제 후 재생성 (다른 전략은 그대로)")
        else:
            cur.execute("DELETE FROM positions WHERE portfolio = 'VIRTUAL'")
            print(f"   기존 VIRTUAL 포지션 {cur.rowcount:,}건 삭제 후 재생성")
        # 폐지된 종가베팅2 의 포지션·신호(후보 포함) 정리
        cur.execute("DELETE FROM positions WHERE portfolio = 'VIRTUAL' AND strategy = 'CLOSEBET2'")
        if cur.rowcount:
            print(f"   폐지된 종가베팅2 포지션 {cur.rowcount:,}건 삭제")
        cur.execute("DELETE FROM signals WHERE signal_type = ANY(%s)", (LEGACY_SIGNAL_TYPES,))
        if cur.rowcount:
            print(f"   폐지된 종가베팅2 신호 {cur.rowcount:,}건 삭제")

        # SIM_START 이전 백테스트 이력(신호)은 더 이상 유효하지 않으므로 제거합니다.
        # (positions는 위에서 이미 전량 삭제 후 SIM_START부터 재생성되므로 별도 처리 불필요)
        cur.execute("""
            DELETE FROM signals
            WHERE signal_type = ANY(%s) AND trade_date < %s
        """, (VIRTUAL_SIGNAL_TYPES, SIM_START))
        if cur.rowcount:
            print(f"   {SIM_START} 이전 VIRTUAL 신호 {cur.rowcount:,}건 삭제 (구 백테스트 이력)")

        open_trend, open_closebet, open_aipick = {}, {}, {}
        closed_trend, closed_closebet, closed_aipick = [], [], []
        stopped_trend = set()
        cum_realized = {"TREND": 0, "CLOSEBET": 0, "AIPICK": 0}
        peak_equity = {"TREND": 0, "CLOSEBET": 0, "AIPICK": 0}
        mdd_amount = {"TREND": 0, "CLOSEBET": 0, "AIPICK": 0}
        max_invested = {"TREND": 0, "CLOSEBET": 0, "AIPICK": 0}

        regime_counts = {}
        day_seq = {d: i for i, d in enumerate(sim_days)}   # 타임 스톱용 거래일 순번
        for day in sim_days:
            dc = closes.get(day, {})
            do = opens.get(day, {})
            dh = highs.get(day, {})

            # 2026-09-15: 전일 Breadth(B20) 국면 — 추세추종은 매수금액 배수로,
            # 종가베팅은 매수 허용 여부로 반영. 국면 데이터가 없으면(초기 구간 등)
            # 기존과 동일하게 배수 1.0 · 매수 허용으로 동작한다.
            regime = prev_breadth_regime(breadth, day)
            regime_counts[regime or "NO_DATA"] = regime_counts.get(regime or "NO_DATA", 0) + 1
            bmult = BREADTH_MULTIPLIER.get(regime, 1.0)
            closebet_ok = regime not in CLOSEBET_SKIP_REGIMES

            newly_t, newly_c = [], []
            if not AIPICK_ONLY:
                newly_t = process_day_trend(
                    day, open_trend, dc, dh, candidates["TREND"].get(day, []),
                    stopped_trend, sig, suffix="", allow_buy=True, breadth_mult=bmult,
                    day_seq=day_seq)
                closed_trend += newly_t

                newly_c = process_day_closebet(
                    day, open_closebet, dc, do, candidates["CLOSEBET"].get(day, []),
                    sig, allow_buy=closebet_ok, regime=regime)
                closed_closebet += newly_c

            newly_a = process_day_aipick(
                day, open_aipick, dc, candidates["AIPICK"].get(day, []), sig, allow_buy=True)
            closed_aipick += newly_a

            for label, newly, open_pos in (("TREND", newly_t, open_trend),
                                            ("CLOSEBET", newly_c, open_closebet),
                                            ("AIPICK", newly_a, open_aipick)):
                cum_realized[label] += sum(p.realized_pnl or 0 for p in newly)
                invested_open = sum(p.invested for p in open_pos.values())
                unrealized = sum(p.quantity * dc[p.code] - p.invested
                                 for p in open_pos.values() if p.code in dc)
                equity = cum_realized[label] + unrealized
                peak_equity[label] = max(peak_equity[label], equity)
                mdd_amount[label] = min(mdd_amount[label], equity - peak_equity[label])
                max_invested[label] = max(max_invested[label], invested_open)

        v_rows = ([p.as_row() for p in closed_trend] + [p.as_row() for p in open_trend.values()] +
                  [p.as_row() for p in closed_closebet] + [p.as_row() for p in open_closebet.values()] +
                  [p.as_row() for p in closed_aipick] + [p.as_row() for p in open_aipick.values()])

        # ── REAL: 사용자 보유분 — peak 갱신·신호만, 신규매수 없음 ──────────
        cur.execute("""
            SELECT code, entry_date, entry_price, quantity, invested,
                   tranches, pyramid_blocked
            FROM positions WHERE portfolio = 'REAL' AND status = 'OPEN'
        """)
        real_rows = [] if AIPICK_ONLY else cur.fetchall()
        real_open, real_closed = {}, []
        for code, ed, ep, qty, inv, tr, pb in real_rows:
            real_open[code] = Position("REAL", None, code, names.get(code, code), ed,
                                       int(ep), int(qty), int(inv),
                                       pyramid_blocked=pb, tranches=tr)
        if real_open:
            print(f"   REAL 포지션 {len(real_open)}건 — peak 재계산 및 판정")
            for day in [d for d in all_days if d >= min(p.entry_date for p in real_open.values())]:
                real_closed += process_day_real(day, real_open, closes.get(day, {}),
                                                 highs.get(day, {}), sig)

        # ── 저장 ───────────────────────────────────────────────────────────
        if v_rows:
            execute_values(cur, """
                INSERT INTO positions
                  (portfolio, strategy, code, status, entry_date, entry_price, avg_price,
                   quantity, invested, tranches, peak_price, peak_date, peak_at,
                   pyramid_blocked, exit_date, exit_price, exit_reason,
                   realized_pnl, return_pct)
                VALUES %s
            """, v_rows, page_size=500)

        for p in list(real_open.values()) + real_closed:
            cur.execute("""
                UPDATE positions SET
                  status = %s, avg_price = %s, quantity = %s, invested = %s,
                  tranches = %s, peak_price = %s, peak_date = %s, peak_at = %s,
                  exit_date = %s, exit_price = %s, exit_reason = %s,
                  realized_pnl = %s, return_pct = %s
                WHERE portfolio = 'REAL' AND code = %s AND status = 'OPEN'
            """, (p.status, round(p.avg_price, 2), p.quantity, p.invested,
                  p.tranches, p.peak_price, p.peak_date, p.peak_at, p.exit_date,
                  p.exit_price, p.exit_reason, p.realized_pnl, p.return_pct,
                  p.code))

        sig_types = AIPICK_SIGNAL_TYPES if AIPICK_ONLY else VIRTUAL_SIGNAL_TYPES
        keep = [r for r in sig.rows if rec_from <= r[0] <= rec_to]
        v_keep = [r for r in keep if r[2] in sig_types]
        r_keep = [r for r in keep if r[2] in REAL_SIGNAL_TYPES]

        # VIRTUAL은 전 기간 재생성이라 "이번에 안 나온 과거 신호"를 지워야 합니다.
        cur.execute("""
            SELECT trade_date, code, signal_type, notified
            FROM signals
            WHERE signal_type = ANY(%s) AND trade_date BETWEEN %s AND %s
        """, (sig_types, rec_from, rec_to))
        was_notified = {(d, c, t): n for d, c, t, n in cur.fetchall()}

        cur.execute("""
            DELETE FROM signals
            WHERE signal_type = ANY(%s) AND trade_date BETWEEN %s AND %s
        """, (sig_types, rec_from, rec_to))
        deleted = cur.rowcount

        if v_keep:
            rows = [r + (was_notified.get((r[0], r[1], r[2]), False),) for r in v_keep]
            execute_values(cur, """
                INSERT INTO signals
                  (trade_date, code, signal_type, grade, score, reason,
                   reason_text, notified)
                VALUES %s
            """, rows, page_size=500)
        stale = deleted - len(v_keep)

        # REAL은 삭제 없이 UPSERT만
        if r_keep:
            execute_values(cur, """
                INSERT INTO signals
                  (trade_date, code, signal_type, grade, score, reason, reason_text)
                VALUES %s
                ON CONFLICT (trade_date, code, signal_type) DO UPDATE SET
                  grade = EXCLUDED.grade, score = EXCLUDED.score,
                  reason = EXCLUDED.reason, reason_text = EXCLUDED.reason_text
            """, r_keep, page_size=500)

        if DRY_RUN:
            conn.rollback()
            print("   ⚠ --dry-run: 계산만 하고 DB에는 아무것도 쓰지 않았습니다.")
        else:
            conn.commit()

    # ── 요약 ─────────────────────────────────────────────────────────────
    # 2026-09-15: Breadth 국면 분포를 먼저 찍는다 — 배수/매수중단이 실제로 어느
    # 국면에 얼마나 적용됐는지 모르면 성과 변화를 해석할 수 없기 때문.
    if regime_counts:
        parts = []
        for key in ("OVERSOLD", "MIDDLE", "TREND", "NO_DATA"):
            if regime_counts.get(key):
                mult = BREADTH_MULTIPLIER.get(key)
                tag = f"x{mult:g}" if mult else "기본"
                skip = " · 종가베팅 매수중단" if key in CLOSEBET_SKIP_REGIMES else ""
                parts.append(f"{key} {regime_counts[key]}일({tag}{skip})")
        print(f"\n[Breadth 국면] " + " / ".join(parts))

    day_idx = {d: i for i, d in enumerate(sim_days)}

    def summarize(label, closed_all, open_pos, cand_dict):
        wins = [p for p in closed_all if (p.realized_pnl or 0) > 0]
        total_pnl = sum(p.realized_pnl or 0 for p in closed_all)
        n_cand = sum(len(v) for v in cand_dict.values())
        cand_days = [d for d in sim_days if cand_dict.get(d)]
        print(f"\n{'='*64}\n[{label}] VIRTUAL 포트폴리오 결과  "
              f"({sim_days[0]} ~ {sim_days[-1]}, {len(sim_days)}거래일)\n{'='*64}")
        print(f"  총 포지션      : {len(closed_all) + len(open_pos):,}건 "
              f"(청산 {len(closed_all):,} / 보유중 {len(open_pos):,})")
        if closed_all:
            print(f"  승률           : {len(wins)/len(closed_all)*100:.1f}% "
                  f"({len(wins)}/{len(closed_all)})")
            print(f"  실현손익 합계  : {total_pnl:,}원")
            print(f"  필요자금(최대) : {max_invested[label]:,}원")
            if max_invested[label]:
                print(f"  자금대비 수익률: {total_pnl/max_invested[label]*100:+.1f}%")
                print(f"  MDD            : {mdd_amount[label]/max_invested[label]*100:.1f}%")
        print(f"  후보 발생      : {len(cand_days)}/{len(sim_days)}일 · "
              f"일평균 {n_cand/len(sim_days):.2f}종목(3단계)")

    def detail_report(label, closed_all):
        """월별 실현손익 + 상/하위 5건 — --dry-run이어도 메모리 데이터만으로 출력."""
        if not closed_all:
            return
        by_month = {}
        for p in closed_all:
            key = p.exit_date.strftime("%Y-%m") if p.exit_date else "?"
            by_month.setdefault(key, []).append(p.realized_pnl or 0)
        print(f"\n  [{label}] 월별 실현손익")
        for k in sorted(by_month):
            vals = by_month[k]
            print(f"    {k}: {sum(vals):+,}원 ({len(vals)}건)")

        ranked = sorted(closed_all, key=lambda p: p.realized_pnl or 0, reverse=True)

        def line(p):
            rp = p.return_pct if p.return_pct is not None else 0
            return (f"    {p.name:<10} {p.entry_date}~{p.exit_date}  "
                    f"{(p.realized_pnl or 0):+,}원 ({rp:+.1f}%)  {p.exit_reason}")

        print(f"\n  [{label}] 상위 5건")
        for p in ranked[:5]:
            print(line(p))
        print(f"\n  [{label}] 하위 5건")
        for p in ranked[-5:][::-1]:
            print(line(p))

    if not AIPICK_ONLY:
        summarize("TREND", closed_trend, open_trend, candidates["TREND"])
        detail_report("TREND", closed_trend)
        summarize("CLOSEBET", closed_closebet, open_closebet, candidates["CLOSEBET"])
        detail_report("CLOSEBET", closed_closebet)
    summarize("AIPICK", closed_aipick, open_aipick, candidates["AIPICK"])
    detail_report("AIPICK", closed_aipick)

    by_type = {}
    for r in sig.rows:
        if rec_from <= r[0] <= rec_to:
            by_type[r[2]] = by_type.get(r[2], 0) + 1
    print(f"\n[생성 신호] (기록 구간 내)")
    for k in sorted(by_type):
        print(f"  {k:<20}: {by_type[k]:,}건")

    conn.close()
    print(f"\n✅ 완료 ({time.time()-t0:.0f}초)")


if __name__ == "__main__":
    main()
