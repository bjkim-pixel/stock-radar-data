# -*- coding: utf-8 -*-
"""임시(2027-01-02): stock_overview_collect.yml 이 GitHub 러너→WISEreport 연결 거부로 실패해,
같은 WISEreport 페이지(web_fetch 로 읽은 값)의 기업개요 3줄을 8종목 stock_overview 에 upsert.
- 대상 8종목, 기존 내용이 비어 있을 때만 채운다(이미 내용 있으면 건드리지 않음).
- source='wisereport'(같은 원천), summary_text=공백 합침.
"""
import os, psycopg2
from psycopg2.extras import Json

DATA = {
 "494120": [
  "동사는 2015년 Lab Automation 혁신 솔루션 공급 바이오 기업으로 설립 및 2025년 코스닥 상장함.",
  "바이오 연구장비, 실험실 자동화 제품 및 의료기기를 개발, 제조, 판매하며 주요 제품으로 Celloger®, Cellpuri®, MSP®, CPX® 보유함.",
  "바이오엔지니어링과 자동화 제어 핵심인력을 기반으로 핵심기술 내재화 및 모듈, 플랫폼 구현으로 빠른 제품 출시하고 있음.",
 ],
 "475960": [
  "동사는 2015년 설립된 3차원 광학 계측·이미징 기술 기반 기업으로, 2024년 코스닥시장에 기술성장기업으로 상장함.",
  "핵심기술인 홀로토모그래피(HT)는 빛의 산란·간섭 정보로 시료 내부 굴절률 3차원 분포를 재구성하는 기술로, 염색 없이 살아있는 세포·조직을 비침습적으로 관찰하고 산업 소재를 비파괴로 계측 가능함.",
  "HT-X1 등 고급 세포 이미징 장비를 개발하여 전 세계 50개국 이상 200여 기관에 공급하고 있음.",
 ],
 "394800": [
  "동사는 2016년 희귀질환 진단 및 치료제 개발을 인공지능 기술로 혁신하려 설립되었으며, 2024년 코스닥시장에 기술성장기업으로 상장함.",
  "2025년 미국시장 진출 위해 100% 자회사 3billion US, Inc. 설립하여 현지 Lab 셋업 및 CLIA 인증 준비 중임.",
  "동사는 AI 유전체 해석 기술로 희귀질환 유전 검사 상용화하였으며, WGS, WES 기반 희귀질환 진단 서비스 제공하고 있음.",
 ],
 "476040": [
  "동사는 오가노이드 핵심기술로 재생치료제와 신소재평가솔루션을 개발한 바이오 기업임.",
  "주력 파이프라인인 장 오가노이드 재생치료제는 성체줄기세포 유래 난치성 장궤양 치료제로, 줄기세포의 재생능과 오가노이드의 자가 조직화 능력을 통해 조직 재생 효과를 기대할 수 있음.",
  "오가노이드 기반 신소재평가솔루션, 암 환자 대상 면역항암제 선별 정밀의료, 맞춤형 연구시약, CDMO 사업 등으로 확장하고 있음.",
 ],
 "458870": [
  "동사는 2009년 설립된 생체신호 분석 AI 알고리즘과 웨어러블 의료기기 전문 기업으로 2024년 기술성장기업으로 코스닥시장에 상장함.",
  "IoMT 플랫폼 기술로 국내외 의료기관 대상 심전도 분석 서비스 mobiCARE™와 입원환자 모니터링 서비스 thynC™를 제공하고 있음.",
  "mobiCARE™는 2020년 출시된 국내 최초 구독형 부정맥 스크리닝 솔루션으로 AI 알고리즘으로 심전도 데이터를 정밀 분석하고 있음.",
 ],
 "376900": [
  "동사는 2012년 설립된 재생의료 전문기업으로, 2025년 기술성장기업으로 코스닥시장에 상장하였으며, 현재 3개의 비상장 종속회사를 보유하고 있음.",
  "AI 초정밀 환자 맞춤형 장기재생플랫폼 기반의 피부재생, 연골재생, 신장재생 사업 영위하며, 피부재생플랫폼은 상용화됨.",
  "인공지능 기반 환부 자동 모델링과 3D 바이오프린팅 기술을 결합한 플랫폼으로 차별화된 사업모델을 전개하고 있음.",
 ],
 "388870": [
  "동사는 2016년 설립된 희귀·난치성 질환 혁신 신약 개발 연구개발 회사로, 2023년 기술성장기업 특례로 코스닥시장에 상장함.",
  "2026년 미국 자회사 Pharos Therapeutic Inc.의 청산 절차가 끝나 연결대상에서 제외됨.",
  "동사는 AI 기반 신약 개발 플랫폼 케미버스를 보유하고 있으며, 대규모 화합물 빅데이터와 멀티오믹스 분석 기술을 통해 초기 타겟 발굴부터 전임상 후보물질 선정까지 지원하고 있음.",
 ],
 "382150": [
  "동사는 2015년에 설립된 AI 기반 신약개발 플랫폼 전문 기업으로, 2024년 코스닥시장에 상장함.",
  "장기간 소요되는 전통적 신약개발의 문제를 AI 플랫폼 개발로 해결하고자 하며, 멀티오믹스 데이터부터 AI 기반 신약개발로 이어지는 정밀의료 밸류체인을 구축하고 있음.",
  "주요 플랫폼으로 RAPTOR AI®, ONCOfind AI®, Neo Omics™를 보유하고 있음.",
 ],
}

out = ["# stock_overview 수동 보충(2027-01-02) — WISEreport 3줄 요약 8종목"]
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
c.autocommit = True
cur = c.cursor()
cur.execute("select code, jsonb_array_length(summary_lines), updated_at::text, source from stock_overview where code = any(%s)", (list(DATA),))
before = {r[0]: r[1:] for r in cur.fetchall()}
out.append("## 쓰기 전 상태")
for k in DATA:
    out.append(f"- {k}: " + (str(before[k]) if k in before else "행 없음"))

done = 0
for code, lines in DATA.items():
    if before.get(code, (0,))[0] and before[code][0] > 0:
        out.append(f"- {code}: 이미 {before[code][0]}줄 있음 → 건너뜀")
        continue
    text = " ".join(lines)[:4000]
    cur.execute("""insert into public.stock_overview (code, summary_lines, summary_text, source, updated_at)
                   values (%s, %s, %s, 'wisereport', now())
                   on conflict (code) do update set
                     summary_lines = excluded.summary_lines,
                     summary_text  = excluded.summary_text,
                     source        = excluded.source,
                     updated_at    = now()
                   where coalesce(jsonb_array_length(public.stock_overview.summary_lines), 0) = 0""",
                (code, Json(lines), text))
    done += cur.rowcount
    out.append(f"- {code}: upsert rowcount={cur.rowcount} ({len(lines)}줄)")
out.append(f"\n총 upsert: {done}행")

cur.execute("select code, jsonb_array_length(summary_lines), updated_at::text, source, left(summary_text, 60) from stock_overview where code = any(%s) order by code", (list(DATA),))
out.append("\n## 쓰기 후 상태")
for r in cur.fetchall():
    out.append("- " + " | ".join(str(x) for x in r))
cur.execute("select count(*) from stock_overview")
out.append("\nstock_overview 총행수: " + str(cur.fetchone()[0]))

open("_probe_bio11_overview_fill.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
