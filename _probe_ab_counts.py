# -*- coding: utf-8 -*-
"""읽기 전용(2026-12-31): 셋업 A·B 신호 개수·분포 점검. DB 변경 없음."""
import os, psycopg2, pandas as pd, numpy as np

TOP20 = {"263860","053800","092870","468530","340450","042510","170790","051160","052460","054920",
         "067920","290270","150900","010640","051630","489460","086040","950200","129920","134580"}

c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
out = []
def add(s): out.append(str(s))

stocks = pd.read_sql("select code,name,market,listed_shares,is_admin_issue,is_trade_halt,market_warn,is_active from stocks where security_type='STOCK'", c)
codes = stocks['code'].tolist()
add(f"STOCK codes: {len(codes)}; admin={stocks.is_admin_issue.sum()}, halt={stocks.is_trade_halt.sum()}, warn={(stocks.market_warn.notna()).sum()}")
add("market_warn values: " + str(stocks.market_warn.value_counts().head(8).to_dict()))

price = pd.read_sql("""select code,trade_date,open,high,low,close,change_pct,volume,trade_amount,market_cap,listed_shares,weight_per_share,amt_cap_ratio
from daily_price where code = any(%s) and trade_date >= '2025-09-01' order by code, trade_date""", c, params=(codes,))
met = pd.read_sql("""select code,trade_date,ma20,ma60,ma120,above_ma20,ma_aligned,amt_avg20,amt_ratio20,high_60d,is_new_high,rs20_pctl,rs20_vs_mkt,weight_rank,pct_from_high
from daily_metrics where code = any(%s) order by code, trade_date""", c, params=(codes,))
flow = pd.read_sql("""select code,trade_date,foreign_net,inst_net,individual_net,fin_inv_net,inv_trust_net,pension_net,pe_net
from daily_flow where code = any(%s) order by code, trade_date""", c, params=(codes,))
add(f"price rows {len(price)} met {len(met)} flow {len(flow)}")
for d in (price, met, flow): d['trade_date'] = pd.to_datetime(d['trade_date'])

df = price.merge(met, on=['code','trade_date'], how='left').merge(flow, on=['code','trade_date'], how='left')
df = df.sort_values(['code','trade_date']).reset_index(drop=True)

# RSI14 (Wilder)
def rsi(g):
    ch = g['close'].diff()
    up = ch.clip(lower=0); dn = (-ch).clip(lower=0)
    au = up.ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    ad = dn.ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    rs = au / ad.replace(0, np.nan)
    return 100 - 100/(1+rs)
df['rsi'] = df.groupby('code', group_keys=False).apply(rsi)

# causal history-based quantities
g = df.groupby('code', group_keys=False)
df['prior_max126'] = g['close'].transform(lambda s: s.shift(1).rolling(126, min_periods=20).max())
df['dd_from_max126'] = df['close']/df['prior_max126'] - 1
# weight history rank (1 = highest ever incl today)
def wrank(s):
    a = s.values; out = np.empty(len(a)); 
    for i in range(len(a)):
        out[i] = 1 + (a[:i] > a[i]).sum()
    return pd.Series(out, index=s.index)
df['w_hist_rank'] = g['weight_per_share'].transform(wrank)

df['T'] = (df['amt_ratio20'] >= 500) & (df['weight_rank'] <= 5) & (df['rs20_pctl'] >= 90) & \
          (df['close'] > df['ma20']) & (df['close'] > df['ma60']) & (df['ma20'] >= df['ma60'])
df['in_univ'] = (df['market_cap'] >= 5e10) & (df['market_cap'] <= 1e12) & (df['amt_avg20'] >= 2e9) & (df['volume'] > 0)
df['floor_univ'] = (df['market_cap'] >= 5e10) & (df['amt_avg20'] >= 2e9) & (df['volume'] > 0)
df['bottom'] = df['dd_from_max126'] <= -0.40
df['overheat'] = (df['weight_per_share'] >= 20) | (df['change_pct'] >= 29) | (df['amt_cap_ratio'] >= 0.50)
df['supply'] = (df['inst_net'] > 0) | ((df['foreign_net'] + df['inst_net']) > 0)

df['year'] = df['trade_date'].dt.year
d26 = df[df['year'] == 2026].copy()

add("\n## T 트리거(조건만) 카운트")
add(f"T rows/코드: {int(d26['T'].sum())} / {d26.loc[d26['T'],'code'].nunique()}")
add(f"T & in_univ: {int((d26['T'] & d26['in_univ']).sum())}")
add(f"T & in_univ & bottom: {int((d26['T'] & d26['in_univ'] & d26['bottom']).sum())}")
add(f"T & floor_univ & bottom: {int((d26['T'] & d26['floor_univ'] & d26['bottom']).sum())}")
add(f"T & in_univ & bottom & not overheat: {int((d26['T'] & d26['in_univ'] & d26['bottom'] & ~d26['overheat']).sum())}")

# last T-trigger index for A/B state machine
df = df.reset_index(drop=True)
idx_by_code = {k: v for k, v in df.groupby('code').groups.items()}
t_idx = df.index[df['T']].tolist()
t_by_code = {}
for i in t_idx:
    t_by_code.setdefault(df.at[i,'code'], []).append(i)

