-- ============================================================================
-- STOCK RADAR · v_sector_rank 에 "마감일 기준" 열 덧붙이기 (2026-12-23)
-- ============================================================================
-- 업종·테마 > 업종별 수급 현황 표 개선:
--   장중 업데이트(잠정)가 돌면 오늘 반나절 거래대금이 5일 합에 들어가 주간증감이
--   크게 틀어지고(반도체 -20% vs 어제 마감 기준 -2%), 외국인·기관 순매수는 장중에
--   비어 있음. 기존 열은 그대로 두고(짝꿍매매·텔레그램 요약이 씀) 뒤에 열만 추가.
--   is_partial            : 최신 거래일 일봉이 장중 잠정인지(daily_price.is_partial)
--   prev_trade_date       : 이 업종의 직전 거래일
--   amt_chg_1w_done_pct   : 직전 거래일까지(오늘 제외) 5거래일 합 ÷ 그 전 5거래일 합
--   smart_net_prev        : 직전 거래일 외국인+기관 순매수
--   smart_5d / smart_5d_prev : 오늘 포함 / 직전 거래일까지 5거래일 외+기 순매수 합
-- 화면은 is_partial 이면 *_done/_prev 값을 씀. 열 추가만이라 기존 화면에는 영향 없음.
-- ⚠ 실행: Supabase SQL Editor 1회.
-- ============================================================================
create or replace view v_sector_rank
with (security_invoker = true) as
WITH base AS (
  SELECT sector_daily.trade_date,
         sector_daily.sector,
         sector_daily.total_amount,
         sector_daily.avg_change_pct,
         sector_daily.stock_count,
         sector_daily.rs20,
         sector_daily.rs_rank,
         sector_daily.rs5,
         sector_daily.rs5_rank,
         sector_daily.rs5_top5_streak,
         sector_daily.foreign_net,
         sector_daily.inst_net,
         sector_daily.smart_net,
         sum(sector_daily.total_amount) OVER (PARTITION BY sector_daily.sector ORDER BY sector_daily.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) AS amt_5d,
         sum(sector_daily.total_amount) OVER (PARTITION BY sector_daily.sector ORDER BY sector_daily.trade_date ROWS BETWEEN 9 PRECEDING AND 5 PRECEDING) AS amt_prev5d,
         avg(sector_daily.total_amount) OVER (PARTITION BY sector_daily.sector ORDER BY sector_daily.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) AS amt_ma20,
         sum(sector_daily.total_amount) OVER (PARTITION BY sector_daily.sector ORDER BY sector_daily.trade_date ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING) AS amt_5d_done,
         sum(sector_daily.total_amount) OVER (PARTITION BY sector_daily.sector ORDER BY sector_daily.trade_date ROWS BETWEEN 10 PRECEDING AND 6 PRECEDING) AS amt_prev5d_done,
         lag(sector_daily.trade_date) OVER (PARTITION BY sector_daily.sector ORDER BY sector_daily.trade_date) AS prev_trade_date,
         lag(sector_daily.smart_net) OVER (PARTITION BY sector_daily.sector ORDER BY sector_daily.trade_date) AS smart_net_prev,
         sum(sector_daily.smart_net) OVER (PARTITION BY sector_daily.sector ORDER BY sector_daily.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) AS smart_5d,
         sum(sector_daily.smart_net) OVER (PARTITION BY sector_daily.sector ORDER BY sector_daily.trade_date ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING) AS smart_5d_prev
  FROM sector_daily
  WHERE sector_daily.market = 'ALL'::text
), latest AS (
  SELECT max(base.trade_date) AS d FROM base
)
SELECT b.trade_date,
       b.sector,
       b.total_amount,
       round(b.total_amount::numeric / NULLIF(sum(b.total_amount) OVER (), 0::numeric) * 100::numeric, 2) AS share_pct,
       b.amt_5d,
       b.amt_prev5d,
       CASE WHEN b.amt_prev5d > 0::numeric THEN round((b.amt_5d - b.amt_prev5d) / b.amt_prev5d * 100::numeric, 2) ELSE NULL::numeric END AS amt_chg_1w_pct,
       CASE WHEN b.amt_ma20 > 0::numeric THEN round(b.total_amount::numeric / b.amt_ma20 * 100::numeric, 1) ELSE NULL::numeric END AS amt_vs_ma20_pct,
       b.avg_change_pct,
       b.rs20,
       b.rs_rank,
       b.stock_count,
       b.foreign_net,
       b.inst_net,
       b.smart_net,
       b.rs5,
       b.rs5_rank,
       b.rs5_top5_streak,
       b.rs5_rank IS NOT NULL AND b.rs5_rank <= 5 AND b.rs5_top5_streak >= 2 AND (b.rs_rank IS NULL OR b.rs_rank > 5) AS is_emerging_leader,
       b.rs_rank IS NOT NULL AND b.rs_rank <= 5 AND (b.rs5_rank IS NULL OR b.rs5_rank > 5) AS is_weakening_leader,
       -- ↓ 2026-12-23 추가 열
       EXISTS (SELECT 1 FROM daily_price dp WHERE dp.trade_date = l.d AND dp.is_partial) AS is_partial,
       b.prev_trade_date,
       CASE WHEN b.amt_prev5d_done > 0::numeric THEN round((b.amt_5d_done - b.amt_prev5d_done) / b.amt_prev5d_done * 100::numeric, 2) ELSE NULL::numeric END AS amt_chg_1w_done_pct,
       b.smart_net_prev,
       b.smart_5d,
       b.smart_5d_prev
FROM base b, latest l
WHERE b.trade_date = l.d
ORDER BY b.total_amount DESC;
