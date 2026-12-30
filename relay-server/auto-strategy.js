'use strict';
/* 자동매매 컨트롤 타워 A단계(2026-11-15) — 전략 = 엔진 유형(intraday 장중매매 | closing 종가베팅) + 조건값(params)
   · SCHEMA 하나가 기본값·조정 범위·검증·화면 표시(라벨·묶음·설명)의 기준. 서버 검증과 사이트 편집 화면이 같은 정의를 쓴다
   · 기본값 = 1~3단계에서 확정해 코드에 박혀 있던 값 그대로 → 기본 전략으로 돌리면 지금과 같은 동작
   · 저장할 때마다 버전을 올리고(auto_strategy_versions) 바뀐 항목을 남긴다
   · 테이블이 아직 없으면(165 SQL 실행 전) 기본 전략 2개를 메모리에서 써서 기존처럼 동작한다 */

const tmin = s => { const m = /^(\d{2}):(\d{2})$/.exec(String(s || '')); return m ? +m[1] * 60 + +m[2] : NaN; };
const hhmm = m => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;

const ENUM = {
  flow: { req: '필수', bonus: '가점만', ignore: '무시' },
  smx: { cont_stall: '매집 지속·정체', cont: '매집 지속만', off: '보지 않음' },
  smxWin: { '21': '1개월', '63': '3개월', '126': '6개월', all: '전체' },   // 2026-11-19: 매집 진단을 보는 기간(smx_state.win) — 기본 6개월
  buyType: { limit: '지정가(호가에 걸고 기다림)', market: '시장가(바로 체결)' },
  buyPick: { q1: '잔량 최다 매수 호가', bid1: '최우선 매수 호가', low: '가장 낮은 매수 호가' },
  eodWeak: { ask: '알림 후 승인 시에만 정리', keep: '묻지 않고 유지' },
  approval: { manual: '텔레그램 승인 필수', auto: '알림 후 자동 매수' },
  cbApproval: { auto: '알림 직후 자동 매수', manual: '텔레그램·사이트 승인 필수' },
  holdMode: { both: '시가·현재가 모두 매수가보다 낮을 때', price: '현재가만 매수가보다 낮을 때' },
  carryFlow: { any: '외국인·기관 중 하나', both: '외국인·기관 둘 다', ignore: '보지 않음' },
  regimeMode: { info: '표시만', scale: '종목당 금액 조절' },
  repriceTo: { bid1: '최우선 매수 호가', ask1: '최우선 매도 호가(바로 체결)', none: '정정하지 않음' },
  tpStyle: { r: '새 방식(+1R·중간·목표 25/25/50 + 러너)',
  fixed: '고정 % 단계(예: +6%·+9%에서 나눠 팔기)', even: '예전 방식(목표까지 균등 분할)' },
  unfilledEnd: { cancel: '취소', keep: '장 마감까지 유지' },
  execMode: { paper: '가상(가상 엔진으로 주문)', dryrun: '드라이런(실제 계좌로 금액·점검만, 주문은 가상)', live: '실전(실제 계좌로 주문)' },
  pbRef: { close: '기준봉 종가', open: '기준봉 시가', vwap: '기준봉 평균가(거래대금÷거래량)' },
  selector: { fb: '외국인 매집 바스켓(시총 2조 이하 중 외국인 20일 순매수 비중 상위 15종목을 5거래일마다 교체 · 코스피200이 60일선 아래면 KODEX 인버스를 같은 금액으로 보유)', lb: '주도주 상황판(시장이 20일선 위인 날 15:10, 20일 강세 1~3위 내 테마·업종의 대장주를 모두 5종목까지 매수 · 매도는 기본 계획(손절 −5%))', wl: '당일 주도주(시장이 20일선 위인 날 15:10, 무게/주식수 상위 10 중 최대 5종목 매수 · 매도는 기본 계획(손절 −5%))', tf: '오늘의 종목 표 추종(표에 든 종목을 15:10 시장가 + 저녁 NXT 지정가로 매수 · 다른 조건 없음)', rsflip: 'R/S Flip 저항의 지지 전환 추종(오늘의 종목 "R/S Flip" 표 상위 15종목을 15:10 시장가 + 저녁 NXT 지정가로 매수 · 매도는 기본 계획(손절 −5%))', rs20: 'RS20 상위 추종(오늘의 종목 "RS20 상위" 표 상위 10종목을 15:10 시장가 + 저녁 NXT 지정가로 매수 · 매도는 기본 계획(손절 −5%))', jh: '전황(정배열 종목이 20일선 재돌파 + 외국인 대량 순매수 · 매도는 기본 계획(손절 −5%))', cuph2: '주도주 컵앤핸들 2(H 보강: 가짜하락 −12% · 대기 60일 · 매도는 기본 계획)', cuph: '주도주 컵앤핸들(무게·거래대금이 아주 큰 기준봉 → 가짜하락 → 기준봉 종가 회복 + 무게 재돌파 때 15:10 매수 · 매도는 기본 계획(손절 −5%))', flow: '수급 돌파(외국인·기관·프로그램 + 체결강도)', ignite: '장초 상승 포착(거래 붙으며 오르기 시작하는 종목)', pullback: '눌림목(3개월 내 기준봉 시가 아래로 빠진 뒤 스마트머니 유지 확인 → 시가 돌파 매수)', leader: '주도주 추세(오늘의 종목 거래대금·상승률·무게/주식수 상위·52주 신고가 중 상승 추세 종목을 장중에 매수)', newhigh: '52주 신고가 돌파(오늘의 종목 52주 신고가·−15% 이내 종목이 신고가를 돌파하거나 돌파 임박·상승 추세일 때)', overhead: '매물대 공백 돌파(위쪽 개인 매물대가 가벼운 종목이 거래대금·상승률이 터지며 전일 고가를 돌파)', inverse: '인버스·사이드카(지수 ETF 매매: 하락 국면 보유 · 외국인 동반 순매도 · 매도 사이드카 반등)' },
  invMode: { regime: 'A 하락 국면 보유(코스피200 < 60일선이면 보유)', flow: 'B 외국인 현물·선물 동반 순매도 다음날 장중 매수', sidecar: 'C 매도 사이드카 반등 매수(이틀째 정리)' },
  invCode: { '114800': 'KODEX 인버스(1X)', '252670': 'KODEX 200선물인버스2X', '251340': 'KODEX 코스닥150선물인버스', '0197X0': 'SOL SK하이닉스단일종목인버스2X', '069500': 'KODEX 200(1X)', '122630': 'KODEX 레버리지(2X)', '494310': 'KODEX 반도체레버리지(2X)' },
  tfLists: { nh: '52주 신고가(오늘 52주 최고 종가 갱신 · 거래대금 상위 10)', amt: '52주 최고거래대금 + 20영업일 최고거래대금 돌파(각 거래대금 상위 15)' },
  sizeMode: { fixed: '고정(종목당 금액)', balance: '계좌 잔고 기준 자동' },
};

