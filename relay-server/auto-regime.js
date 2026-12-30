'use strict';
/* ③ 시장 국면 연동 비중 조절 (2026-12-30) — 신규 매수 금액에만 적용하는 시장 국면 배수. 순수 함수 모음.

   국면 점수(market_regime.score, 전날 종가 기준 0~100) → 단계 → 배수
     · 공격(70 이상)   → 100% (1.0)
     · 중립(45~69)     →  70% (0.7)
     · 방어(45 미만)   →  40% (0.4)
   VKOSPI 보정(vkospi_daily, 전날 종가): 절대치만으로 과잉 축소하지 않는다.
     2026-12-29 실제 VKOSPI 42.02 · 시장 점수 71점(공격)처럼 높은 변동성 구간이 일상이므로
     · VKOSPI 종가 50 이상                       → 한 단계 축소 (공격→중립, 중립→방어, 방어는 그대로)
     · 전일 대비 +25% 이상 급등(prev > 0)        → 한 단계 축소
     그 외(예: 42.02, 전일 대비 소폭 변동)는 보정 없음.
   제외 대상(항상 100%): 인버스·사이드카(selector 'inverse' · sid inverse/sidecar*),
     종가베팅(kind 'closing' · sid closing* · opt.closing), 외국인 매집 바스켓(selector 'fb', 하락장 인버스 헤지 포함)
   안전 폴백: score 없음 · 조회 실패 → 100%. AUTO_REGIME_SIZING=0 이면 끔(기본 켜짐).
   AUTO_REGIME_MULT: "1,0.7,0.4"(공격,중립,방어) 또는 단일 숫자(모든 단계 공통)로 배수 오버라이드 */

const TIER_KO = { attack: '공격', neutral: '중립', defense: '방어' };
const TIER_PCT = { attack: 100, neutral: 70, defense: 40 };
const T_ATTACK = 70, T_DEFENSE = 45;
const VK_ABS = 50, VK_JUMP = 0.25;
const DEF_MULT = { attack: 1, neutral: 0.7, defense: 0.4 };

const num = v => (v != null && String(v).trim() !== '' && Number.isFinite(+v) ? +v : null);

function tierOf(score) {
  const s = num(score);
  if (s == null) return null;
  if (s >= T_ATTACK) return 'attack';
  if (s >= T_DEFENSE) return 'neutral';
  return 'defense';
}
function stepDown(tier) { return tier === 'attack' ? 'neutral' : 'defense'; }

function tiersFromEnv(env) {
  const e = env || process.env, out = { ...DEF_MULT };
  const raw = e.AUTO_REGIME_MULT;
  if (raw == null || String(raw).trim() === '') return out;
  const p = String(raw).split(',').map(x => +String(x).trim());
  if (p.length === 3 && p.every(x => Number.isFinite(x) && x > 0 && x <= 1)) return { attack: p[0], neutral: p[1], defense: p[2], override: true };
  if (p.length === 1 && Number.isFinite(p[0]) && p[0] > 0 && p[0] <= 1) return { attack: p[0], neutral: p[0], defense: p[0], override: true };
  return out;
}

function vkospiStep(vk) {
  const c = num(vk && vk.close), p = num(vk && vk.prev);
  if (c == null || c <= 0) return { step: 0, why: null };
  if (c >= VK_ABS) return { step: 1, why: `VKOSPI ${c.toFixed(2)} (${VK_ABS} 이상)` };
  if (p != null && p > 0 && (c / p - 1) >= VK_JUMP) return { step: 1, why: `VKOSPI ${c.toFixed(2)} 전일 대비 +${Math.round((c / p - 1) * 100)}% 급등` };
  return { step: 0, why: null };
}

function isExempt(o) {
  const s = o || {};
  if (s.closing) return true;
  if (s.kind === 'closing' || /^closing/i.test(String(s.sid || ''))) return true;
  if (s.selector === 'inverse' || /^(inverse|sidecar)/i.test(String(s.sid || ''))) return true;
  if (s.selector === 'fb') return true;
  return false;
}

function isOff(env) {
  const v = String((env || process.env).AUTO_REGIME_SIZING == null ? '' : (env || process.env).AUTO_REGIME_SIZING).trim().toLowerCase();
  return v === '0' || v === 'off' || v === 'false';
}

/* 반환: { mult, tier, label, score, vkStep, vkWhy, pct, off?, fallback?, exempt? } */
function sizingFor({ score, stage, vkospi, exempt, env } = {}) {
  const e = env || process.env, sc = num(score);
  if (exempt) return { mult: 1, off: true, exempt: true, tier: null, label: null, score: sc, vkStep: 0 };
  if (isOff(e)) return { mult: 1, off: true, tier: null, label: null, score: sc, vkStep: 0 };
  const tier0 = tierOf(sc);
  if (!tier0) return { mult: 1, fallback: true, tier: null, label: null, score: sc, vkStep: 0 };   // 데이터 없음 → 100% 안전 폴백
  const vk = vkospiStep(vkospi);
  const tier = vk.step ? stepDown(tier0) : tier0;
  const T = tiersFromEnv(e), mult = T[tier];
  return { mult, pct: Math.round(mult * 100), tier, tier0, label: TIER_KO[tier], label0: TIER_KO[tier0], score: sc, vkStep: vk.step, vkWhy: vk.why };
}

/* 1만 원 단위 내림(기존 시장 상태 조절과 같은 방식), 최소 1만 원 */
function roundPerStock(krw, mult) {
  const b = Math.max(0, +krw || 0), m = +mult;
  if (!(m > 0) || !(b > 0) || m >= 1) return b;
  return Math.max(10000, Math.floor(b * m / 10000) * 10000);
}

const fmt = v => Math.round(+v || 0).toLocaleString('ko-KR');
/* auto_runs 로그 한 줄: 국면 비중 70% 적용 (점수 60점 중립 · 1,000,000→700,000원) */
function logLine({ tier, label, tier0, label0, score, mult, base, krw, vkStep, vkWhy }) {
  const pct = Math.round((+mult || 1) * 100);
  const vk = vkStep ? ` · ${vkWhy} 보정 ${label0}→${label}` : '';
  return `국면 비중 ${pct}% 적용 (점수 ${Math.round(+score || 0)}점 ${label} · ${fmt(base)}→${fmt(krw)}원${vk})`;
}

module.exports = { TIER_KO, TIER_PCT, T_ATTACK, T_DEFENSE, VK_ABS, VK_JUMP, DEF_MULT, tierOf, stepDown, tiersFromEnv, vkospiStep, isExempt, isOff, sizingFor, roundPerStock, logLine };
