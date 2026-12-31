# -*- coding: utf-8 -*-
"""읽기 전용(2026-12-31): 셋업 A·B 신호 개수·분포 점검 2 (바닥조건 expanding, B 무게 정의 비교). DB 변경 없음."""
import os, psycopg2, pandas as pd, numpy as np

TOP20 = {"263860","053800","092870","468530","340450","042510","170790","051160","052460","054920",
         "067920","290270","150900","010640","051630","489460","086040","950200","129920","134580"}
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
out = []
def add(s): out.append(str(s))
stocks = pd.read_sql("select code,name,market,listed_shares from stocks where security_type='STOCK'", c)
codes = stocks['code'].tolist()
price = pd.read_sql("""select code,trade_date,open,high,low,close,change_pct,volume,trade_amount,market_cap,listed_shares,weight_per_share,amt_cap_ratio
from daily_price where code = any(%s) and trade_date >= '2025-09-01' order by code, trade_date""", c, params=(codes,))
met = pd.read_sql("""select code,trade_date,ma20,ma60,ma120,above_ma20,ma_aligned,amt_avg20,amt_ratio20,high_60d,is_new_high,rs20_pctl,rs20_vs_mkt,weight_rank,pct_from_high
from daily_metrics where code = any(%s) order by code, trade_date""", c, params=(codes,))
flow = pd.read_sql("""select code,trade_date,foreign_net,inst_net,individual_net,fin_inv_net,inv_trust_net,pension_net,pe_net
from daily_flow where code = any(%s) order by code, trade_date""", c, params=(codes,))
for d in (price, met, flow): d['trade_date'] = pd.to_datetime(d['trade_date'])
df = price.merge(met, on=['code','trade_date'], how='left').merge(flow, on=['code','trade_date'], how='left')
df = df.sort_values(['code','trade_date']).reset_index(drop=True)
g = df.groupby('code', group_keys=False)
df['prior_max_all'] = g['close'].transform(lambda s: s.shift(1).cummax())
df['dd_from_max'] = df['close']/df['prior_max_all'] - 1
df['prior_max126'] = g['close'].transform(lambda s: s.shift(1).rolling(126, min_periods=20).max())
def wrank(s):
    a = s.values; o = np.empty(len(a))
    for i in range(len(a)): o[i] = 1 + (a[:i] > a[i]).sum()
    return pd.Series(o, index=s.index)
df['w_hist_rank'] = g['weight_per_share'].transform(wrank)
df['T'] = (df['amt_ratio20'] >= 500) & (df['weight_rank'] <= 5) & (df['rs20_pctl'] >= 90) & (df['close'] > df['ma20']) & (df['close'] > df['ma60']) & (df['ma20'] >= df['ma60'])
df['in_univ'] = (df['market_cap'] >= 5e10) & (df['market_cap'] <= 1e12) & (df['amt_avg20'] >= 2e9) & (df['volume'] > 0)
df['floor_univ'] = (df['market_cap'] >= 5e10) & (df['amt_avg20'] >= 2e9) & (df['volume'] > 0)
df['bottom'] = df['dd_from_max'] <= -0.40
df['overheat'] = (df['weight_per_share'] >= 20) | (df['change_pct'] >= 29) | (df['amt_cap_ratio'] >= 0.50)
df['overheat30'] = (df['weight_per_share'] >= 30) | (df['change_pct'] >= 29.5) | (df['amt_cap_ratio'] >= 0.50)
df['supply'] = (df['inst_net'] > 0) | ((df['foreign_net'] + df['inst_net']) > 0)
df['supply_inst'] = df['inst_net'] > 0
df['y'] = df['trade_date'].dt.year
d26 = df[df['y'] == 2026]
add("T 2026: %d rows / %d codes" % (int(d26['T'].sum()), d26.loc[d26['T'],'code'].nunique()))
add("T&in_univ: %d" % int((d26['T']&d26['in_univ']).sum()))
add("T&in_univ&bottom(expanding): %d" % int((d26['T']&d26['in_univ']&d26['bottom']).sum()))
add("T&in_univ&bottom&~overheat20: %d" % int((d26['T']&d26['in_univ']&d26['bottom']&~d26['overheat']).sum()))
add("T&floor_univ&bottom: %d" % int((d26['T']&d26['floor_univ']&d26['bottom']).sum()))