/* type: num | time | times | bool | enum | weights. group 순서 = 화면 순서 */
const F = (key, group, label, type, def, more = {}) => ({ key, group, label, type, def, ...more });
const SCHEMA = {
  intraday: [
    F('selectAt', '적용 시간', '후보 선정 시각(눌림목은 종가 매수라 15:10)', 'time', '10:05', { min: '09:10', max: '15:10' }),
    F('noticeAfter', '적용 시간', '선정 후 알림까지', 'num', 10, { min: 0, max: 30, step: 1, unit: '분' }),
    F('approveWindow', '적용 시간', '알림 후 승인 마감까지', 'num', 15, { min: 5, max: 60, step: 1, unit: '분' }),
    F('roundMin', '적용 시간', '장중 반복 검토 간격(0=반복 안 함)', 'num', 30, { min: 0, max: 120, step: 5, unit: '분' }),
    F('roundEnd', '적용 시간', '마지막 검토 시각', 'time', '14:30', { min: '10:30', max: '15:00' }),
    F('selector', '선정 방식', '후보를 고르는 방식(아래 \'장초 상승 포착\'·\'눌림목\' 묶음은 이 방식을 고른 전략에서만 적용)', 'enum', 'flow', { opts: ENUM.selector }),
    F('capMaxEok', '대상', '시가총액 상한(0=상한 없음 · 장초 상승 포착에서 큰 대형주 제외용)', 'num', 0, { min: 0, max: 1000000, step: 1000, unit: '억원' }),
    F('capMinEok', '대상', '시가총액 하한(0=제한 없음 · 2026-12-01부터 DB 일반 종목 전체)', 'num', 0, { min: 0, max: 100000, step: 1000, unit: '억원' }),
    F('amtMinEok', '대상', '거래대금 하한(실시간 종목의 거래대금 조건 · 0=끔 · 장초 상승 포착은 적용 안 함: 노필터 거래대금 상위 70 중 상승 종목이 대상)', 'num', 100, { min: 0, max: 5000, step: 10, unit: '억원' }),
    F('maTrend', '대상', '종가 > 60일선 > 120일선 (정배열). 인버스를 뺀 모든 전략에 적용', 'bool', true),
    F('maAbove120', '대상', '종가 > 120일선(켜면 위 60·120일선 조건 대신 적용 — 실시간 종목의 "종가>120일선"과 같음)', 'bool', false),
    F('smx', '대상', '스마트머니 상태', 'enum', 'cont_stall', { opts: ENUM.smx }),
    F('smxWin', '대상', '스마트머니 진단 기간(위 상태를 볼 기간)', 'enum', '126', { opts: ENUM.smxWin }),
    F('flowForeign', '매수 조건', '외국인 순매수', 'enum', 'req', { opts: ENUM.flow }),
    F('flowInst', '매수 조건', '기관 순매수', 'enum', 'req', { opts: ENUM.flow }),
    F('flowProgram', '매수 조건', '프로그램 순매수', 'enum', 'req', { opts: ENUM.flow }),
    F('altFlowOn', '대체 후보(수급 보충)', '통과 종목이 없을 때 외국인+기관 합계로 보충', 'bool', true),
    F('altFlowMinEok', '대체 후보(수급 보충)', '외국인+기관 순매수 합계 하한', 'num', 1, { min: 0.1, max: 50, step: 0.1, unit: '억원' }),
    F('altAutoBuy', '대체 후보(수급 보충)', '승인이 없어도 다음 검토에도 후보면 자동 매수', 'bool', true),
    F('kwOn', '매수 조건', '개인 계좌수(10월 기준) 확인', 'bool', true),
    F('kwMax', '매수 조건', '개인 계좌수 비율 상한(10월=100%, 넘으면 승인 후에만 매수)', 'num', 100, { min: 50, max: 300, step: 5, unit: '%' }),
    F('cttrMin', '매수 조건', '체결강도 하한', 'num', 100, { min: 80, max: 200, step: 1, unit: '%' }),
    F('openRiseMax', '매수 조건', '시가 대비 상승률 상한(30 = 상한가와 같아 사실상 제한 없음)', 'num', 8, { min: 2, max: 30, step: 0.5, unit: '%' }),
    F('poolTop', '후보 수', '점수 상위 후보 수', 'num', 10, { min: 1, max: 20, step: 1, unit: '개' }),
    F('notifyTop', '후보 수', '알림에 싣는 수(이 수만큼 한 번에 매수)', 'num', 5, { min: 1, max: 20, step: 1, unit: '개' }),
    F('sectorMax', '후보 수', '같은 업종 최대', 'num', 2, { min: 1, max: 5, step: 1, unit: '개' }),
    F('gapMaxPct', '장초 상승 포착', '갭 상한(시가 ÷ 전일 종가 − 1)', 'num', 3, { min: 0, max: 10, step: 0.5, unit: '%' }),
    F('chgMaxPct', '장초 상승 포착', '등락률 상한(이 이상은 이미 과열이라 제외)', 'num', 12, { min: 3, max: 25, step: 0.5, unit: '%' }),
    F('openRiseMin', '장초 상승 포착', '시가 대비 상승 하한', 'num', 2, { min: 0, max: 8, step: 0.5, unit: '%' }),
    F('riseWinMin', '장초 상승 포착', '"오르기 시작" 판단 구간', 'num', 10, { min: 5, max: 30, step: 5, unit: '분' }),
    F('riseMinPct', '장초 상승 포착', '그 구간 최소 상승', 'num', 0.8, { min: 0.2, max: 5, step: 0.1, unit: '%' }),
    F('amtSurge', '장초 상승 포착', '분당 거래대금: 비교 기준(아래) 대비 배수', 'num', 2, { min: 1, max: 10, step: 0.5, unit: '배' }),
    F('amtBaseMin', '장초 상승 포착', '배수의 비교 기준: 직전 N분 분당 평균(0 = 09:00부터 평균 · 장 초반엔 09:00부터)', 'num', 30, { min: 0, max: 120, step: 10, unit: '분' }),
    F('amtBigEok', '장초 상승 포착', '오늘 누적 거래대금이 이 이상이면 배수 조건 면제(0 = 면제 없음 · 분당 하한은 그대로 적용)', 'num', 500, { min: 0, max: 5000, step: 100, unit: '억' }),
    F('minMinAmtKrw', '장초 상승 포착', '최근 분당 거래대금 하한', 'num', 30000000, { min: 5000000, max: 1000000000, step: 5000000, unit: '원' }),
    F('amtMinEokPm', '장초 상승 포착', '(사용 안 함 · 2026-12-07부터 대상은 노필터 거래대금 상위 70 중 상승 종목)', 'num', 100, { min: 0, max: 5000, step: 10, unit: '억원' }),
    F('amtPmFrom', '장초 상승 포착', '오후 거래대금 하한을 적용하는 시각', 'time', '12:00', { min: '09:30', max: '15:00' }),
    F('pullbackMaxPct', '장초 상승 포착', '보조: 당일 고가 대비 눌림 허용', 'num', 1.5, { min: 0.5, max: 5, step: 0.5, unit: '%' }),
    F('bookRatio', '장초 상승 포착', '보조: 호가 총 매도잔량 ÷ 총 매수잔량 하한(2 = 매도잔량이 매수잔량의 2배 이상)', 'num', 2, { min: 0.5, max: 10, step: 0.5, unit: '배' }),
    F('optMin', '장초 상승 포착', '보조 조건(VWAP 위·고가 근처·체결강도·프로그램·호가) 최소 충족 수', 'num', 2, { min: 0, max: 5, step: 1, unit: '개' }),
    F('flatOn', '장초 상승 포착', '당일 청산(지정 시각에 남은 보유분 전량 시장가 매도)', 'bool', false),
    F('flatAt', '장초 상승 포착', '당일 청산 시각', 'time', '15:14', { min: '14:30', max: '15:19' }),
    F('pbWMin', '눌림목', '기준봉: 무게/주식수 하한(0.5 = 50% · 백테스트 기준값). 관찰 대상 1·2위일도 이 값 이상이어야 함', 'num', 0.5, { min: 0.05, max: 1, step: 0.05, unit: '' }),
    F('pbBodyPct', '눌림목', '기준봉: 양봉 몸통(시가 대비 종가 상승) 하한', 'num', 10, { min: 3, max: 30, step: 1, unit: '%' }),
    F('pbClosePos', '눌림목', '기준봉: 종가가 그날 고저폭의 위쪽 이 % 이상(윗꼬리 짧게)', 'num', 70, { min: 30, max: 100, step: 5, unit: '%' }),
    F('pbBarAmtEok', '눌림목', '기준봉: 그날 거래대금 하한', 'num', 500, { min: 50, max: 5000, step: 50, unit: '억' }),
    F('pbBarAmtX', '눌림목', '기준봉: 직전 20일 평균 거래대금의 몇 배 이상', 'num', 4, { min: 1, max: 20, step: 0.5, unit: '배' }),
    F('pbRef', '눌림목', '기준가(되찾아야 할 가격): 기준봉 종가(기본) · 시가 · 평균가(거래대금÷거래량)', 'enum', 'close', { opts: ENUM.pbRef }),
    F('pbMaxAge', '눌림목', '기준봉 이후 기다리는 최대 거래일(63 ≈ 3개월, 넘으면 관찰 종료)', 'num', 63, { min: 10, max: 90, step: 1, unit: '일' }),
    F('pbDipPct', '눌림목', '눌림 인정: 종가가 기준가 아래로 이 % 이상 내려간 적(0 = 깊이 무관, 아래였던 적만 있으면 됨)', 'num', 0, { min: 0, max: 10, step: 0.5, unit: '%' }),
    F('pbBreakPct', '눌림목', '매수: 현재가가 평균가를 이 % 이상 완전히 돌파했을 때(15:10)', 'num', 1, { min: 0, max: 5, step: 0.5, unit: '%' }),
    F('pbChasePct', '눌림목', '쫓지 않기: 평균가 위로 이 % 넘게 이미 올랐으면 제외', 'num', 6, { min: 2, max: 15, step: 0.5, unit: '%' }),
    F('pbSmGate', '눌림목', '스마트머니 점검: 1개월·3개월 모두 매집 지속/정체이고 주도 세력이 팔고 있지 않을 때만(끄면 상관없음)', 'bool', true),
    F('pbStopBelowPct', '눌림목', '손절: 매수가 아래 이 % 밑에서 종가 마감(15:15 이후 판단)', 'num', 5, { min: 2, max: 10, step: 0.5, unit: '%' }),
    F('pbHoldDays', '눌림목', '시간 청산: 매수 후 이 거래일째 15:05 에 남은 수량 전량 매도(0 = 시간 청산 없음 · 손절·익절로만)', 'num', 0, { min: 0, max: 30, step: 1, unit: '일' }),
    F('pbHourGate', '눌림목', '시간별 종가 점검(2026-12-03): 검토 시각의 정시 종가(15:10 → 15:00, 19:00 → 19:00)가 그날 정규장 시가보다 높고, 앞선 시간봉들의 당일 최고가도 넘을 때만. 릴레이가 분봉으로 직접 계산 · 실패하면 DB 시간봉(없으면 한 시간 전 종가)', 'bool', true),
    F('pbEveOn', '눌림목', '저녁 추가 검토: 15:10 외에 애프터마켓(KRX·NXT, ~20:00) 시간에 한 번 더 같은 조건으로 검토 · 지정가 매수(하루 최대 종목 수는 합산)', 'bool', true),
    F('pbEveAt', '눌림목', '저녁 추가 검토 시각', 'time', '19:00', { min: '16:00', max: '19:45' }),
    F('ohUpPct', '매물대 공백 돌파', '위쪽 매물대를 재는 범위: 전일 종가에서 이 % 위까지', 'num', 50, { min: 10, max: 100, step: 5 }),
    F('ohMaxEok', '매물대 공백 돌파', '관찰 조건: 위쪽 개인 매물대(양수 구간 합)가 이 억원 이하', 'num', 50, { min: 0, max: 500, step: 5 }),
    F('ohLiqMinEok', '매물대 공백 돌파', '관찰 조건: 최근 20일 평균 거래대금이 이 억원 이상', 'num', 10, { min: 0, max: 500, step: 5 }),
    F('ohAmtX', '매물대 공백 돌파', '매수: 오늘 누적 거래대금이 20일 평균의 이 배 이상', 'num', 3, { min: 1, max: 20, step: 0.5 }),
    F('ohVolX', '매물대 공백 돌파', '매수: 등락률이 평소 일간 변동폭의 이 배 이상(아래 최소 상승률과 큰 쪽)', 'num', 1.5, { min: 0, max: 5, step: 0.1 }),
    F('ohMinRise', '매물대 공백 돌파', '매수: 최소 상승률 %', 'num', 3, { min: 1, max: 15, step: 0.5 }),
    F('ohHoldDays', '매물대 공백 돌파', '시간 청산: 매수 후 이 거래일째 15:05 에 남은 수량 전량 매도(0 = 시간 청산 없음)', 'num', 0, { min: 0, max: 120, step: 1 }),
    F('nhNearPct', '52주 신고가', '관찰 대상: 전일 종가가 52주 최고종가보다 이 % 이내로 낮은 종목(전일 신고가 포함)', 'num', 15, { min: 5, max: 30, step: 1 }),
    F('nhBreakPct', '52주 신고가', '돌파 판정: 현재가가 52주 최고종가보다 이 % 이상 높음', 'num', 0.5, { min: 0, max: 3, step: 0.1 }),
    F('nhImminentPct', '52주 신고가', '돌파 임박: 52주 최고종가까지 남은 거리가 이 % 이내(체결강도 기준 더 높음)', 'num', 3, { min: 0.5, max: 8, step: 0.5 }),
    F('nhExtMax', '52주 신고가', '추격 한도: 이미 넘은 종목은 신고가 위 이 % 이내일 때만(상승 추세 · 너무 오른 종목 제외)', 'num', 10, { min: 2, max: 30, step: 1 }),
    F('nhCttrBreak', '52주 신고가', '돌파·추세 매수: 체결강도 이상(%)', 'num', 110, { min: 0, max: 300, step: 5 }),
    F('nhCttrNear', '52주 신고가', '돌파 임박 매수: 체결강도 이상(%)', 'num', 130, { min: 0, max: 300, step: 5 }),
    F('nhLiqMinEok', '52주 신고가', '관찰 조건: 전일 거래대금이 이 억원 이상(0 = 제한 없음)', 'num', 10, { min: 0, max: 500, step: 5 }),
    F('nhMktFilter', '52주 신고가', '시장 필터: 전일 코스피(합성지수)가 그 앞 20일 평균 아래면 오늘 신규 매수 쉼', 'bool', true),
    F('ldTopN', '주도주 추세', '관찰 대상: 거래대금·상승률·무게/주식수 상위 몇 위까지(52주 신고가 종목은 제외 — 전략 F 몫)', 'num', 20, { min: 5, max: 50, step: 5 }),
    F('ldCttr', '주도주 추세', '매수: 체결강도 이상(%)', 'num', 110, { min: 0, max: 300, step: 5 }),
    F('chWMin', '주도주 컵앤핸들', '기준봉: 무게/주식수 하한(3 = 300% · 백테스트 3~5에서 성과, 작으면 성과 없음)', 'num', 3, { min: 0.5, max: 20, step: 0.5 }),
    F('chAmtEok', '주도주 컵앤핸들', '기준봉: 그날 거래대금 하한(시장의 관심)', 'num', 1000, { min: 300, max: 10000, step: 100, unit: '억' }),
    F('chBodyPct', '주도주 컵앤핸들', '기준봉: 양봉 몸통(시가 대비 종가) 하한', 'num', 5, { min: 2, max: 30, step: 1, unit: '%' }),
    F('chAmtX', '주도주 컵앤핸들', '기준봉: 직전 20일 평균 거래대금의 몇 배 이상', 'num', 2.5, { min: 1, max: 20, step: 0.5, unit: '배' }),
    F('chWin', '주도주 컵앤핸들', '기준봉 뒤 기다리는 최대 거래일(컵 길이, 40 ≈ 2개월)', 'num', 40, { min: 10, max: 90, step: 1, unit: '일' }),
    F('chDipPct', '주도주 컵앤핸들', '가짜하락 인정: 종가가 기준봉 종가보다 이 % 이상 내려간 적', 'num', 8, { min: 3, max: 30, step: 1, unit: '%' }),
    F('chDipMax', '주도주 컵앤핸들', '너무 깊은 하락: 저가가 기준봉 종가보다 이 % 넘게 빠지면 관찰 끝', 'num', 40, { min: 15, max: 60, step: 5, unit: '%' }),
    F('chW2', '주도주 컵앤핸들', '매수일: 오늘 무게/주식수 하한(0.3 = 30%, 15:10 현재 거래량 기준)', 'num', 0.3, { min: 0, max: 5, step: 0.1 }),
    F('chA2Eok', '주도주 컵앤핸들', '매수일: 오늘 거래대금 하한', 'num', 300, { min: 50, max: 5000, step: 50, unit: '억' }),
    F('chChasePct', '주도주 컵앤핸들', '추격 한도: 기준봉 종가보다 이 % 넘게 이미 오르면 제외', 'num', 15, { min: 3, max: 40, step: 1, unit: '%' }),
    F('chStopCap', '주도주 컵앤핸들', '손절 한도: 손절가(가짜하락 저점 −2%)가 매수가보다 이 % 넘게 아래면 이 % 에서 손절', 'num', 15, { min: 5, max: 25, step: 1, unit: '%' }),
    F('chHoldDays', '주도주 컵앤핸들', '시간 청산: 매수 후 이 거래일째 15:05 에 남은 수량 전량 매도(60 ≈ 3개월, 0 = 없음)', 'num', 60, { min: 0, max: 120, step: 5, unit: '일' }),
    F('chMrMin', '주도주 컵앤핸들', '시장 필터: 전날 시장 상태 점수가 이 점수 미만이면 신규 매수 쉼(0 = 끔 · 백테스트 40)', 'num', 40, { min: 0, max: 80, step: 5, unit: '점' }),
    F('tfLists', '오늘의 종목 추종', '따라 살 표', 'enum', 'nh', { opts: ENUM.tfLists }),
    F('tfUpOnly', '오늘의 종목 추종', '당일 상승 종목만: 살 때 등락률이 0%보다 클 때만', 'bool', false),
    F('tfEveOn', '오늘의 종목 추종', '저녁 추가 매수: NXT 마감 전 한 번 더 표를 다시 보고 NXT 거래 종목만 최우선 매도호가 지정가로(하루 최대 종목 수는 합산)', 'bool', true),
    F('tfEveAt', '오늘의 종목 추종', '저녁 추가 매수 시각', 'time', '19:40', { min: '15:40', max: '19:50' }),
    F('wlTopN', '당일 주도주', '매수: 무게/주식수 상위 몇 위까지(시총 상한·거래대금 하한은 위 대상 조건)', 'num', 10, { min: 3, max: 30, step: 1, unit: '위' }),
    F('wlSecTop', '당일 주도주', '업종 조건: 20일 강한 업종 이 순위 안의 종목만(0 = 끔 · 오늘 포함, 종목 5개 이상 업종)', 'num', 5, { min: 0, max: 20, step: 1, unit: '위' }),
    F('wlChgMax', '당일 주도주', '제외: 오늘 등락률이 이 이상(상한가 근처는 못 삼)', 'num', 28, { min: 10, max: 30, step: 1, unit: '%' }),
    F('wlMktMa', '당일 주도주', '시장 조건: 전체 종목 평균 지수가 이 일수 이동평균선 위인 날만', 'num', 20, { min: 5, max: 40, step: 5, unit: '일' }),
    F('wlMaxHold', '당일 주도주', '(주도주 상황판도 함께 씀) 동시에 보유하는 최대 종목 수', 'num', 15, { min: 1, max: 40, step: 1, unit: '종목' }),
    F('wlExitMa', '당일 주도주', '(주도주 상황판도 함께 씀) 매도: 15:15 현재가가 이 일수 이동평균선 아래면 전량(매수 당일 제외)', 'num', 10, { min: 5, max: 60, step: 1, unit: '일' }),
    F('wlStopPct', '당일 주도주', '(주도주 상황판도 함께 씀) 손절: 15:15 현재가가 매수가보다 이 % 이상 낮으면 전량', 'num', 10, { min: 3, max: 25, step: 1, unit: '%' }),
    F('wlHoldDays', '당일 주도주', '(주도주 상황판도 함께 씀) 최대 보유 거래일(0 = 없음)', 'num', 20, { min: 0, max: 120, step: 5, unit: '일' }),
    F('fbN', '외국인 매집 바스켓', '보유 종목 수(외국인 20일 순매수 ÷ 시총 상위)', 'num', 15, { min: 5, max: 18, step: 1, unit: '종목' }),
    F('fbEvery', '외국인 매집 바스켓', '교체 주기', 'num', 5, { min: 1, max: 20, step: 1, unit: '거래일' }),
    F('fbHedge', '외국인 매집 바스켓', '하락 구간(코스피200이 60일선 아래)에 KODEX 인버스를 바스켓과 같은 금액으로 보유', 'bool', true),
    F('jhFrnEok', '전황', '매수: 외국인 장중 잠정 순매수 하한', 'num', 30, { min: 0, max: 500, step: 5, unit: '억' }),
    F('jhReclaim', '전황', '20일선 재돌파만(전일 종가가 20일선 이하였던 종목이 오늘 20일선 위로) — 끄면 20일선 위 종목 전부', 'bool', true),
    F('jhExitMa', '전황', '매도: 15:15 현재가가 이 일수 이동평균선 아래면 전량 매도(매수 당일 제외)', 'num', 10, { min: 5, max: 60, step: 1, unit: '일' }),
    F('ldMktFilter', '주도주 추세', '시장 필터: 전일 코스피(합성지수)가 그 앞 20일 평균 아래면 오늘 신규 매수 쉼', 'bool', true),
    F('invMode', '인버스·사이드카', '전략 종류(A·B·C)', 'enum', 'regime', { opts: ENUM.invMode }),
    F('invCode', '인버스·사이드카', '매매할 ETF', 'enum', '114800', { opts: ENUM.invCode }),
    F('invMaDays', '인버스·사이드카', '하락 국면 기준: 코스피200이 이 일수 이동평균선 아래(A·C)', 'num', 60, { min: 20, max: 120, step: 5, unit: '일' }),
    F('invDropPct', '인버스·사이드카', 'C 사이드카 대리 신호: KODEX 200 이 이만큼 이상 하락(발동 기록이 없을 때)', 'num', 4, { min: 2, max: 8, step: 0.5, unit: '%' }),
    F('invHoldDays', '인버스·사이드카', 'C 보유 거래일(하락 국면이면 1일로 줄임) — 이 일수째 15:15 에 정리', 'num', 2, { min: 1, max: 5, step: 1, unit: '일' }),
    F('weights', '점수', '배점(합계 100)', 'weights', { flow: 35, cttr: 15, rise: 15, amt: 15, trend: 10, kw: 10 }, { parts: { flow: '수급', cttr: '체결강도', rise: '상승률', amt: '거래대금', trend: '추세', kw: '개인 물량 감소' } }),
    F('maxBuys', '매수 주문', '하루 최대 매수 종목 수', 'num', 5, { min: 1, max: 20, step: 1, unit: '종목' }),
    F('retryUnfilled', '매수 주문', '다음 검토 때 못 산 종목 다시 시도', 'bool', true),
    F('maxTries', '매수 주문', '종목당 하루 최대 주문 시도', 'num', 3, { min: 1, max: 6, step: 1, unit: '번' }),
    F('perStockKrw', '매수 주문', '종목당 금액', 'num', 1000000, { min: 100000, max: 50000000, step: 10000, unit: '원' }),
    F('totalCapKrw', '매수 주문', '총액 상한(0=없음)', 'num', 0, { min: 0, max: 500000000, step: 1000000, unit: '원' }),
    F('buyType', '매수 주문', '주문 방식(시장가는 기다리지 않고 바로 삼 — 아래 매수가·미체결 설정은 지정가일 때만 · 임시: 가상매매의 수급 돌파 전략은 시장가로 고정)', 'enum', 'limit', { opts: ENUM.buyType }),
    F('buyPick', '매수 주문', '매수가', 'enum', 'q1', { opts: ENUM.buyPick }),
    F('smartBuy', '매수 주문', '강세 종목은 최우선 매수 호가부터(끄면 항상 위 매수가 기준) — 체결강도·시가 대비 상승이 크거나 잔량 최다 호가가 현재가보다 멀 때', 'bool', true),
    F('smartCttr', '매수 주문', '강세 기준: 체결강도 이상', 'num', 120, { min: 100, max: 300, step: 5, unit: '%' }),
    F('smartRise', '매수 주문', '강세 기준: 시가 대비 상승 이상', 'num', 2, { min: 0.5, max: 8, step: 0.5, unit: '%' }),
    F('q1GapPct', '매수 주문', '잔량 최다 호가가 현재가보다 이만큼 낮으면 최우선 매수 호가로', 'num', 0.8, { min: 0.3, max: 3, step: 0.1, unit: '%' }),
    F('chaseAsk', '매수 주문', '정정 후에도 못 사면 한 번 더 최우선 매도 호가로(추격 상한 안에서만, 손익비 재확인)', 'bool', true),
    F('chasePct', '매수 주문', '추격 상한(알림 시점 가격 대비)', 'num', 1, { min: 0.3, max: 3, step: 0.1, unit: '%' }),
    F('chaseWaitMin', '매수 주문', '추격 뒤 체결 대기(못 사면 취소)', 'num', 3, { min: 1, max: 30, step: 1, unit: '분' }),
    F('rrSlack', '매수 주문', '정정·추격 때 손익비 허용 오차(호가 단위 내림 감안)', 'num', 10, { min: 0, max: 30, step: 1, unit: '%' }),
    F('intentLostSec', '매수 주문', '주문 결과를 모를 때 확인 불가로 처리하기까지(서버 재시작 등 — 중복 주문 방지용, 너무 짧으면 중복 위험)', 'num', 60, { min: 30, max: 600, step: 10, unit: '초' }),
    F('recheckPct', '매수 주문', '승인 후 재확인 허용 변동', 'num', 1.5, { min: 0.5, max: 5, step: 0.1, unit: '%' }),
    F('fillWaitMin', '매수 주문', '미체결 → 정정까지 대기', 'num', 3, { min: 1, max: 30, step: 1, unit: '분' }),
    F('repriceTo', '매수 주문', '정정 가격', 'enum', 'bid1', { opts: ENUM.repriceTo }),
    F('cancelWaitMin', '매수 주문', '정정 후 → 끝낼 때까지 대기', 'num', 3, { min: 1, max: 60, step: 1, unit: '분' }),
    F('unfilledEnd', '매수 주문', '그래도 미체결이면', 'enum', 'cancel', { opts: ENUM.unfilledEnd }),
    F('approval', '매수 주문', '승인 방식(가상매매는 어떻게 설정해도 알림 직후 자동 승인 — 성과 검증을 위해 체결이 승인 대기로 막히지 않게 함)', 'enum', 'manual', { opts: ENUM.approval }),
    F('regimeMode', '시장 상태', '시장 상태 점수 반영', 'enum', 'info', { opts: ENUM.regimeMode }),
    F('regimeCaution', '시장 상태', '보수 단계(30~49점) 금액', 'num', 50, { min: 10, max: 100, step: 5, unit: '%' }),
    F('regimeDefense', '시장 상태', '방어 단계(30점 미만) 금액', 'num', 25, { min: 10, max: 100, step: 5, unit: '%' }),
    F('stopPct', '매도', '손절', 'num', 5, { min: 2, max: 10, step: 0.5, unit: '%' }),
    F('rr', '매도', '손익비(매물대 없을 때 목표)', 'num', 3, { min: 1, max: 5, step: 0.5, unit: '배' }),
    F('noSupplyPct', '매도', '위쪽 매물대가 없을 때 최고 목표(매수가 대비)', 'num', 30, { min: 5, max: 100, step: 5, unit: '%' }),
    F('minRr', '매도', '손익비 하한(목표가 이익 ÷ 손절 손실, 미달이면 매수 안 함 · 0=끔)', 'num', 3, { min: 0, max: 5, step: 0.5, unit: '배' }),
    F('tpStyle', '매도', '익절 방식', 'enum', 'r', { opts: ENUM.tpStyle }),
    F('tp1Pct', '매도', '1단계 익절(고정 % 방식)', 'num', 6, { min: 1, max: 30, step: 0.5, unit: '%' }),
    F('tp2Pct', '매도', '2단계 익절(고정 % 방식, 1단계보다 높게)', 'num', 9, { min: 2, max: 50, step: 0.5, unit: '%' }),
    F('tp1Share', '매도', '1단계 매도 비중(나머지는 2단계)', 'num', 50, { min: 10, max: 90, step: 10, unit: '%' }),
    F('tp2Fixed', '매도', '2단계는 도달 즉시 매도(트레일링 없이 그 가격에 파는 고정 익절 · 컵앤핸들 2)', 'bool', false),
    F('runnerPct', '매도', '러너 비중(목표 없이 트레일링만 · 새 방식에서만)', 'num', 20, { min: 0, max: 50, step: 5, unit: '%' }),
    F('ratchet', '매도', '손절 올리기(항상 적용 — 이 설정과 상관없이 1단계 체결 시 본전, 이후 단계마다 상승)', 'bool', true),
    F('split', '매도', '익절 분할 수', 'num', 5, { min: 1, max: 5, step: 1, unit: '회' }),
    F('minPct', '매도', '1단계 익절 최소', 'num', 3, { min: 1, max: 10, step: 0.5, unit: '%' }),
    F('trail', '매도', '트레일링(익절가 도달 뒤 고점 대비 이만큼 내리면 매도)', 'num', 2, { min: 0.5, max: 20, step: 0.5, unit: '%' }),
    F('eodWeak', '매도', '약한 종목 처리(정리는 승인 후에만, 무응답이면 유지)', 'enum', 'ask', { opts: ENUM.eodWeak }),
    /* 실거래 전환 2단계(2026-11-18): 실행 모드·금액 자동 조정·이상 동작 차단. 기본값 = 가상·고정 금액 → 지금과 같은 동작 */
    F('execMode', '실행 모드', '실행 모드(실전으로 바꿀 때 PIN 다시 확인 · 진행 중 주문·보유·이월이 없을 때만)', 'enum', 'paper', { opts: ENUM.execMode }),
    F('liveAutoOk', '실행 모드', '실전 자동 승인 허용(끄면 실전은 직접 승인해야 매수 — 드라이런 점검 기간은 끔)', 'bool', false),
    F('dryDays', '실행 모드', '드라이런 점검 기간(지나면 "실전 전환 가능" 알림만 — 드라이런은 그대로 계속)', 'num', 3, { min: 1, max: 10, step: 1, unit: '거래일' }),
    F('sizeMode', '매수 금액', '종목당 금액 정하는 방식', 'enum', 'fixed', { opts: ENUM.sizeMode }),
    F('sizePct', '매수 금액', '잔고 기준 비중(0=1÷하루 최대 매수 종목 수)', 'num', 0, { min: 0, max: 100, step: 1, unit: '%' }),
    F('paperCapitalKrw', '매수 금액', '가상 운용 자금(가상 전략이 잔고 기준일 때)', 'num', 10000000, { min: 1000000, max: 1000000000, step: 1000000, unit: '원' }),
    F('minOrderKrw', '매수 금액', '최소 주문 금액(이보다 작으면 사지 않음)', 'num', 100000, { min: 10000, max: 5000000, step: 10000, unit: '원' }),
    F('maxOrdersDay', '실전 안전장치', '하루 주문 횟수 상한(정정 포함)', 'num', 20, { min: 1, max: 100, step: 1, unit: '번' }),
    F('rejectStop', '실전 안전장치', '주문 거부가 이만큼이면 그날 전략 정지', 'num', 3, { min: 1, max: 10, step: 1, unit: '번' }),
    F('unsureStop', '실전 안전장치', '접수 확인 실패(KIS 응답 없음)가 이만큼이면 그날 전략 정지', 'num', 2, { min: 1, max: 10, step: 1, unit: '번' }),
  ],
  closing: [
    F('judgeAt', '적용 시간', '종가 판정·알림 시각(정규장 종목)', 'time', '14:45', { min: '14:30', max: '15:10' }),
    F('replyMin', '적용 시간', '정리 답 마감까지(정규장 종목)', 'num', 15, { min: 5, max: 25, step: 1, unit: '분' }),
    F('nxtJudgeAt', '적용 시간', '종가 판정·알림 시각(NXT 거래 종목)', 'time', '18:30', { min: '16:00', max: '19:30' }),
    F('nxtReplyMin', '적용 시간', '정리 답 마감까지(NXT 거래 종목)', 'num', 30, { min: 5, max: 55, step: 1, unit: '분' }),
    F('convertAt', '적용 시간', '오버나잇 전환 시각', 'time', '20:00', { min: '15:30', max: '20:00' }),
    F('needAboveAvg', '넘길 자격', '현재가 > 매수 평균가', 'bool', true),
    F('highNearPct', '넘길 자격', '당일 고가 대비 이내', 'num', 2, { min: 0.5, max: 5, step: 0.5, unit: '%' }),
    F('carryFlow', '넘길 자격', '수급', 'enum', 'any', { opts: ENUM.carryFlow }),
    F('holdOn', '아침 보류(장중 전환)', '매수가보다 낮게 시작하면 매도 보류 → 장중 전략으로 전환', 'bool', true),
    F('holdMode', '아침 보류(장중 전환)', '보류 조건', 'enum', 'price', { opts: ENUM.holdMode }),
    F('holdGraceMin', '아침 보류(장중 전환)', '전환 종목 손절 유예(09:00부터)', 'num', 0, { min: 0, max: 180, step: 5, unit: '분' }),
    F('idxFloor', '넘길 자격', '지수 하한(코스피·코스닥)', 'num', -1, { min: -3, max: 0, step: 0.1, unit: '%' }),
    F('closeBuyOn', '종가베팅 저녁 매수(NXT)', '저녁에 새 후보를 골라 매수', 'bool', true),
    F('closeBuyWatchFrom', '종가베팅 저녁 매수(NXT)', '관찰 시작 시각', 'time', '18:00', { min: '16:00', max: '19:00' }),
    F('closeBuyWatchMin', '종가베팅 저녁 매수(NXT)', '관찰 간격(0=관찰 없이 바로 선정)', 'num', 30, { min: 0, max: 60, step: 5, unit: '분' }),
    F('closeBuyBonus', '종가베팅 저녁 매수(NXT)', '관찰 통과 가점(최대)', 'num', 10, { min: 0, max: 20, step: 1, unit: '점' }),
    F('closeBuyAt', '종가베팅 저녁 매수(NXT)', '최종 선정·알림 시각', 'time', '19:30', { min: '16:00', max: '19:30' }),
    F('closeBuyEnd', '종가베팅 저녁 매수(NXT)', '승인·주문 마감 시각', 'time', '19:50', { min: '16:10', max: '19:55' }),
    F('closeBuyMax', '종가베팅 저녁 매수(NXT)', '하루 최대 매수 종목 수', 'num', 3, { min: 1, max: 10, step: 1, unit: '종목' }),
    F('closeBuyHighPct', '종가베팅 저녁 매수(NXT)', '당일 고가 대비 종가 낙폭 한도', 'num', 5, { min: 1, max: 10, step: 0.5, unit: '%' }),
    F('closeBuyPenaltyFrom', '종가베팅 저녁 매수(NXT)', '이 낙폭부터 점수 감점', 'num', 2, { min: 0.5, max: 5, step: 0.5, unit: '%' }),
    F('closeBuyPenaltyMax', '종가베팅 저녁 매수(NXT)', '낙폭 한도에서의 최대 감점', 'num', 30, { min: 0, max: 60, step: 5, unit: '점' }),
    F('closeBuyApproval', '종가베팅 저녁 매수(NXT)', '매수 승인 방식', 'enum', 'auto', { opts: ENUM.cbApproval }),
    F('overnightStopPct', '오버나잇', '밤새 유지할 손절', 'num', 5, { min: 2, max: 10, step: 0.5, unit: '%' }),
    F('gapCut', '다음 날 매도', '갭 하락 즉시 전량', 'num', -3, { min: -10, max: -1, step: 0.5, unit: '%' }),
    F('slices', '다음 날 매도', '분할 매도 시각', 'times', ['09:05', '09:10', '09:15'], { min: '09:01', max: '10:00', maxLen: 5 }),
  ],
};
/* 2026-11-19 종가베팅 독립: 종가베팅 전략이 장중 전략에 기대지 않고 스스로 고르고·사고·파는 데 쓰는 조건을 자기 값으로 가진다.
   처음엔 장중 기본 전략(intraday-default)의 값을 복사해 시작(실행 모드·실전 자동 승인·안전장치는 복사하지 않고 가상·끔에서 시작) */
