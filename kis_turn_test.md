# KIS 차례표 겹침 시험 (run 49480657716)

```
      who      | 줄선시각 |   시작   |   반납   
---------------+----------+----------+----------
 test-dividend | 15:36:20 | 15:36:21 | 15:37:23
 test-global   | 15:36:21 | 15:37:28 | 15:38:30
 test-hourly   | 15:36:25 | 15:38:40 | 15:39:42
(3 rows)

겹침 없음
```

# 저녁 안전망 2026-12-15 15:39 KST (보고만)

- global_collect.yml: 오늘 16시 뒤 성공 없음 → 다시 돌릴 대상 (cancelled, success)
- sw_engine.yml: 오늘 16시 뒤 성공 없음 → 다시 돌릴 대상 (success, cancelled)
- hourly_collect.yml: 지금 돌거나 기다리는 중 — 건너뜀 (pending, in_progress, cancelled, success, cancelled)
- semi_short.yml: 오늘 19시 뒤 성공 없음 → 다시 돌릴 대상 (실행 없음)
- dividend_collect.yml: 오늘 20시 뒤 성공 없음 → 다시 돌릴 대상 (실행 없음)
- kis_est27.yml: 오늘 20시 뒤 성공 없음 → 다시 돌릴 대상 (실행 없음)