t_by_code = {}
for i in df.index[df['T']]:
    t_by_code.setdefault(df.at[i,'code'], []).append(i)
A_sig = []
for i in df.index[df['T']]:
    code = df.at[i,'code']; prev = [j for j in t_by_code[code] if j < i]
    if not prev or (i - prev[-1]) > 120: A_sig.append(i)
A = df.loc[A_sig]
add("\n## A(첫 기준봉) 115개 중 필터 단계별")
add("A all: %d" % len(A))
add("A & in_univ: %d" % int(A['in_univ'].sum()))
add("A & in_univ & bottom: %d" % int((A['in_univ']&A['bottom']).sum()))
add("A & in_univ & bottom & ~overheat20: %d" % int((A['in_univ']&A['bottom']&~A['overheat']).sum()))
add("A & bottom (univ 무시): %d" % int(A['bottom'].sum()))
add("A & in_univ & bottom H1/H2: " + str(A[A['in_univ']&A['bottom']]['trade_date'].dt.month.le(6).value_counts().to_dict()))
add("A & in_univ & bottom codes: " + str(A[A['in_univ']&A['bottom']]['code'].tolist()))
add("\n### A & in_univ & bottom 목록")
for i,r in A[A['in_univ']&A['bottom']].iterrows():
    add(f"{r['trade_date'].date()} {r['code']} close={int(r['close'])} amtR={r['amt_ratio20']:.0f} wr={int(r['weight_rank'])} rs={r['rs20_pctl']} cap={int(r['market_cap']/1e8)} amtAvg20={int(r['amt_avg20']/1e8)} w={r['weight_per_share']:.1f} chg={r['change_pct']:.1f} dd={r['dd_from_max']:.2f} OH={'Y' if r['overheat'] else 'N'} sup={'Y' if r['supply'] else 'N'} top20={'Y' if r['code'] in TOP20 else 'N'}")
add("\n### A & in_univ (bottom 무시) 목록 (최대 60)")
for i,r in A[A['in_univ']].head(60).iterrows():
    add(f"{r['trade_date'].date()} {r['code']} close={int(r['close'])} amtR={r['amt_ratio20']:.0f} wr={int(r['weight_rank'])} rs={r['rs20_pctl']} cap={int(r['market_cap']/1e8)} w={r['weight_per_share']:.1f} chg={r['change_pct']:.1f} dd={r['dd_from_max']:.2f} OH={'Y' if r['overheat'] else 'N'} top20={'Y' if r['code'] in TOP20 else 'N'}")

def bscan(cond, label, pull=(-0.40,-0.15), sup_window=60):
    cand = df.index[cond & (df['y']==2026)].tolist()
    res=[]; lastB={}
    for i in cand:
        code=df.at[i,'code']; prev=[j for j in t_by_code.get(code,[]) if j<i]
        if not prev: continue
        lastT=prev[-1]
        if i-lastT>120: continue
        lb=lastB.get(code)
        if lb is not None and i-lb<sup_window: continue
        cl=df.loc[lastT:i-1,'close'].values
        pk=cl.argmax(); dd=cl[pk:].min()/cl[pk]-1
        if not (pull[0]<=dd<=pull[1]): continue
        res.append(i); lastB[code]=i
    add(f"\n## {label}: {len(res)} signals, {len(set(df.at[i,'code'] for i in res))} codes, H1/H2={df.loc[res,'trade_date'].dt.month.le(6).value_counts().to_dict() if res else {}}")
    if res:
        sub=df.loc[res]
        add("  overheat20=%d overheat30=%d supply=%d supply_inst=%d top20=%d" % (int(sub['overheat'].sum()), int(sub['overheat30'].sum()), int(sub['supply'].sum()), int(sub['supply_inst'].sum()), int(sub['code'].isin(TOP20).sum())))
        for i,r in sub.iterrows():
            add(f"  {r['trade_date'].date()} {r['code']} close={int(r['close'])} amtR={r['amt_ratio20']:.0f} wr={int(r['weight_rank'])} wh={int(r['w_hist_rank'])} rs={r['rs20_pctl']} cap={int(r['market_cap']/1e8)} w={r['weight_per_share']:.1f} chg={r['change_pct']:.1f} OH20={'Y' if r['overheat'] else 'N'} OH30={'Y' if r['overheat30'] else 'N'} sup={'Y' if r['supply'] else 'N'} capratio={r['amt_cap_ratio']:.2f}")
    return res