const CLOSE_COPY = ['capMinEok', 'maTrend', 'smx', 'smxWin', 'flowForeign', 'flowInst', 'flowProgram', 'poolTop', 'sectorMax', 'weights',
  'perStockKrw', 'totalCapKrw', 'buyPick', 'fillWaitMin', 'repriceTo', 'cancelWaitMin', 'unfilledEnd', 'regimeMode', 'regimeCaution', 'regimeDefense',
  'stopPct', 'rr', 'tpStyle', 'runnerPct', 'tp1Pct', 'tp2Pct', 'tp1Share', 'ratchet', 'trail', 'split', 'minPct', 'eodWeak',
  'execMode', 'liveAutoOk', 'dryDays', 'amtMinEok', 'sizeMode', 'sizePct', 'paperCapitalKrw', 'minOrderKrw', 'maxOrdersDay', 'rejectStop', 'unsureStop'];
const CLOSE_NOCOPY = new Set(['execMode', 'liveAutoOk', 'dryDays', 'maxOrdersDay', 'rejectStop', 'unsureStop']);   // 처음 복사할 때도 장중 값을 가져오지 않음(가상·끔·기본 안전장치에서 시작)
const CLOSE_GROUP = { '대상': '후보 조건(장중 전략과 따로)', '매수 조건': '후보 조건(장중 전략과 따로)', '후보 수': '후보 조건(장중 전략과 따로)', '점수': '후보 조건(장중 전략과 따로)',
  '매수 주문': '매수 주문', '시장 상태': '시장 상태', '매도': '아침 보류(장중 전환) 뒤 매도 계획', '실행 모드': '실행 모드', '매수 금액': '매수 금액', '실전 안전장치': '실전 안전장치' };
