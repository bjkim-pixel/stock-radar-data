# archive/ — 보관(2026-12-11)

지우지 않고 옮겨만 둔 것들입니다. 자동 작업(워크플로)·릴레이 서버·화면 어디에서도 부르지 않는 1회성 점검·실험 스크립트 227개입니다.
최근 3일 안에 손댄 스크립트(367~409번)는 아직 쓰는 중일 수 있어 루트에 그대로 둡니다.

- 다시 쓰려면: `git mv archive/scripts/<파일> .` 으로 루트로 되돌리면 예전과 똑같이 동작합니다.
- 보관 상태로 그냥 돌려 보려면: [수시] probe_free 워크플로의 script 칸에 `archive/scripts/<파일>` 을 넣으면 됩니다
  (루트 모듈을 import 할 수 있게 PYTHONPATH 를 저장소 루트로 지정해 둠. 실행 위치도 저장소 루트).

## archive/workflows/ (2026-12-23)
2주 넘게 쓰지 않은 수동 점검·1회성 액션 10개. 다시 쓰려면 `git mv archive/workflows/<파일> .github/workflows/` 로 되돌리면 됩니다(부르는 스크립트는 루트에 그대로 있음).

## 반도체 추종 정리 (2026-12-23)
화면은 삼성·하이닉스 일별 수급, 종목별 등락 히트, 일별 자금 타임라인만 남김. 표 kis_credit_daily·semi_hold_daily·krx_fut_daily 삭제, kis_short_daily는 두 종목만 남김.
지우기 전 사본: Actions 주간 백업 실행 9번(stock-radar-backup-9, 90일 보관, 비밀번호로 잠김). 관련 스크립트: scripts/180_semi.sql, 183, 185, workflows/semi_hold.yml.
