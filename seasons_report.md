# 시장 사계 수집 — weekly (시험: DB 쓰지 않음) · 2027-01-02 16:44 KST

- 기준금리: 한국은행 페이지 62건, 코드 목록과 62/62건 같음, 새 결정 없음
- 국고채 10년(네이버): 일별 120개 → 주 26개 (2026-07-06~2026-12-28)
  · 주간 표 26행 2026-07-06~2026-12-28, 금리 빈 주 0개 · 최근 2026-12-28 10년 3.665% 기준 3.25%
  (받기 실패 https://fred.stlouisfed.org/graph/fredgraph.csv: HTTPSConnectionPool(host='fred.stlouisfed.org', port=443): Read timed out. (read)
  (받기 실패 https://fred.stlouisfed.org/data/XTEXVA01KRM667S.txt: HTTPSConnectionPool(host='fred.stlouisfed.org', port=443): Read timed out. (read)
  (수출: FRED를 못 읽어 저장 목록만 사용 — 최근 달 2026-09)
- 수출(백만 달러, 계절조정): 273행 2004-01-01~2026-09-01 · 최근 2026-09 116,780 (전년 같은 달 대비 +84.7%)
- 거래대금(KIS 지수 일봉): 코스피 19일, 코스닥 19일 (2026-12-03~2026-12-30)
  · 2026-12 일평균: 거래대금 코스피 15.3조 + 코스닥 7.9조 · 예탁금 0.0조 · 신용 0.0조

시험 실행이라 DB에는 아무것도 쓰지 않았습니다. 받은 값은 out/*.csv(Actions 산출물)에 있습니다.