const CLOSE_LABEL = { eodWeak: '약한 종목 처리(아침 보류로 장중 전환된 종목의 14:45·18:30 판정)', perStockKrw: '종목당 금액', totalCapKrw: '총액 상한(0=없음)' };
SCHEMA.closing = SCHEMA.closing.concat(SCHEMA.intraday.filter(f => CLOSE_COPY.includes(f.key)).map(f => ({ ...f, group: CLOSE_GROUP[f.group] || f.group, label: CLOSE_LABEL[f.key] || f.label,
  ...(f.key === 'execMode' ? { label: '실행 모드(어느 장부로 살지 · 실전으로 바꿀 때 PIN · 진행 중 주문·보유·이월이 없을 때만)' } : {}) })));
const OLD_W = [['flow', 40], ['cttr', 15], ['rise', 15], ['amt', 15], ['trend', 15]];   // 개인 계좌수 항목이 생기기 전 기본 배점
const KINDS = { intraday: '장중매매', closing: '종가베팅' };
const MAX_ACTIVE = { intraday: 14, closing: 1 };   // 동시에 켤 수 있는 수(종가베팅은 장중 보유분을 넘겨받는 방식이라 하나만). 장중은 쪽(가상매매·실전매매)마다 3개
/* 전략 글자 고정(2026-12-23): 전략을 끄거나 켜도 다른 전략의 글자가 밀리지 않게, 기본 전략은 늘 같은 글자를 쓰고 나머지는 남는 글자를 만든 순서로 받는다 */
const FIXED_LETTER = { 'intraday-default': 'A', 'ignite-default': 'C', 'pullback-default': 'D', 'overhead-default': 'E', 'newhigh-default': 'F', 'leader-default': 'G', 'cuph-default': 'H', 'cuph2-default': 'I', 'jh-default': 'J', 'tfamt-default': 'K', 'wl-default': 'L', 'lb-default': 'M', 'fb-default': 'P', 'rsflip-default': 'R', 'rs20-default': 'S' };
function lettersOf(list) {
  const out = {}, used = new Set(Object.values(FIXED_LETTER)), free = LETTERS.filter(x => !used.has(x));
  const L = (list || []).filter(r => r.kind === 'intraday' && !r.archived);
  for (const r of L) if (FIXED_LETTER[r.id]) out[r.id] = FIXED_LETTER[r.id];
  for (const on of [true, false]) for (const r of L) if (!out[r.id] && !!r.enabled === on && free.length) out[r.id] = free.shift();   // 켜진 전략 먼저
  if (L.some(r => r.enabled && !out[r.id])) { const busy = new Set(L.filter(r => r.enabled).map(r => out[r.id])), spare = LETTERS.filter(x => !busy.has(x)); for (const r of L) if (r.enabled && !out[r.id] && spare.length) { const x = spare.shift(); for (const k of Object.keys(out)) if (out[k] === x) delete out[k]; out[r.id] = x; } }   // 글자가 모자라면 꺼진 전략의 글자를 빌림
  return out;
}
const LETTERS = 'ABCDEFGHIJKLMOPQRSTUVWXYZ'.split('');   // N 은 종가베팅 글자라 건너뜀   // 켜진 장중 전략 글자(텔레그램 답장 A1·D2). 가상·실전 합쳐 최대 6
/* 쪽: 가상매매(실행 모드 가상) · 실전매매(드라이런·실전) — 2026-11-19 */
/* 드라이런 점검 진행(2026-11-19): 드라이런으로 돈 거래일 수. dates = 시작일 이후 이 전략의 기록이 있는 거래일들.
   끝난 날 수(n) = 오늘 이전 기록일 + (오늘 기록이 있고 15:30 이후면 1). 진행 중인 오늘은 day 에 +1 로 보여줌 */
function dryProgress(dates, today, min, total) {
  const set = new Set((dates || []).map(String)), past = [...set].filter(d => d < today).length, hasToday = set.has(today), closed = hasToday && min >= 15 * 60 + 30;
  const n = past + (closed ? 1 : 0), t = Math.max(1, +total || 3);
  return { n, day: Math.min(t, n + (hasToday && !closed ? 1 : 0)), total: t, done: n >= t, running: hasToday && !closed };
}
const sideOfParams = p => (p && p.execMode && p.execMode !== 'paper' ? 'real' : 'paper');

const defaults = kind => Object.fromEntries((SCHEMA[kind] || []).map(f => [f.key, JSON.parse(JSON.stringify(f.def))]));
/* 장중 조건 → 종가 전략 조건(복사 대상만, 실행 모드·안전장치 제외). 결과는 검증을 거친 값 */
function closingFromIntraday(cp, ip) {
  const pick = {}; for (const k of CLOSE_COPY) if (!CLOSE_NOCOPY.has(k) && ip && ip[k] !== undefined) pick[k] = JSON.parse(JSON.stringify(ip[k]));
  const v = validate('closing', { ...(cp || {}), ...pick, execMode: 'paper', liveAutoOk: false });
  return v.val || { ...(cp || {}) };
}

/* 검증: 모르는 키는 버리고, 빠진 키는 base(없으면 기본값)로 채움 → { val } | { errs:[{key,msg}] } */
function validate(kind, input, base) {
  const S = SCHEMA[kind];
  if (!S) return { errs: [{ key: 'kind', msg: '전략 유형이 올바르지 않습니다' }] };
  const src = input && typeof input === 'object' ? input : {}, b = { ...defaults(kind), ...(base || {}) }, val = {}, errs = [];
  const bad = (f, msg) => errs.push({ key: f.key, msg: `${f.label}: ${msg}` });
  for (const f of S) {
    let v = src[f.key] === undefined ? b[f.key] : src[f.key];
    if (f.key === 'eodWeak' && v === 'auto_sell') v = 'ask';   // 예전 '자동 정리' 값 — 이제 정리는 항상 승인 후에만
    if (f.type === 'num') {
      const n = typeof v === 'string' && v.trim() !== '' ? +v : v;
      if (typeof n !== 'number' || !isFinite(n)) { bad(f, '숫자가 아닙니다'); continue; }
      if (n < f.min || n > f.max) { bad(f, `${f.min}~${f.max}${f.unit || ''} 사이여야 합니다`); continue; }
      const k = Math.round(n / f.step);
      if (Math.abs(k * f.step - n) > 1e-9) { bad(f, `${f.step}${f.unit || ''} 단위여야 합니다`); continue; }
      val[f.key] = Math.round(k * f.step * 1e6) / 1e6;
    } else if (f.type === 'time') {
      const m = tmin(v);
      if (isNaN(m) || m < tmin(f.min) || m > tmin(f.max)) { bad(f, `${f.min}~${f.max} 사이 HH:MM`); continue; }
      val[f.key] = hhmm(m);
    } else if (f.type === 'times') {
      const a = Array.isArray(v) ? v.map(tmin) : [];
      if (!a.length || a.length > f.maxLen || a.some(m => isNaN(m) || m < tmin(f.min) || m > tmin(f.max))) { bad(f, `1~${f.maxLen}개, ${f.min}~${f.max} 사이`); continue; }
      if (a.some((m, i) => i && m <= a[i - 1])) { bad(f, '시각이 앞에서부터 늘어나야 합니다'); continue; }
      val[f.key] = a.map(hhmm);
    } else if (f.type === 'bool') {
      if (typeof v !== 'boolean') { bad(f, '켜기/끄기 값이 아닙니다'); continue; }
      val[f.key] = v;
    } else if (f.type === 'enum') {
      if (!Object.prototype.hasOwnProperty.call(f.opts, v)) { bad(f, '선택지에 없는 값입니다'); continue; }
      val[f.key] = v;
    } else if (f.type === 'weights') {
      let o = v && typeof v === 'object' ? v : {};
      const out = {};
      if (o.kw === undefined && OLD_W.every(([k, x]) => o[k] === x)) o = f.def;   // 손대지 않은 예전 기본 배점(개인 물량 항목 없음)은 새 기본 배점으로 올림
      let ok = true;
      for (const p of Object.keys(f.parts)) { const n = o[p] === undefined && p === 'kw' ? 0 : +o[p];   // 예전에 저장한 배점에는 개인 물량 항목이 없음 → 0점으로 간주
         if (!Number.isInteger(n) || n < 0 || n > 100) ok = false; out[p] = n; }
      if (!ok) { bad(f, '각 배점은 0~100 정수'); continue; }
      const sum = Object.values(out).reduce((a, x) => a + x, 0);
      if (sum !== 100) { bad(f, `합계가 ${sum}입니다(100이어야 함)`); continue; }
      val[f.key] = out;
    }
  }
  if (!errs.length && kind === 'closing' && val.regimeDefense > val.regimeCaution) errs.push({ key: 'regimeDefense', msg: '방어 단계 금액은 보수 단계 금액보다 클 수 없습니다' });
  if (!errs.length && kind === 'intraday') {
    if (val.regimeDefense > val.regimeCaution) errs.push({ key: 'regimeDefense', msg: '방어 단계 금액은 보수 단계 금액보다 클 수 없습니다' });
    if (val.tpStyle === 'fixed' && !(val.tp2Pct > val.tp1Pct)) errs.push({ key: 'tp2Pct', msg: '2단계 익절은 1단계보다 높아야 합니다' });
    if (val.notifyTop > val.poolTop) errs.push({ key: 'notifyTop', msg: '알림에 싣는 수는 점수 상위 후보 수보다 클 수 없습니다' });
    const dl = tmin(val.selectAt) + val.noticeAfter + val.approveWindow;
    const dlMax = (val.selector === 'pullback' || val.selector === 'inverse' || val.selector === 'cuph' || val.selector === 'cuph2' || val.selector === 'tf' || val.selector === 'rsflip' || val.selector === 'rs20' || val.selector === 'wl' || val.selector === 'lb' || val.selector === 'fb') ? 15 * 60 + 15 : 14 * 60 + 30;
    if (dl > dlMax) errs.push({ key: 'approveWindow', msg: `승인 마감이 ${hhmm(dl)}입니다(${hhmm(dlMax)} 이전이어야 함)` });
  }
  if (!errs.length && kind === 'intraday' && val.roundMin > 0) {
    if (tmin(val.roundEnd) <= tmin(val.selectAt)) errs.push({ key: 'roundEnd', msg: '마지막 검토 시각은 첫 선정 시각보다 늦어야 합니다' });
    else if (tmin(val.roundEnd) + val.approveWindow > 15 * 60 + 15) errs.push({ key: 'roundEnd', msg: `마지막 검토의 승인 마감이 ${hhmm(tmin(val.roundEnd) + val.approveWindow)}입니다(15:15 이전이어야 함)` });
  }
  if (!errs.length && kind === 'closing' && tmin(val.slices[val.slices.length - 1]) >= 15 * 60 + 20) errs.push({ key: 'slices', msg: '분할 매도 시각이 너무 늦습니다' });
  if (!errs.length && kind === 'closing') {
    const reply = tmin(val.judgeAt) + val.replyMin, nreply = tmin(val.nxtJudgeAt) + val.nxtReplyMin;
    if (reply > 15 * 60 + 25) errs.push({ key: 'replyMin', msg: `정규장 종목 답 마감이 ${hhmm(reply)}입니다(15:25 이전이어야 함)` });
    else if (tmin(val.nxtJudgeAt) <= reply) errs.push({ key: 'nxtJudgeAt', msg: 'NXT 종목 판정 시각은 정규장 종목 답 마감보다 늦어야 합니다' });
    else if (nreply > tmin(val.convertAt)) errs.push({ key: 'nxtReplyMin', msg: `NXT 종목 답 마감이 ${hhmm(nreply)}입니다(오버나잇 전환 ${val.convertAt} 이전이어야 함)` });
    else if (tmin(val.closeBuyEnd) <= tmin(val.closeBuyAt)) errs.push({ key: 'closeBuyEnd', msg: '종가베팅 매수 마감은 선정 시각보다 늦어야 합니다' });
    else if (tmin(val.closeBuyEnd) > tmin(val.convertAt) - 5) errs.push({ key: 'closeBuyEnd', msg: `종가베팅 매수 마감은 오버나잇 전환(${val.convertAt}) 5분 전까지여야 합니다` });
    else if (val.closeBuyWatchMin > 0 && tmin(val.closeBuyWatchFrom) >= tmin(val.closeBuyAt)) errs.push({ key: 'closeBuyWatchFrom', msg: '관찰 시작 시각은 최종 선정 시각보다 빨라야 합니다' });
    else if (val.closeBuyPenaltyFrom >= val.closeBuyHighPct) errs.push({ key: 'closeBuyPenaltyFrom', msg: '감점 시작 낙폭은 낙폭 한도보다 작아야 합니다' });
  }
  return errs.length ? { errs } : { val };
}

