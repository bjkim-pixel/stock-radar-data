# 05_compute.py 스냅샷 회귀 테스트

`05_compute.py` 는 지표 계산을 `05_metrics.sql`(3 STEP: market_daily → sector_daily →
daily_metrics)에 맡기고, 이 SQL을 `load_steps()`·`escape_percent()` 로 다듬어 실행하는
러너입니다. 이 테스트 폴더의 스냅샷 테스트는 **러너 + SQL 계산식을 실제로 실행**해서
결과를 골든 JSON(`fixtures/compute_snapshot.json`)과 비교합니다.

## 최초 준비 (한 번만)

```bash
cd tests && npm ci        # PGlite(PostgreSQL WASM, 테스트 전용) 설치 — node_modules는 커밋하지 않음
```

## 실행

```bash
# 저장소 루트(_sr/)에서
python3 -m unittest discover -s tests -v
python3 -m unittest tests.test_compute_snapshot -v
```

- 외부 DB·Supabase·네트워크 호출 없음. 합성 픽스처(`fixtures/compute_fixture.py`)는
  난수 없이 결정적이므로 같은 입력이면 항상 같은 결과가 나옵니다.
- 숫자는 `abs_tol=1e-6`, `rel_tol=1e-9` 로 비교합니다. 어긋나면
  테이블 · 날짜/종목(키) · 컬럼 · 기대값 · 실제값 · 차이(actual − expected) 표를 출력합니다.
- PGlite는 `05_metrics.sql` 의 새 문법이 WASM PostgreSQL에서 지원되지 않으면 실패합니다
  (그 자체로 호환성 회귀 신호).

## 스냅샷 갱신 (의도한 계산 변경일 때만)

```bash
# 저장소 루트에서
UPDATE_SNAPSHOTS=1 python3 -m unittest tests.test_compute_snapshot -v
# 다른 경로에 쓰려면
SNAPSHOT_PATH=/tmp/snap.json UPDATE_SNAPSHOTS=1 python3 -m unittest tests.test_compute_snapshot -v
```

`UPDATE_SNAPSHOTS=1` 을 주면 골든 파일(`tests/fixtures/compute_snapshot.json`)을 현재
계산 결과로 덮어씁니다. PR 본문에 **왜** 값이 바뀌는지(예: 반올림 규칙 변경) 적어 주세요.

## 무엇을 커버하나

- `05_compute.py` 러너: 날짜 인자/보관 하한(2026-01-01)/`lookback`/`cand_delete_floor`,
  `escape_percent`(SQL 속 `%` → `%%`), `load_steps` 3단계 분리.
- `market_daily`: 거래대금·수급 합계, 시장 레짐 RISK_ON/NEUTRAL/RISK_OFF.
- `sector_daily`: 업종 평균 등락률·RS20/RS5·순위·5위 연속일, 3종목 미만 업종 제외,
  `sector_override` 반영.
- `daily_metrics`: MA5/10/20/60/120, 거래대금·거래량 20일 평균/비율, 90일 누적,
  250일 신고가·52주 라벨, 전일까지 거래량 비율(`vol_ratio20_prev`)·`is_new_high_all`,
  외국인/기관/스마트 수급 누적(5·20일)과 직전 5일, 5일 선형회귀 기울기,
  연속 동반매수/매도, `flow_lead`·`inst_lead_field`, `weight_rank`/`cap_rank`/`pick_score`,
  개별 RS20/RS5·백분위, 위쪽 매물대(`above_high_supply_eok`), v4 조건별 통과 집계.
- 회귀 민감도: `amt_ratio20` 반올림을 일부러 틀어뜨린 SQL을 실행해 diff 표가
  날짜/종목/컬럼/차이를 잡아내는지 단위 테스트로 확인.

## 주의

- `tests/fixtures/minimal_schema.sql` 은 운영 스키마에서 `05_metrics.sql` 이 읽고 쓰는
  부분만 옮긴 것입니다. 운영 테이블에 새 컬럼/제약이 생기면 이 파일과 스냅샷 쿼리도
  함께 맞춰 주세요(그래야 `05_metrics.sql` 변경을 놓치지 않습니다).
- `tests/node_modules/` 는 `.gitignore` 에 있어 커밋되지 않습니다.