base_ign = (df['amt_ratio20']>=200) & (df['close']>=df['high_60d']) & df['floor_univ']
bscan(base_ign & (df['w_hist_rank']<=3), "B: amt>=200 & 60일고점 & w_hist<=3(record)")
bscan(base_ign & (df['weight_rank']<=10), "B: amt>=200 & 60일고점 & weight_rank<=10")
bscan(base_ign & (df['weight_rank']<=20), "B: amt>=200 & 60일고점 & weight_rank<=20")
bscan((df['amt_ratio20']>=200) & (df['close']>=df['high_60d']) & (df['weight_rank']<=10) & df['in_univ'], "B: + mcap<=1조")
bscan((df['amt_ratio20']>=200) & (df['close']>=df['is_new_high']*0+df['high_60d']) & (df['w_hist_rank']<=3), "B: amt>=200 & 60일고점 & w_hist<=3 (univ 없음)")
bscan(base_ign & (df['w_hist_rank']<=3), "B(완화 pull -45~-10):", pull=(-0.45,-0.10))

# B triggers with looser base (T2 기준봉: amt>=350 & wrank<=20 & aligned)
df['T2'] = (df['amt_ratio20']>=350) & (df['weight_rank']<=20) & (df['close']>df['ma20']) & (df['close']>df['ma60']) & (df['ma20']>=df['ma60'])
t2_by_code={}
for i in df.index[df['T2']]: t2_by_code.setdefault(df.at[i,'code'],[]).append(i)
def bscan2(cond,label,pull=(-0.40,-0.15)):
    cand=df.index[cond & (df['y']==2026)].tolist(); res=[]; lastB={}
    for i in cand:
        code=df.at[i,'code']; prev=[j for j in t2_by_code.get(code,[]) if j<i]
        if not prev: continue
        lastT=prev[-1]
        if i-lastT>120: continue
        lb=lastB.get(code)
        if lb is not None and i-lb<60: continue
        cl=df.loc[lastT:i-1,'close'].values; pk=cl.argmax(); dd=cl[pk:].min()/cl[pk]-1
        if not (pull[0]<=dd<=pull[1]): continue
        res.append(i); lastB[code]=i
    sub=df.loc[res] if res else df.iloc[:0]
    add(f"\n## {label}: {len(res)} signals, {len(sub['code'].unique())} codes, H1/H2={sub['trade_date'].dt.month.le(6).value_counts().to_dict() if len(sub) else {}}, overheat20={int(sub['overheat'].sum()) if len(sub) else 0}, overheat30={int(sub['overheat30'].sum()) if len(sub) else 0}, sup={int(sub['supply'].sum()) if len(sub) else 0}, top20={int(sub['code'].isin(TOP20).sum()) if len(sub) else 0}")
    return res
bscan2(base_ign & (df['w_hist_rank']<=3), "B(T2 기준봉) amt>=200 & 60일고점 & record top3")

open("_probe_ab_counts2.md","w",encoding="utf-8").write("\n".join(out)+"\n")
print("OK", len(out))