const show = (f, v) => {
  if (v == null) return '–';
  if (f.type === 'bool') return v ? '켜기' : '끄기';
  if (f.type === 'enum') return f.opts[v] || String(v);
  if (f.type === 'times') return v.join('·');
  if (f.type === 'weights') return Object.keys(f.parts).map(p => `${f.parts[p]} ${v[p]}`).join(' · ');
  if (f.type === 'num') return `${f.key === 'perStockKrw' ? v.toLocaleString('ko-KR') : v}${f.unit || ''}`;
  return String(v);
};
/* 변경점: [{key,label,from,to}] (표시용 문자열) */
function diff(kind, a, b) {
  const out = [];
  for (const f of SCHEMA[kind] || []) if (JSON.stringify(a && a[f.key]) !== JSON.stringify(b && b[f.key])) out.push({ key: f.key, label: f.label, from: show(f, a && a[f.key]), to: show(f, b && b[f.key]) });
  return out;
}

/* 엔진이 쓰는 형태로 풀어 줌(시각 → 분) */
/* 종가베팅 저녁 관찰 회차 시각(분): 시작 시각부터 간격마다, 최종 선정 시각 전까지 */
function cbWatchTimes(C) {
  const out = [], step = +C.closeBuyWatchMin || 0;
  if (!C.closeBuyOn || step <= 0) return out;
  for (let t = tmin(C.closeBuyWatchFrom); t < tmin(C.closeBuyAt) && out.length < 12; t += step) out.push(t);
  return out;
}
function timesOf(I, C) {
  const sel = tmin(I.selectAt), notice = sel + I.noticeAfter, deadline = notice + I.approveWindow;
  const judge = tmin(C.judgeAt), reply = judge + C.replyMin, njudge = tmin(C.nxtJudgeAt), nreply = njudge + C.nxtReplyMin;
  const eve = I.selector === 'pullback' && I.pbEveOn !== false ? tmin(I.pbEveAt || '19:00') : (I.selector === 'tf' || I.selector === 'rsflip' || I.selector === 'rs20') && I.tfEveOn !== false ? tmin(I.tfEveAt || '19:40') : null;   // 눌림목 저녁 추가 검토(2026-12-03) · 오늘의 종목 추종 NXT 저녁 매수(2026-12-21) · R/S Flip 추종(2026-12-30)
  return { sel, notice, deadline, selEnd: deadline + 30, eve, judge, reply, njudge, nreply, cbWatch: cbWatchTimes(C), cbAt: tmin(C.closeBuyAt), cbEnd: tmin(C.closeBuyEnd), convert: tmin(C.convertAt), slices: C.slices.map(tmin) };
}

const CLOSE_DESC_OLD = /약한 종목을 (알려 )?승인 후 정리/;   // 장중 보유분을 넘겨받던 때의 설명(독립 전환 때 새 설명으로 바꿈)
/* 2026-12-29: 인버스·종가베팅을 뺀 모든 일반 전략의 매수 시점 매도계획을 K(거래대금 신기록, tfamt-default) 기준으로 통일.
   K(TF_BASE)의 매도 값 그대로 — 손절 −5%(장중 터치 즉시) · 익절 새 방식(+1R·중간·목표 25/25/50) · 러너 20% 트레일링 · 손절 올리기 · 트레일 2% · 당일 청산 없음.
   norm()(저장된 전략을 불러올 때)과 auto.js execOpt()(매수 주문을 만들 때)가 이 값을 쓴다 */
const K_EXIT = Object.freeze({ stopPct: 5, rr: 3, noSupplyPct: 30, tpStyle: 'r', tp1Pct: 6, tp2Pct: 9, tp1Share: 50, tp2Fixed: false, runnerPct: 20, ratchet: true, split: 5, minPct: 3, trail: 2, flatOn: false });
const isGeneral = (kind, p) => kind !== 'closing' && !(p && p.selector === 'inverse');   // 인버스·종가베팅을 뺀 일반 전략
const applyK = (kind, p) => (isGeneral(kind, p) ? { ...p, ...K_EXIT } : p);
const CLOSE_DESC = '장중 전략과 따로 움직임 — 18:00부터 30분마다 종가 강한 NXT 종목을 관찰해 19:30에 골라 NXT 지정가로 사서, 20:00에 이월해 다음 날 아침 분할 매도(매수가보다 낮으면 보류하고 장중 계획으로 전환)';
const BUILTIN0 = [
  { id: 'intraday-default', name: '수급 돌파 장중', kind: 'intraday', builtin: true, desc: '오전 외국인·기관·프로그램 동시 순매수 + 체결강도 강세 종목을 사서 당일 손절·5분할 익절' },
  { id: 'closing-default', name: '장중 강세 이월', kind: 'closing', builtin: true, desc: CLOSE_DESC },
];
/* 장초 상승 포착("시동", 2026-11-25) 기본값: 중소형(시총 3천억~4조 미만)을 09:15부터 10분 간격으로 훑어 종목당 100만원·하루 5종목, 15:14 전량 청산(가상) */
const IGNITE_PRESET = { selector: 'ignite', capMinEok: 0, capMaxEok: 0, amtMinEok: 100, amtMinEokPm: 100, amtPmFrom: '12:00', maTrend: true, smx: 'off', flowForeign: 'ignore', flowInst: 'ignore', flowProgram: 'ignore', altFlowOn: false, kwOn: false,
  selectAt: '09:15', noticeAfter: 0, approveWindow: 5, roundMin: 10, roundEnd: '14:30', openRiseMax: 6, cttrMin: 120, poolTop: 5, notifyTop: 5, sectorMax: 2, maxBuys: 5, maxTries: 1, retryUnfilled: false, perStockKrw: 1000000, approval: 'auto',
  buyType: 'market', ...K_EXIT, minRr: 0, flatAt: '15:14', execMode: 'paper' };
const BUILTIN = BUILTIN0.concat([{ id: 'ignite-default', name: '장초 상승 포착(시동)', kind: 'intraday', builtin: true, off: true, preset: IGNITE_PRESET, desc: '시총 3천억~4조 미만 중소형주 중 처음부터 많이 뜬 종목은 빼고, 09시 이후 거래가 붙으며 오르기 시작하는 종목을 09:15부터 10분마다 포착해 가상 매수(종목당 100만원·하루 5종목) · 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림) · 손절 매수가 −5%.' }]);
/* 눌림목("기준봉 시가 회복", 2026-11-26 규칙 교체 · 198 백테스트) 기본값: 15:10 에 후보를 골라 시장가로 매수(가상), 매수가 −5% 아래 종가 마감 손절 · +10/+15% 2분할(손절 5% 기준 손익비 1:2·1:3, 최대 목표 15%) · 시간 청산 없음.
   하루 최대 3종목(종목당 100만원). 시총 상한 같은 조건은 처음엔 모두 끄고 신호를 모은다(스마트머니 점검만 켜짐) */
const PULLBACK_PRESET = { selector: 'pullback', capMinEok: 0, capMaxEok: 0, amtMinEok: 100, maTrend: true, smx: 'off', flowForeign: 'ignore', flowInst: 'ignore', flowProgram: 'ignore', altFlowOn: false, kwOn: false,
  selectAt: '15:10', noticeAfter: 0, approveWindow: 5, roundMin: 0, poolTop: 5, notifyTop: 5, sectorMax: 2, maxBuys: 3, maxTries: 1, retryUnfilled: false, perStockKrw: 1000000, approval: 'auto',
  buyType: 'market', ...K_EXIT, minRr: 0, execMode: 'paper',
  pbWMin: 0.5, pbBodyPct: 10, pbClosePos: 70, pbBarAmtEok: 500, pbBarAmtX: 4, pbRef: 'close', pbMaxAge: 63, pbDipPct: 0, pbBreakPct: 1, pbChasePct: 6, pbStopBelowPct: 5, pbHoldDays: 0, pbSmGate: true, pbHourGate: true, pbEveOn: true, pbEveAt: '19:00' };
BUILTIN.push({ id: 'pullback-default', name: '눌림목(기준봉 시가 회복)', kind: 'intraday', builtin: true, off: true, preset: PULLBACK_PRESET, desc: '최근 3개월 안의 기준봉(양봉 +10%↑ · 종가 상단 70%↑ · 무게 0.5↑ · 거래대금 500억↑이면서 20일 평균 4배↑) 중 무게 큰 2개를 관찰해, 주가가 그 기준봉 시가 아래로 빠졌고 스마트머니 1개월·3개월에서 주도 세력이 아직 안 빠졌으면, 현재가가 시가를 +1% 이상 돌파하는 15:10 에 가상 매수(종목당 100만원·하루 3종목) · 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림) · 손절 매수가 −5%. 과거 14개월 백테스트: 거래 55건·승률 51%·평균 +1.3%·손익비 1.3(전반·후반 모두 플러스, 표본 작음 — 가상으로 계속 검증)' });
const OVERHEAD_PRESET = { selector: 'overhead', capMinEok: 0, capMaxEok: 0, amtMinEok: 100, maTrend: true, smx: 'off', flowForeign: 'ignore', flowInst: 'ignore', flowProgram: 'ignore', altFlowOn: false, kwOn: true, kwMax: 100,
  selectAt: '09:20', noticeAfter: 0, approveWindow: 5, roundMin: 10, roundEnd: '14:30', cttrMin: 110, poolTop: 5, notifyTop: 5, sectorMax: 2, maxBuys: 3, maxTries: 1, retryUnfilled: false, perStockKrw: 1000000, approval: 'auto',
  buyType: 'market', ...K_EXIT, minRr: 0, execMode: 'paper',
  ohUpPct: 50, ohMaxEok: 50, ohLiqMinEok: 10, ohAmtX: 3, ohVolX: 1.5, ohMinRise: 3, ohHoldDays: 0 };
BUILTIN.push({ id: 'overhead-default', name: '매물대 공백 돌파', kind: 'intraday', builtin: true, preset: OVERHEAD_PRESET, desc: '위쪽 개인 매물대(전일 종가~+50%)가 50억 이하로 가볍고(업종이 지주사·금융인 종목 제외, 개인 계좌수 10월 대비 100% 이하만) 20일 평균 거래대금 10억↑인 종목(금융·지주·우선주 제외)이, 장중 거래대금이 평균의 3배↑ · 등락률이 평소 변동폭의 1.5배(최소 3%)↑ · 전일 고가 돌파 · 체결강도 110↑이면 09:20부터 10분마다 포착해 가상 매수(종목당 100만원·하루 3종목) · 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림) · 손절 매수가 −5%. 289 백테스트는 표본·기간이 짧아 가상으로 검증' });
/* 2026-12-21 전략 F 를 오늘의 종목 "52주 신고가" 표 추종으로 변경(사용자 지정). 예전 장중 돌파·임박 규칙(newhigh.js, 331 백테스트)은 코드만 남김.
   오늘의 종목 추종 공통: 15:10 정규장 시장가 + 19:40 NXT(지정가) · 표 외 조건 없음 · 기본 매도계획(새 방식 +1R·중간·목표 25/25/50 + 러너, 단계마다 손절 올림) · 손절 −5% */
const TF_BASE = { selector: 'tf', capMinEok: 0, capMaxEok: 0, amtMinEok: 0, maTrend: false, smx: 'off', flowForeign: 'ignore', flowInst: 'ignore', flowProgram: 'ignore', altFlowOn: false, altAutoBuy: false, kwOn: false,
  selectAt: '15:10', noticeAfter: 0, approveWindow: 5, roundMin: 0, poolTop: 20, notifyTop: 20, sectorMax: 5, maxBuys: 20, maxTries: 1, retryUnfilled: false, perStockKrw: 1000000, approval: 'auto',
  buyType: 'market', stopPct: 5, rr: 3, minRr: 0, tpStyle: 'r', split: 5, runnerPct: 20, ratchet: true, trail: 2, flatOn: false, execMode: 'paper', tfEveOn: true, tfEveAt: '19:40' };