A_signals = []
B_signals = []
for i in range(len(df)):
    if not df.at[i, 'T']:
        continue
    code = df.at[i, 'code']
    prev = [j for j in t_by_code[code] if j < i]
    lastT = prev[-1] if prev else None
    if lastT is None or (i - lastT) > 120:
        A_signals.append(i)
    else:
        # pullback since lastT..i-1
        closes = df.loc[lastT:i-1, 'close'].values
        pk = closes.argmax(); peak = closes[pk]; trough = closes[pk:].min()
        dd = trough/peak - 1
        if -0.40 <= dd <= -0.15:
            B_signals.append(i)
add(f"\nA(첫 기준봉) T신호: {len(A_signals)}")
A_df = df.loc[A_signals]
add("A & in_univ: " + str(int(A_df['in_univ'].sum())) + " / bottom: " + str(int((A_df['in_univ'] & A_df['bottom']).sum())))
add("A in_univ&bottom&notOverheat: " + str(int((A_df['in_univ'] & A_df['bottom'] & ~A_df['overheat']).sum())))
add("A H1/H2 (in_univ&bottom): " + str(A_df[A_df['in_univ'] & A_df['bottom']]['trade_date'].dt.month.le(6).value_counts().to_dict()))
add("A top20 count: " + str(int(A_df[A_df['in_univ'] & A_df['bottom']]['code'].isin(TOP20).sum())))
add("A codes sample: " + str(A_df[A_df['in_univ'] & A_df['bottom']]['code'].head(30).tolist()))

# B: re-ignition after last T with pullback [-40,-15], amt>=200, 60d high (close>=high_60d), weight hist rank<=3
cond = (df['amt_ratio20'] >= 200) & (df['close'] >= df['high_60d']) & (df['w_hist_rank'] <= 3) & df['floor_univ']
cand = df.index[cond].tolist()
B_list = []
lastB_by_code = {}
for i in cand:
    code = df.at[i,'code']; date = df.at[i,'trade_date']
    if date.year != 2026: continue
    prev = [j for j in t_by_code.get(code, []) if j < i]
    if not prev: continue
    lastT = prev[-1]
    if i - lastT > 120: continue
    # suppress duplicates: no B in previous 60 trading days
    lb = lastB_by_code.get(code)
    if lb is not None and i - lb < 60: continue
    closes = df.loc[lastT:i-1, 'close'].values
    pk = closes.argmax(); peak = closes[pk]; trough = closes[pk:].min()
    dd = trough/peak - 1
    if not (-0.40 <= dd <= -0.15): continue
    B_list.append((i, round(dd,3), bool(df.at[i,'supply']), bool(df.at[i,'overheat'])))
    lastB_by_code[code] = i
add(f"\nB 신호(규칙): {len(B_list)} / codes {len(set(df.at[i,'code'] for i,_,_,_ in B_list))}")
B_df = df.loc[[i for i,_,_,_ in B_list]] if B_list else df.iloc[:0]
if len(B_df):
    add("B H1/H2: " + str(B_df['trade_date'].dt.month.le(6).value_counts().to_dict()))
    add("B supply true: " + str(sum(1 for _,_,s,_ in B_list)) + " / overheat: " + str(sum(1 for _,_,_,o in B_list)))
    add("B top20 count: " + str(int(B_df['code'].isin(TOP20).sum())))
    add("B dates: " + str(B_df['trade_date'].dt.strftime('%Y-%m-%d').head(50).tolist()))
    add("B codes: " + str(B_df['code'].head(50).tolist()))

add("\n## B 완화 조건 참고 (T=amt>=350,wrank<=20 로 기준봉 완화)")
T2 = (df['amt_ratio20'] >= 350) & (df['weight_rank'] <= 20) & (df['close'] > df['ma20']) & (df['close'] > df['ma60']) & (df['ma20'] >= df['ma60'])
add(f"T2 rows in 2026: {int((T2 & (df['trade_date'].dt.year==2026)).sum())}")

add("\n## 최신일(2026-12-30) 샘플 행 (T 조건 근접 확인)")
last = df[df['trade_date'] == df['trade_date'].max()].sort_values('amt_ratio20', ascending=False).head(15)
add(last[['code','close','market_cap','amt_ratio20','weight_rank','rs20_pctl','ma_aligned','weight_per_share','change_pct']].to_string(index=False))

# 2026-12 B/A 신호 리스트 전체 간단히
add("\n## A 신호 목록 (in_univ & bottom)")
for i in A_signals:
    r = df.loc[i]
    if r['in_univ'] and r['bottom'] and r['trade_date'].year == 2026:
        add(f"{r['trade_date'].date()} {r['code']} close={int(r['close'])} amtR={r['amt_ratio20']} wr={r['weight_rank']} rs={r['rs20_pctl']} cap={int(r['market_cap']/1e8)}억 w={r['weight_per_share']:.1f} chg={r['change_pct']} dd={r['dd_from_max126']:.2f}")

open("_probe_ab_counts.md","w",encoding="utf-8").write("\n".join(out)+"\n")
print("\n".join(out[-80:]))
