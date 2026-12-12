"""market_day.py — 한국 장(KRX)이 열린 날인지 판단하는 공통 도구 (2026-12-12 추가).

배경: 10/5(개천절 대체)·10/9(한글날)에 일봉 수집이 돌아 전날 값이 그날 날짜로 저장됐고,
12/12(토) 수동 실행으로 시간봉 1,788건이 금요일 값 그대로 저장됐다.
inquire-price(현재가)는 날짜를 받지 않아 장이 없는 날에도 '마지막 거래일 값'을 돌려주기 때문이다.

두 겹으로 막는다.
  1) 달력: 주말이거나 .github/holidays.txt 에 있으면 장 없는 날.
  2) 실제 데이터: KIS 일봉(삼성전자)의 날짜 목록에 그 날짜가 없으면 장 없는 날
     (holidays.txt 에 빠진 임시 휴장까지 잡는다). 조회가 실패하면 1)만으로 판단한다.
"""
import os, datetime

_HOLIDAYS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".github", "holidays.txt")


def load_holidays(path=_HOLIDAYS_FILE):
    """holidays.txt 의 날짜(YYYY-MM-DD) 집합. 파일이 없으면 빈 집합."""
    out = set()
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                tok = line.split("#", 1)[0].strip()
                if len(tok) == 10 and tok[4] == "-" and tok[7] == "-":
                    out.add(tok)
    except OSError:
        pass
    return out


def calendar_closed(date_iso, holidays=None):
    """주말·휴장일이면 사유 문자열, 거래일이면 None."""
    d = datetime.date.fromisoformat(date_iso)
    if d.weekday() >= 5:
        return f"{date_iso}은 주말"
    if date_iso in (load_holidays() if holidays is None else holidays):
        return f"{date_iso}은 휴장일(.github/holidays.txt)"
    return None


def decide(date_iso, today_iso, probe_dates, holidays=None):
    """수집할지 판단한다.
    probe_dates: KIS 일봉에서 받은 거래일 목록(YYYYMMDD 문자열들, date_iso 이후 오늘까지 포함). 조회 실패면 None.
    반환: (action, reason)
      'skip'     — 장 없는 날: 아무것도 저장하지 않는다
      'no_price' — 그 날짜는 거래일이지만 그 뒤에 또 장이 열려, 현재가(inquire-price)는 그날 값이 아니다:
                   가격은 저장하지 않고 날짜를 지정해 받는 수급·프로그램만 저장한다
      'run'      — 정상 수집
    """
    why = calendar_closed(date_iso, holidays)
    if why:
        return "skip", why
    if not probe_dates:
        return "run", "일봉 확인 실패 — 달력 기준으로 진행"
    ymd = date_iso.replace("-", "")
    if ymd not in probe_dates:
        return "skip", f"KIS 일봉에 {date_iso} 거래 기록 없음(임시 휴장 등)"
    if date_iso < today_iso and max(probe_dates) > ymd:
        return "no_price", f"{date_iso} 이후에도 장이 열려 현재가는 그날 값이 아님 — 가격은 저장하지 않음"
    return "run", "거래일 확인"