const NEWHIGH_PRESET = { ...TF_BASE, tfLists: 'nh' };
BUILTIN.push({ id: 'newhigh-default', name: '52주 신고가 돌파', kind: 'intraday', builtin: true, preset: NEWHIGH_PRESET, desc: '오늘의 종목 "52주 신고가" 표(오늘 52주 최고 종가 갱신 · 거래대금 상위 10)에 든 종목을 그대로 가상 매수 — 15:10 정규장 시장가, 19:40 표를 다시 보고 NXT 거래 종목만 최우선 매도호가 지정가(종목당 100만원 · 하루 최대 20종목 · 이 전략이 이미 보유한 종목은 겹쳐 사지 않음). 표 외 조건 없음. 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림) · 손절 매수가 −5%. 2026-12-21 오늘의 종목 추종으로 변경.' });
const LEADER_PRESET = { selector: 'leader', capMinEok: 0, capMaxEok: 0, amtMinEok: 100, openRiseMax: 8, maTrend: true, smx: 'off', flowForeign: 'req', flowInst: 'req', flowProgram: 'req', altFlowOn: false, kwOn: false,
  selectAt: '09:30', noticeAfter: 0, approveWindow: 5, roundMin: 30, roundEnd: '14:30', cttrMin: 110, poolTop: 5, notifyTop: 5, sectorMax: 2, maxBuys: 3, maxTries: 1, retryUnfilled: false, perStockKrw: 1000000, approval: 'auto',
  buyType: 'market', ...K_EXIT, minRr: 0, execMode: 'paper',
  ldTopN: 20, ldCttr: 110, ldMktFilter: true };
BUILTIN.push({ id: 'leader-default', name: '주도주 추세', kind: 'intraday', builtin: true, preset: LEADER_PRESET, desc: '오늘의 종목 세 목록(거래대금·상승률·무게/주식수 상위 20, 52주 신고가 종목은 전략 F 몫이라 제외)의 주도주를 09:30부터 30분마다 점검해, 시가 위·30분 전보다 오르고 체결강도 110↑이면 가상 매수(종목당 100만원·하루 3종목) · 시가 대비 +8% 넘게 오른 종목은 추격 안 함, 거래대금 100억↑·외국인·기관·프로그램 순매수 필수 · 전일 코스피가 20일 평균 아래면 쉼 · 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림) · 손절 매수가 −5%. 333 일봉 백테스트(상위 20·추적 매도)는 건당 +2%대라 가상으로 검증' });
/* 주도주 컵앤핸들(전략 H, 2026-12-05 · 337~340 일봉 백테스트): 15:10 한 번 점검 · 시장가 · 종목당 100만원 · 하루 3종목.
   손절 = 가짜하락 저점 −2%(최대 −15%, 절대 가격) · 익절 = +10% 도달 뒤 고점 대비 10% 내리면 전량(tp1=tp2 근처 1단계 + 트레일 10%) · 손절 올리기 없음 · 60거래일 시간 청산 */
const CUPH_PRESET = { selector: 'cuph', capMinEok: 0, capMaxEok: 0, amtMinEok: 100, maTrend: true, smx: 'off', flowForeign: 'ignore', flowInst: 'ignore', flowProgram: 'ignore', altFlowOn: false, kwOn: false,
  selectAt: '15:10', noticeAfter: 0, approveWindow: 5, roundMin: 0, poolTop: 5, notifyTop: 5, sectorMax: 2, maxBuys: 3, maxTries: 1, retryUnfilled: false, perStockKrw: 1000000, approval: 'auto',
  buyType: 'market', ...K_EXIT, minRr: 0, execMode: 'paper',
  chWMin: 3, chAmtEok: 1000, chBodyPct: 5, chAmtX: 2.5, chWin: 40, chDipPct: 8, chDipMax: 40, chW2: 0.3, chA2Eok: 300, chChasePct: 15, chStopCap: 15, chHoldDays: 60, chMrMin: 40 };
BUILTIN.push({ id: 'cuph-default', name: '주도주 컵앤핸들', kind: 'intraday', builtin: true, preset: CUPH_PRESET, desc: '시장의 관심이 폭발한 기준봉(무게/주식수 300%↑ · 거래대금 1,000억↑ · 20일 평균 2.5배↑ · 양봉 +5%↑)이 나온 뒤 세력이 가격을 눌러 개인을 털어내는 가짜하락(기준봉 종가 −8% 아래)을 거쳐, 40거래일 안에 다시 기준봉 종가를 넘으며 무게/주식수 30%↑·거래대금 300억↑가 붙는 날 15:10 에 가상 매수(종목당 100만원·하루 3종목) · 전날 시장 상태 점수 40점 미만이면 쉼 · 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림) · 손절 매수가 −5%. 337~340 일봉 백테스트(15:10 진입·점수 40↑): 36건 승률 50% 평균 +23% 손익비 4.9 — 큰 수익 몇 건이 성과를 끌고(상위 5건 제외 시 손익비 1.4) 하락장에는 손실이라 시장 점수로 쉰다.' });
/* 주도주 컵앤핸들 2(전략 I, 2026-12-05 · 342~343 백테스트): H 와 같은 구조에서 눌림을 더 깊게(−12%) · 기다리는 기간 60일 · 오늘 재돌파 기준 완화(무게 20%·200억) ·
   절반은 +20% 에 닿는 즉시 팔고(고정 익절) 나머지 절반은 +10% 뒤 고점 대비 10% 내리면 판다. H 는 그대로 두고 나란히 비교한다. */
const CUPH2_PRESET = { ...CUPH_PRESET, selector: 'cuph2',
  chWin: 60, chDipPct: 12, chW2: 0.2, chA2Eok: 200 };
BUILTIN.push({ id: 'cuph2-default', name: '주도주 컵앤핸들 2', kind: 'intraday', builtin: true, preset: CUPH2_PRESET, desc: '전략 H 보강판(가상 매매, H 와 나란히 비교). 기준봉(무게/주식수 300%↑ · 거래대금 1,000억↑ · 20일 평균 2.5배↑ · 양봉 +5%↑) 뒤 가짜하락을 기준봉 종가 −12% 아래로 더 깊게 요구하고, 60거래일 안에 기준봉 종가를 되찾으며 무게/주식수 20%↑·거래대금 200억↑가 붙는 날 15:10 에 가상 매수(종목당 100만원·하루 3종목) · 전날 시장 상태 점수 40점 미만이면 쉼 · 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림) · 손절 매수가 −5%. 342~343 일봉 백테스트(15:10 진입·점수 40↑, 33건): 승률 67% · 중앙값 +13% · 평균 +17% · 손익비 4.9 · 상위 5건 제외 손익비 2.4(H 는 1.3). 같은 데이터로 고른 조합이라 실제 성과는 더 낮을 수 있고, 표본이 33건뿐이라 가상 매매로 1~2달 확인이 필요합니다.' });
/* 인버스·사이드카(2026-11-26): 191·192·193 연구. 지수 ETF 를 시장가로(승인 자동·종목 1개 100만원). 익절 없이 정리 규칙으로만 나온다(A 60일선 회복 · B 15:15 · C 보유일) — 모두 꺼진 가상 전략 */
const INV_BASE = { selector: 'inverse', capMinEok: 0, capMaxEok: 0, amtMinEok: 0, maTrend: false, smx: 'off', flowForeign: 'ignore', flowInst: 'ignore', flowProgram: 'ignore', altFlowOn: false, kwOn: false,
  selectAt: '15:10', noticeAfter: 0, approveWindow: 5, roundMin: 0, poolTop: 1, notifyTop: 1, sectorMax: 1, maxBuys: 1, maxTries: 1, retryUnfilled: false, perStockKrw: 1000000, approval: 'auto',
  buyType: 'market', stopPct: 5, rr: 2, minRr: 0, tpStyle: 'fixed', tp1Pct: 8, tp2Pct: 12, tp1Share: 50, runnerPct: 30, ratchet: false, trail: 2, flatOn: false, execMode: 'paper', invMaDays: 60, invDropPct: 4, invHoldDays: 2 };
BUILTIN.push(
  { id: 'inverse-regime', name: '인버스 A(하락 국면 보유)', kind: 'intraday', builtin: true, off: true, preset: { ...INV_BASE, invMode: 'regime', invCode: '114800', stopPct: 7 }, desc: '코스피200(KODEX 200)이 60일선 아래인 하락 국면에서 15:10 에 KODEX 인버스(1X)를 가상 매수(100만원), 60일선 위로 올라오면 15:15 에 정리 · 손절 −7%(종가 마감) · 검증: 하락장 1X +28%, 상승장 −13%(국면 필터 필수)' },
  { id: 'inverse-flow', name: '인버스 B(외국인 동반 순매도)', kind: 'intraday', builtin: true, off: true, preset: { ...INV_BASE, invMode: 'flow', invCode: '252670', selectAt: '09:10', stopPct: 4, flatOn: true, flatAt: '15:15' }, desc: '어제 외국인이 코스피 현물과 코스피200 선물을 둘 다 순매도하면 09:10 에 KODEX 200선물인버스2X 를 가상 매수, 15:15 에 청산 · 손절 −4% · 검증: 상승장 24건 승률 62% 평균 +3.3%, 하락장 19건 본전(검증 중)' },
  { id: 'sidecar-rebound', name: '사이드카 C(매도 사이드카 반등)', kind: 'intraday', builtin: true, off: true, preset: { ...INV_BASE, invMode: 'sidecar', invCode: '122630', stopPct: 10 }, desc: '매도 사이드카(발동 기록 또는 KODEX 200 −4% 이하)가 난 날 15:10 에 KODEX 레버리지를 가상 매수, 이틀째 15:15 정리(하락 국면이면 다음날) · 손절 −10%(1X는 −5%) · 검증: 38건 이틀째 종가 레버리지 +4.3%, 하락장 9건은 약함' }
);
/* 전황(2026-12-21, 사용자 지정 규칙 · jh.js): 09:30~14:30 30분마다 점검 · 시장가 · 종목당 100만원 · 하루 3종목(가상).
   손절·익절 없음 — 15:15 현재가가 10일선 아래면 전량 매도. 엔진용 안전선(−30%, 종가 마감 기준)만 둔다.
   일봉 백테스트(2026-03~12, 재돌파 + 외국인 30억↑ + 상승): 342건 평균 +0.82% · 중앙값 −3.7% · 승률 25% · 이익 +21% / 손실 −6% · 4월(+12.7%) 편중 */
const JH_PRESET = { selector: 'jh', capMinEok: 0, capMaxEok: 0, amtMinEok: 50, maTrend: true, smx: 'off', flowForeign: 'req', flowInst: 'ignore', flowProgram: 'ignore', altFlowOn: false, kwOn: false,
  selectAt: '09:30', noticeAfter: 0, approveWindow: 5, roundMin: 30, roundEnd: '14:30', poolTop: 5, notifyTop: 5, sectorMax: 2, maxBuys: 3, maxTries: 1, retryUnfilled: false, perStockKrw: 1000000, approval: 'auto',
  buyType: 'market', ...K_EXIT, minRr: 0, execMode: 'paper',
  jhFrnEok: 30, jhReclaim: true, jhExitMa: 10 };
BUILTIN.push({ id: 'jh-default', name: '전황', kind: 'intraday', builtin: true, preset: JH_PRESET, desc: '60일선·120일선 위(정배열) 종목 중 전일 20일선 아래였던 종목이 오늘 20일선 위로 다시 올라서고, 외국인 장중 잠정 순매수 30억 이상 · 상승 중이면 09:30부터 30분마다 가상 매수(종목당 100만원·하루 3종목). 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림) · 손절 매수가 −5%. 일봉 백테스트(3~12월) 342건 평균 +0.82% · 승률 25% · 4월 편중 — 가상매매로 검증 중.' });
/* 거래대금 신기록(2026-12-21, 오늘의 종목 추종) — 맨 뒤에 둬서 기존 전략 글자가 밀리지 않게 */
BUILTIN.push({ id: 'tfamt-default', name: '거래대금 신기록', kind: 'intraday', builtin: true, preset: { ...TF_BASE, tfLists: 'amt', maTrend: true, tfUpOnly: true, amtMinEok: 100 }, desc: '오늘의 종목 "52주 최고거래대금"(오늘 거래대금이 직전 1년 최고) · "20영업일 최고거래대금 돌파"(직전 20영업일 최고 초과) 표(각 거래대금 상위 15)에 든 종목 중 정배열(현재가 > 60일선 > 120일선)이고 당일 상승 중이며 거래대금이 100억 이상인 종목만 가상 매수 — 15:10 정규장 시장가, 19:40 표를 다시 보고 NXT 거래 종목만 최우선 매도호가 지정가(종목당 100만원 · 하루 최대 20종목 · 이미 보유한 종목은 겹쳐 사지 않음). 정배열·당일 상승·거래대금 조건은 2026-12-23 추가. 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림) · 손절 매수가 −5%.' });
/* 당일 주도주(2026-12-22, wl.js) — 맨 뒤에 둬서 기존 전략 글자가 밀리지 않게 */
const WL_PRESET = { selector: 'wl', capMinEok: 0, capMaxEok: 0 /* 2026-12-23 bj: 시총 3조 상한 해제 */, amtMinEok: 50, maTrend: false, smx: 'off', flowForeign: 'ignore', flowInst: 'ignore', flowProgram: 'ignore', altFlowOn: false, altAutoBuy: false, kwOn: false,
  selectAt: '15:10', noticeAfter: 0, approveWindow: 5, roundMin: 0, poolTop: 5, notifyTop: 5, sectorMax: 5, maxBuys: 5, maxTries: 1, retryUnfilled: false, perStockKrw: 1000000, approval: 'auto',
  buyType: 'market', ...K_EXIT, minRr: 0, execMode: 'paper',
  wlSecTop: 5, wlTopN: 10, wlChgMax: 28, wlMktMa: 20, wlMaxHold: 15, wlExitMa: 10, wlStopPct: 10, wlHoldDays: 20 };
BUILTIN.push({ id: 'wl-default', name: '당일 주도주', kind: 'intraday', builtin: true, preset: WL_PRESET, desc: '전체 종목 평균이 20일선 위인 날만, 15:10에 무게/주식수(등락률 × 거래량 ÷ 상장주식수) 상위 10종목 중 20일 동안 가장 강한 업종 1~5위에 드는 종목만 무게 큰 순으로 최대 5종목을 시장가로 가상 매수(종목당 100만원 · 동시 보유 최대 15종목). 시가총액 제한 없음 · 거래대금 50억 미만 · 오늘 +28% 이상은 제외하고, 다른 전략이 보유 중이거나 오늘의 종목 추종 전략이 살 종목은 건너뛰고 다음 순위를 삼. 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림) · 손절 매수가 −5%. 일봉 백테스트(비용 뺀 한 건 평균): 2025-12~2026-06 +3.0% · 2026-07~12 +3.5%, 승률 39%, 계좌 모의 최대 하락 −30%.' });
/* 주도주 상황판(2026-12-22, lead-board.js) — 맨 뒤에 둬서 기존 전략 글자가 밀리지 않게. 맨 뒤라 15:10 에 다른 전략들이 산 다음에 돌아 겹치는 종목이 걸러짐 */
BUILTIN.push({ id: 'lb-default', name: '주도주 상황판', kind: 'intraday', builtin: true, preset: { ...WL_PRESET, selector: 'lb', capMaxEok: 0, amtMinEok: 0, perStockKrw: 1000000, sectorMax: 5, wlMaxHold: 5, wlStopPct: 8 }, desc: '주도주 상황판 페이지와 같은 규칙. 추적 종목 평균이 20일선 위인 날만, 20일 동안 시장보다 많이 오른 1~3위 묶음(내 테마 5종목 이상 우선, 나머지는 기존 업종)에서 20일 상승 1~3위이고 하루 평균 거래대금이 100억 이상인 종목을 15:10에 시장가로 가상 매수(종목당 100만원 · 묶음당 2종목 · 모두 5종목까지 보유). 다른 전략이 보유한 종목은 건너뛰고 다음 순위를 삼. 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림) · 손절 매수가 −5%. 일봉 모의 계산(담는 순서를 바꾼 150회의 중간값): 2025-12~2026-06 +99% · 2026-07~12 +25%, 최대 손실폭 −35%.' });
/* 외국인 매집 바스켓(2026-12-23, fb.js) — 국면 전략 페이지 ④를 그대로 옮긴 것 */
BUILTIN.push({ id: 'fb-default', name: '외국인 매집 바스켓', kind: 'intraday', builtin: true, preset: { ...WL_PRESET, selector: 'fb', capMaxEok: 0, amtMinEok: 0, perStockKrw: 300000, poolTop: 20, notifyTop: 20, maxBuys: 20, fbN: 15, fbEvery: 5, fbHedge: true }, desc: '시총 2조 이하이고 하루 평균 거래대금이 30억 이상인 종목 중, 외국인이 최근 20거래일 동안 시총에 비해 가장 많이 산 15종목을 똑같이 30만원씩 가상 매수. 5거래일마다 15:10에 새로 든 종목을 삼(한 번에 6종목 안팎). 15:15 편출 매도는 기존 보유분만. 주문 실패 등으로 15종목이 안 되면 다음 거래일에 모자란 만큼만 채움. 코스피200이 60일선 아래인 동안은 KODEX 인버스를 바스켓과 같은 금액으로 함께 보유(최대 투입 약 900만원). 다른 전략이 보유한 종목은 건너뛰고 다음 순위를 삼. 매도는 기본 계획(+1R·중간·목표 25/25/50 + 러너 트레일링) · 손절 매수가 −5%. 모의 계산(비용 포함, 최대 투입액 대비): 2025-09~2026-07 +42%(최대 하락 −20%) · 2026-08~11/9 +17%(−8%) · 11/10~12/23 +7.5%(−3%). 같은 방식으로 아무 종목이나 골랐을 때보다 좋았지만 우연일 가능성이 남아 있어 가상매매로 확인 중.' });
/* R/S Flip 저항의 지지 전환 추종(2026-12-30, rsflip.js) — 맨 뒤에 둬서 기존 전략 글자가 밀리지 않게(고정 글자 R).
   오늘의 종목 "R/S Flip" 표(웹 #tdTopBody12)와 같은 계산: 풀(시총 1,000억↑ · 오늘 거래대금 10억↑)에서 rs_flip 인 종목을 flip_pct 내림차순 상위 15.
   F(52주 신고가)처럼 표에 든 종목을 그대로 매수 — 15:10 정규장 시장가 + 19:40 NXT(지정가), 종목당 100만원 · 하루 최대 15종목 · 표에 없던 추가 조건은 모두 꺼짐 */
const RSFLIP_PRESET = { ...TF_BASE, selector: 'rsflip', poolTop: 15, notifyTop: 15, maxBuys: 15, ...K_EXIT, minRr: 0 };
BUILTIN.push({ id: 'rsflip-default', name: 'R/S Flip 저항의 지지 전환', kind: 'intraday', builtin: true, preset: RSFLIP_PRESET, desc: '오늘의 종목 "R/S Flip" 표(저항의 지지 전환 · 상위 15)에 든 종목을 그대로 가상 매수 — 15:10 정규장 시장가, 19:40 표를 다시 보고 NXT 거래 종목만 최우선 매도호가 지정가(종목당 100만원 · 하루 최대 15종목 · 이 전략이 이미 보유한 종목은 겹쳐 사지 않음). 20거래일 안에 그 앞 60거래일 최고 종가(저항선)를 돌파한 뒤 0.97~1.03배까지 눌렸다가 오늘 종가가 저항선 위로 올라선 종목(시총 1,000억↑ · 오늘 거래대금 10억↑)만. 매도는 K 기준(손절 −5% · +1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림).' });
/* RS20 상위 추종(2026-12-30, rs20.js) — 맨 뒤에 둬서 기존 전략 글자가 밀리지 않게(고정 글자 S).
   오늘의 종목 "RS20 상위" 표(웹 #tdTopBody13)와 같은 계산: 유동성 풀(시총 1,000억↑ · 오늘 거래대금 10억↑)에서 rs20_pctl 내림차순 상위 10.
   15:10 정규장 시장가 + 19:40 NXT(지정가), 종목당 100만원 · 하루 최대 10종목 · 표에 없던 추가 조건은 모두 꺼짐 · 매도는 K 기준 */
const RS20_PRESET = { ...TF_BASE, selector: 'rs20', poolTop: 10, notifyTop: 10, maxBuys: 10, ...K_EXIT, minRr: 0 };
BUILTIN.push({ id: 'rs20-default', name: 'RS20 상위 추종', kind: 'intraday', builtin: true, preset: RS20_PRESET, desc: '오늘의 종목 "RS20 상위" 표(시장 대비 20일 상대강도 상위 · 상위 10)에 든 종목을 그대로 가상 매수 — 15:10 정규장 시장가, 19:40 표를 다시 보고 NXT 거래 종목만 최우선 매도호가 지정가(종목당 100만원 · 하루 최대 10종목 · 이 전략이 이미 보유한 종목은 겹쳐 사지 않음). 20거래일 수익률에서 그날 유니버스 평균 20일 수익률을 뺀 값(시장 대비 %p)을 전체 종목 백분위로 환산해 상위인 종목(전일 시총 1,000억↑ · 오늘 거래대금 10억↑)만. 표 외 조건 없음. 매도는 K 기준(손절 −5% · +1R·중간·목표 25/25/50 + 러너 트레일링, 단계마다 손절 올림).' });
const builtinRow = b => ({ ...b, enabled: !b.off, archived: false, version: 1, params: b.preset ? (validate(b.kind, b.preset).val || defaults(b.kind)) : defaults(b.kind), updated_at: null });

/* 저장소: auto_strategies · auto_strategy_versions. 30초 캐시, 테이블이 없으면 기본 전략으로 동작 */
function createStore({ sbGet, sbWrite, now = Date.now, cacheMs = 30000, fullMs = 600000 }) {
  const RENAMED = { 'pullback-default': { name: (BUILTIN.find(b => b.id === 'pullback-default') || {}).name, old: ['눌림목(무게 신고 막대 평균가 재터치)', '눌림목(무게 1·2위일 가격 회복)', '눌림목(무게 1·2위일 평균가 회복)'] } };
  let cache = null, at = 0, missing = false;
  /* 2026-12-17 Supabase 전송량 절감: 30초마다 전략 전체(약 21KB)를 다시 받던 것을, 먼저 바뀜 표시(id·버전·수정 시각·켜짐·보관, 약 1KB)만 보고
     같으면 받아 둔 것을 그대로 씀. 조금이라도 다르거나, 표시 확인이 실패하거나, 전체를 받은 지 fullMs(10분)가 지났으면 예전처럼 전체를 받음.
     list(true)(저장 직후·화면의 전략 목록)는 항상 전체를 받음 */
  const CHECK_PATH = 'auto_strategies?select=id,version,updated_at,enabled,archived&order=created_at.asc&limit=100';
  const sigOf = rows => JSON.stringify((rows || []).map(r => [r.id, r.version, r.updated_at, !!r.enabled, !!r.archived]).sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0)));
  let rawSig = null, fullAt = 0;
  /* 원본 연결 컬럼(source)은 DB 설정(dryrun_ledger) 전에는 없을 수 있음 → 빼고 저장(원본 연결만 기록되지 않음) */
  const SRC = require('./opt-col').createOptCol('source', { onMissing: () => console.warn('[전략] auto_strategies.source 컬럼 없음 — 원본 연결 없이 저장([수시] DB 테이블·뷰 생성 → dryrun_ledger)') });
  let chain = Promise.resolve();
  const lock = fn => { const p = chain.then(fn, fn); chain = p.catch(() => {}); return p; };
  const norm = r => {
    let pr = r.params || {};
    // 2026-11-16: 예전 기본 시각(19:05 선정·19:45 마감)을 그대로 쓰던 종가 전략은 새 흐름(18:00 관찰 → 19:30 최종 선정·19:50 마감)으로 옮김
    if (r.kind === 'closing' && pr.closeBuyWatchMin === undefined && pr.closeBuyAt === '19:05' && pr.closeBuyEnd === '19:45') pr = { ...pr, closeBuyAt: '19:30', closeBuyEnd: '19:50' };
    // 2026-11-16: 예전 기본 판정 시각(15:00/답 20분 · 19:00/답 40분)을 쓰던 종가 전략은 새 기본(14:45→15:00 · 18:30→19:00)으로 옮김
    if (r.kind === 'closing') {
      if (pr.judgeAt === '15:00' && +pr.replyMin === 20) pr = { ...pr, judgeAt: '14:45', replyMin: 15 };
      if (pr.nxtJudgeAt === '19:00' && +pr.nxtReplyMin === 40) pr = { ...pr, nxtJudgeAt: '18:30', nxtReplyMin: 30 };
    }
    // 2026-11-26: 수급 돌파 장중 기본 전략은 실시간 종목과 같은 기준(종가>120일선 · 스마트머니 3개월)으로 한 번 옮김 — 이후 저장하면 maAbove120 가 기록돼 편집값 유지
    if (r.id === 'intraday-default' && pr.maAbove120 === undefined) pr = { ...pr, maAbove120: true, maTrend: false, smxWin: '63' };
    // 2026-11-26: 장초 상승 포착은 손절·익절 매도 계획만으로 거래 — 예전 기본(15:14 당일 청산)을 쓰던 저장본은 한 번 끔(다시 켜려면 청산 시각을 15:14 이외로 저장)
    if (pr.selector === 'ignite' && pr.flatOn === true && pr.flatAt === '15:14') pr = { ...pr, flatOn: false };
    // 2026-11-27: 장초 상승 포착 거래대금 하한을 오전 50억·12시 이후 100억으로 — 예전 기본값(30억) 그대로인 저장본만 50억으로 올림(직접 바꾼 값은 유지)
    if (pr.selector === 'ignite' && +pr.amtMinEok === 30) pr = { ...pr, amtMinEok: 50 };
    // 2026-12-04: 모든 종목 전략 공통 거래대금 하한 100억 — 예전 기본(0·50억)인 저장본을 100억으로 올림(인버스 ETF 제외). 장초 상승 포착의 오후 하한(amtMinEokPm)도 100억 이상으로
    if (['ignite', 'pullback', 'overhead', 'flow', 'cuph', 'cuph2'].includes(pr.selector) && !(+pr.amtMinEok >= 100)) pr = { ...pr, amtMinEok: 100 };
    // 2026-12-04: 52주 신고가 돌파·주도주 추세 — 수급(외국인·기관·프로그램 순매수)·거래대금 100억·시가 대비 +8% 상한을 추가. 아직 수급을 안 쓰던 저장본만 한 번 올림(직접 바꾼 값은 유지)
    if ((pr.selector === 'newhigh' || pr.selector === 'leader') && pr.flowForeign === 'ignore' && pr.flowInst === 'ignore' && pr.flowProgram === 'ignore' && !(+pr.amtMinEok > 0)) pr = { ...pr, flowForeign: 'req', flowInst: 'req', flowProgram: 'req', amtMinEok: 100, openRiseMax: 8 };
    // 2026-12-29: 인버스·종가베팅을 뺀 모든 일반 전략의 매도 파라미터를 K(거래대금 신기록) 기준으로 통일 — 저장된 예전 값도 불러올 때 K 기준으로 맞춤
    if (isGeneral(r.kind, pr)) pr = applyK(r.kind, pr);
    const v = validate(r.kind, pr);
    // 2026-11-26: 가상매매(execMode paper) 전략은 승인 과정은 그대로 두되 항상 알림 직후 자동 승인 — 승인 대기·누락으로 체결이 안 돼 성과를 못 보는 일을 막음(실전·드라이런은 설정 그대로)
    if (v.val && sideOfParams(v.val) === 'paper') { if ('approval' in v.val) v.val.approval = 'auto'; if ('closeBuyApproval' in v.val) v.val.closeBuyApproval = 'auto'; }
    // 2026-11-26 임시: 가상매매의 수급 돌파(flow) 장중 전략은 지정가가 안 사져 성과를 못 보므로 시장가로 매수(되돌리려면 이 줄만 지우면 됨 · 실전·드라이런은 그대로)
    if (v.val && r.kind === 'intraday' && sideOfParams(v.val) === 'paper' && v.val.selector === 'flow' && process.env.KEEP_FLOW_LIMIT !== '1') v.val.buyType = 'market';   // KEEP_FLOW_LIMIT=1 은 지정가 매수 로직을 검증하는 테스트용
    // 기본 전략의 예전 이름(저장된 행이 옛 이름 그대로면)을 새 이름으로 — 사용자가 직접 바꾼 이름은 건드리지 않음
    const rn = RENAMED[r.id]; if (rn && rn.old.includes(r.name)) r = { ...r, name: rn.name };
    const needCopy = r.kind === 'closing' && (r.params || {}).capMinEok === undefined;   // 독립 전 종가 전략(장중 조건을 아직 복사하지 않음)
    return { id: r.id, name: r.name, kind: r.kind, desc: r.desc || '', enabled: !!r.enabled, archived: !!r.archived, builtin: !!r.builtin, version: +r.version || 1,
      params: v.val || defaults(r.kind), invalid: v.errs ? v.errs.map(e => e.msg) : null, updatedAt: r.updated_at || null, source: r.source || null, ...(needCopy ? { needCopy: true } : {}) };
  };
  async function list(fresh) {
    if (!fresh && cache && now() - at < cacheMs) return cache;
    if (!fresh && cache && !missing && rawSig !== null && now() - fullAt < fullMs) {
      let same = false;
      try { same = sigOf(await sbGet(CHECK_PATH)) === rawSig; } catch (_) { same = false; }   // 확인 실패 → 아래에서 전체를 받음(그것도 실패하면 예전처럼 받아 둔 것)
      if (same) { at = now(); return cache; }
    }
    let rows;
    try { rows = await sbGet('auto_strategies?select=*&order=created_at.asc&limit=100'); missing = false; rawSig = sigOf(rows); fullAt = now(); }
    catch (e) {
      if (/404|PGRST205|does not exist/.test(String(e && e.message))) { missing = true; rows = []; }
      else if (cache) return cache; else throw e;
    }
    const out = rows.map(norm);
    for (const b of BUILTIN) if (!out.some(r => r.id === b.id)) out.push(norm(builtinRow(b)));   // 기본 전략은 항상 있음
    const src = out.find(r => r.id === 'intraday-default');
    for (const r of out) if (r.needCopy) r.params = closingFromIntraday(r.params, src && src.params);   // 저장 전에도 독립 조건으로 동작(저장은 migrate 가 한 번)
    cache = out; at = now();
    return out;
  }
  /* 유형별로 지금 쓰는 전략(A단계: 켜진 것 중 첫 번째, 없으면 기본 전략을 '꺼짐'으로) */
  async function active(kind) {
    const L = (await list()).filter(r => r.kind === kind && !r.archived);
    return L.find(r => r.enabled) || { ...(L.find(r => r.builtin) || norm(builtinRow(BUILTIN.find(b => b.kind === kind)))), enabled: false };
  }
  async function pair() { const [I, C] = await Promise.all([active('intraday'), active('closing')]); return { I, C, T: timesOf(I.params, C.params) }; }
  /* 켜진 장중 전략 전부(쪽마다 최대 3, 만든 순서) + 종가 전략 하나. 각 장중 전략의 시각 T 와 글자(A~F, 만든 순서) */
  async function actives() {
    const L = await list(), C = await active('closing'), n = { paper: 0, real: 0 }, lt = lettersOf(L);
    const Is = L.filter(r => r.kind === 'intraday' && r.enabled && !r.archived).filter(r => ++n[sideOfParams(r.params)] <= MAX_ACTIVE.intraday)
      .map(I => ({ ...I, letter: lt[I.id], T: timesOf(I.params, C.params) }));
    return { Is, C };
  }
  async function byId(id) {
    const L = await list(), r = L.find(x => x.id === id);
    return r || null;
  }
  /* 저장: patch = { params?(일부만 와도 됨), enabled?, name?, desc? } → 버전 +1 */
  function save(id, patch, who, opts = {}) {
    return lock(async () => {
      if (missing) await list(true);
      if (missing) return { ok: false, status: 503, error: '전략 테이블이 아직 없습니다. DB 설정에서 auto_strategy 를 실행하세요' };
      const cur = (await list(true)).find(r => r.id === id);
      if (!cur) return { ok: false, status: 404, error: '전략을 찾을 수 없습니다' };
      if (opts.onlyIfNeedCopy && !cur.needCopy) return { ok: true, strategy: cur, changed: [], unchanged: true };   // 다른 쪽에서 이미 독립 저장함
      const p = patch || {}, next = { ...cur };
      delete next.needCopy;
      if (p.params !== undefined) {
        const v = validate(cur.kind, p.params, cur.params);
        if (v.errs) return { ok: false, status: 400, error: v.errs.map(e => e.msg).join(' / '), errs: v.errs };
        next.params = applyK(cur.kind, v.val);   // 일반 전략은 매도 파라미터를 K 기준으로 고정해 저장
      }
      /* 섞임 방지(2026-11-19): 장중 전략은 쪽(가상 ↔ 실전매매)을 옮기지 않음. 가상 → 실전은 「실전에 적용」(새 복제본, allowSide)으로만,
         실전매매 안에서는 드라이런 ↔ 실전만. 보유·이월·일지가 장부별이라 쪽을 옮기면 기록이 다른 장부와 섞임 */
      if (cur.kind === 'intraday' && !opts.allowSide && sideOfParams(next.params) !== sideOfParams(cur.params)) {
        return { ok: false, status: 409, error: sideOfParams(cur.params) === 'paper' ? '가상매매 전략은 드라이런·실전으로 바꿀 수 없어요. 「실전에 적용」으로 실전매매에 복제하세요' : '실전매매 전략은 가상으로 바꿀 수 없어요(드라이런 ↔ 실전만). 가상으로 시험하려면 가상매매의 원본을 쓰세요' };
      }
      if (p.enabled !== undefined) { if (typeof p.enabled !== 'boolean') return { ok: false, status: 400, error: 'enabled 값이 올바르지 않습니다' }; next.enabled = p.enabled; }
      if (next.archived) return { ok: false, status: 400, error: '보관된 전략은 고칠 수 없습니다' };
      let others = [];
      const sideChange = cur.kind === 'intraday' && next.enabled && cur.enabled && sideOfParams(next.params) !== sideOfParams(cur.params);   // 켜진 채 쪽을 옮김(가상 → 드라이런 등)
      if ((next.enabled && !cur.enabled) || sideChange) {
        const on = (await list()).filter(r => r.kind === cur.kind && r.enabled && !r.archived && r.id !== cur.id && (cur.kind !== 'intraday' || sideOfParams(r.params) === sideOfParams(next.params)));
        if (cur.kind === 'intraday' && on.length >= MAX_ACTIVE.intraday) return { ok: false, status: 400, error: `${sideOfParams(next.params) === 'real' ? '실전매매' : '가상매매'} 장중 전략은 최대 ${MAX_ACTIVE.intraday}개까지 켤 수 있습니다. 다른 전략을 먼저 끄세요` };
        if (cur.kind === 'closing') others = on;   // 종가베팅은 하나만: 다른 종가 전략은 끔
      }
      if (p.name !== undefined) { const n = String(p.name).trim(); if (!n || n.length > 30) return { ok: false, status: 400, error: '이름은 1~30자' }; next.name = n; }
      if (p.desc !== undefined) next.desc = String(p.desc).slice(0, 200);
      const changed = diff(cur.kind, cur.params, next.params);
      const meta = ['enabled', 'name', 'desc'].filter(k => next[k] !== cur[k]).map(k => ({ key: k, label: { enabled: '켜기/끄기', name: '이름', desc: '설명' }[k], from: String(cur[k]), to: String(next[k]) }));
      if (!changed.length && !meta.length && !opts.force) return { ok: true, strategy: cur, changed: [], unchanged: true };
      next.version = cur.version + 1;
      const ts = new Date(now()).toISOString();
      await SRC.write(sbWrite, 'auto_strategies?on_conflict=id', 'POST', [{ id: next.id, name: next.name, kind: next.kind, desc: next.desc, enabled: next.enabled, archived: next.archived, builtin: next.builtin, version: next.version, params: next.params, updated_at: ts, ...(next.source ? { source: next.source } : {}) }]);
      await sbWrite('auto_strategy_versions', 'POST', [{ strategy_id: next.id, version: next.version, params: next.params, changed: [...changed, ...meta, ...(opts.note ? [opts.note] : [])], who: who || null, at: ts }]);
      for (const o of others) await writeRow({ ...o, enabled: false, version: o.version + 1 }, [{ key: 'enabled', label: '켜기/끄기', from: 'true', to: 'false' }, { key: 'auto', label: '사유', from: '', to: `${next.name} 켜짐(종가베팅은 하나만)` }], who, ts);
      cache = null;
      return { ok: true, strategy: { ...next, updatedAt: ts }, changed: [...changed, ...meta], turnedOff: others.map(o => o.name) };
    });
  }
  async function writeRow(r, changed, who, ts) {
    await SRC.write(sbWrite, 'auto_strategies?on_conflict=id', 'POST', [{ id: r.id, name: r.name, kind: r.kind, desc: r.desc || '', enabled: !!r.enabled, archived: !!r.archived, builtin: !!r.builtin, version: r.version, params: r.params, updated_at: ts, ...(r.source ? { source: r.source } : {}) }]);
    await sbWrite('auto_strategy_versions', 'POST', [{ strategy_id: r.id, version: r.version, params: r.params, changed, who: who || null, at: ts }]);
  }
  /* 새 전략: 기본값 또는 기존 전략 복제. 꺼진 상태로 만든다. linkSource = 복제 원본을 source 로 기억("실전에 적용") */
  function create({ kind, name, desc, from, linkSource } = {}, who) {
    return lock(async () => {
      await list(true);
      if (missing) return { ok: false, status: 503, error: '전략 테이블이 아직 없습니다' };
      const L = await list(true), src = from ? L.find(r => r.id === from) : null;
      if (from && !src) return { ok: false, status: 404, error: '복제할 전략을 찾을 수 없습니다' };
      const k = src ? src.kind : kind;
      if (!SCHEMA[k]) return { ok: false, status: 400, error: '전략 유형이 올바르지 않습니다' };
      const n = String(name || (src ? src.name + ' 복사본' : KINDS[k] + ' 새 전략')).trim().slice(0, 30);
      if (!n) return { ok: false, status: 400, error: '이름을 입력하세요' };
      if (L.filter(r => !r.archived).length >= 24) return { ok: false, status: 400, error: '전략은 최대 24개까지 만들 수 있습니다(보관 제외)' };
      const id = `${k}-${now().toString(36)}`, ts = new Date(now()).toISOString();
      const row = { id, name: n, kind: k, desc: String(desc != null ? desc : (src ? src.desc : '')).slice(0, 200), enabled: false, archived: false, builtin: false, version: 1, params: src ? JSON.parse(JSON.stringify(src.params)) : defaults(k), ...(src && linkSource ? { source: src.id } : {}) };
      await writeRow(row, [{ key: 'init', label: '처음 만듦', from: '', to: src ? `${linkSource ? '실전에 적용' : '복제'}: ${src.name} v${src.version}` : '기본값' }], who, ts);
      cache = null;
      return { ok: true, strategy: { ...row, updatedAt: ts } };
    });
  }
  /* 보관(삭제): 기본 전략·켜진 전략은 안 됨. 기록은 남는다 */
  function archive(id, who) {
    return lock(async () => {
      const cur = (await list(true)).find(r => r.id === id);
      if (!cur) return { ok: false, status: 404, error: '전략을 찾을 수 없습니다' };
      if (cur.builtin) return { ok: false, status: 400, error: '기본 전략은 삭제할 수 없습니다. 끄기만 할 수 있어요' };
      if (cur.enabled) return { ok: false, status: 400, error: '켜진 전략은 삭제할 수 없습니다. 먼저 끄세요' };
      if (cur.archived) return { ok: true, unchanged: true };
      const ts = new Date(now()).toISOString();
      await writeRow({ ...cur, archived: true, version: cur.version + 1 }, [{ key: 'archived', label: '삭제(보관)', from: '', to: '보관함' }], who, ts);
      cache = null;
      return { ok: true };
    });
  }
  /* 종가 전략 독립(2026-11-19): 장중 조건을 아직 복사하지 않은 종가 전략을 한 번 저장(복사한 값·새 설명). 같은 입력이면 두 번 쓰지 않음 */
  async function migrateClosing(who = 'system') {
    if (missing) return { ok: true, n: 0 };
    const L = await list(true), out = [];
    for (const r of L.filter(x => x.kind === 'closing' && x.needCopy && !x.archived)) {
      const patch = { params: r.params, ...(CLOSE_DESC_OLD.test(r.desc || '') ? { desc: CLOSE_DESC } : {}) };
      const s = await save(r.id, patch, who, { force: true, onlyIfNeedCopy: true, note: { key: 'split', label: '종가베팅 독립', from: '장중 전략 조건을 함께 씀', to: '장중 기본 전략 조건을 복사해 따로 가짐(실행 모드 가상)' } });
      out.push({ id: r.id, ok: !!(s && s.ok), error: s && s.error });
    }
    return { ok: out.every(x => x.ok), n: out.length, out };
  }
  async function versions(id) {
    if (missing) return [];
    return sbGet(`auto_strategy_versions?select=version,changed,who,at&strategy_id=eq.${encodeURIComponent(id)}&order=version.desc&limit=50`).catch(() => []);
  }
  return { list, active, pair, actives, byId, save, create, archive, versions, migrateClosing, isMissing: () => missing, invalidate: () => { cache = null; }, sourceOk: () => SRC.has };
}

/* 화면용 스키마(JSON 그대로 보냄) */
const publicSchema = () => ({ kinds: KINDS, fields: SCHEMA, maxActive: MAX_ACTIVE });

const CLOSE_LETTER = 'N';   // 종가베팅 전략 글자(텔레그램 /매수 N1 · /정리 N1) — 장중 A~F 와 겹치지 않게
module.exports = { dryProgress, SCHEMA, KINDS, ENUM, BUILTIN, MAX_ACTIVE, LETTERS, lettersOf, CLOSE_LETTER, CLOSE_COPY, closingFromIntraday, sideOfParams, defaults, validate, diff, timesOf, tmin, hhmm, createStore, publicSchema, K_EXIT, isGeneral };
