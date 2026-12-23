// ============================================================================
// KIS 실시간 시세 릴레이 서버 + 텔레그램 알림
// ============================================================================
// 역할:
//   1) 한국투자증권(KIS) 실전투자 웹소켓에 접속해서 실시간 체결가를 받아오고,
//      프론트엔드(index.html)가 이 서버 /ws 에 붙어서 원하는 종목의 실시간
//      시세를 받아볼 수 있도록 중계
//   2) Supabase의 "보유 중"(positions, status=OPEN) 종목을 주기적으로 조회해서
//      프론트엔드가 열려있지 않아도 항상 그 종목들을 KIS에 구독해두고,
//      아래 조건을 감지하면 텔레그램으로 알림을 보냄:
//        - 당일 신고가/신저가 갱신
//        - 트레일링 손절(-7%) 근접(-5%↓)/도달(-7%↓)
//        - 텔레그램 명령으로 지정한 목표가 도달
//   3) 텔레그램 봇에 "/목표가 종목코드(또는 보유 종목명) 가격" 같은 명령을 보내면 목표가를
//      등록/삭제/조회할 수 있음 (long polling, 별도 웹훅 서버 불필요)
//
// 환경변수(.env 또는 Render 대시보드에 등록):
//   KIS_APP_KEY        - 실전투자 App Key (필수)
//   KIS_APP_SECRET     - 실전투자 App Secret (필수)
//   TELEGRAM_BOT_TOKEN - 텔레그램 봇 토큰 (BotFather 발급)
//   TELEGRAM_CHAT_ID   - 알림을 받을 chat_id (없으면 봇에 아무 메시지나 보낸 뒤
//                        서버 로그에서 chat_id를 확인해서 등록)
//   SUPABASE_URL / SUPABASE_ANON_KEY - 기본값이 stock-radar 것으로 이미 채워져
//                        있음 (읽기 전용 public anon key라 노출돼도 안전)
//   PORT               - (Render가 자동 주입, 기본 3000)
//   ALLOWED_ORIGIN     - 프론트엔드 도메인 (콤마로 여러개 가능)
// ============================================================================

const http = require('http');
const WebSocket = require('ws');
const webpush = require('web-push');

const KIS_APP_KEY = process.env.KIS_APP_KEY;
const KIS_APP_SECRET = process.env.KIS_APP_SECRET;
const PORT = process.env.PORT || 3000;
const ALLOWED_ORIGINS = (process.env.ALLOWED_ORIGIN || 'https://bjkim-pixel.github.io')
  .split(',').map(s => s.trim()).filter(Boolean);

const TELEGRAM_BOT_TOKEN = process.env.TELEGRAM_BOT_TOKEN || '';
let TELEGRAM_CHAT_ID = process.env.TELEGRAM_CHAT_ID || '';

const SUPABASE_URL = process.env.SUPABASE_URL || 'https://frurnmrwuopvttoqdvgj.supabase.co';
const SUPABASE_ANON_KEY = process.env.SUPABASE_ANON_KEY ||
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImZydXJubXJ3dW9wdnR0b3FkdmdqIiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODY5MDEwMDIsImV4cCI6MjEwMjQ3NzAwMn0.rf49NKE9vLLNNODp6ZBsmEYkr1ar3sZ6ViH65MF5jHc';
// service_role 키 — 목표가(alert_targets)·푸시 구독(push_subscriptions) 쓰기 전용.
// RLS를 우회하므로 절대 프론트엔드에는 넣지 말고 Render 환경변수로만 보관.
// 없으면 목표가는 메모리에만 저장되고(재배포 시 초기화) 경고만 남김.
const SUPABASE_SERVICE_KEY = process.env.SUPABASE_SERVICE_KEY || '';

// 웹푸시(PWA 앱 알림)용 VAPID 키 쌍. 공개키는 프론트엔드(web/index.html)에도
// 그대로 박혀 있음(노출돼도 안전). 비밀키는 반드시 Render 환경변수로만 보관.
// 둘 다 없으면 웹푸시는 꺼진 채로 시작하고 텔레그램만 계속 동작함.
const VAPID_PUBLIC_KEY = process.env.VAPID_PUBLIC_KEY ||
  'BOnRw7DbgYaGmAYE5xh9D6S51qZMU0rS5LEWszmb9FZQ8txQLri0RYOB4MCJbFmH2owPbmqiL1uX_OqZakHFmSE';
const VAPID_PRIVATE_KEY = process.env.VAPID_PRIVATE_KEY || '';
const VAPID_SUBJECT = process.env.VAPID_SUBJECT || 'https://bjkim-pixel.github.io/stock-radar-data/';
if (VAPID_PUBLIC_KEY && VAPID_PRIVATE_KEY) {
  webpush.setVapidDetails(VAPID_SUBJECT, VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY);
} else {
  console.warn('[push] VAPID_PRIVATE_KEY 미설정 — 웹푸시(앱 알림)는 꺼진 채로 시작합니다(텔레그램은 정상 동작).');
}

// 실전투자 도메인 (모의투자로 바꾸려면 openapivts.../ops.../31000 로 교체)
const KIS_REST_BASE = 'https://openapi.koreainvestment.com:9443';
const KIS_WS_URL = 'ws://ops.koreainvestment.com:21000';

if (!KIS_APP_KEY || !KIS_APP_SECRET) {
  console.error('[FATAL] KIS_APP_KEY / KIS_APP_SECRET 환경변수가 설정되지 않았습니다.');
  process.exit(1);
}
if (!TELEGRAM_BOT_TOKEN) {
  console.warn('[telegram] TELEGRAM_BOT_TOKEN 미설정 — 텔레그램 알림 기능이 꺼진 채로 시작합니다.');
}

const fmt = n => (n == null || !Number.isFinite(+n)) ? '–' : Math.round(+n).toLocaleString('ko-KR');
const KST_TZ = 'Asia/Seoul';
const kstDateStr = (d = new Date()) =>
  new Intl.DateTimeFormat('en-CA', { timeZone: KST_TZ, year: 'numeric', month: '2-digit', day: '2-digit' }).format(d);

// ----------------------------------------------------------------------------
// 상태
// ----------------------------------------------------------------------------
let approvalKey = null;
let approvalKeyIssuedAt = 0;
let kisWs = null;
let kisWsReady = false;
let reconnectAttempt = 0;

const subscribers = new Map();   // code -> Set(clientWs) : 프론트엔드가 요청한 구독
const lastPrice = new Map();     // code -> 마지막 시세 (신규 구독 시 즉시 전달용)
const { allocate: allocateSubs, pollWindowOpen, multiRowToPayload, planReconcile, parseQuotePower } = require('./subs');
const wsClients = new Set();     // 접속 중인 프론트 웹소켓(구독 우선순위 배분용)
let _subAlloc = { ws: new Set(), polled: new Set(), order: [] };   // 마지막 배분 결과(/sub-status 표시용)
const _subPoll = { at: 0, n: 0, err: null };
const currentKisSubs = new Set(); // 지금 KIS에 실제로 등록해둔 코드(H0STCNT0, 체결가)

const heldCodes = new Set();        // "보유 중" 종목 코드 (Supabase에서 주기적으로 갱신)
const positionsByCode = new Map();  // code -> {avg_price, peak_price}
const codeNames = new Map();        // code -> 종목명
const targetPrices = new Map();     // code -> {price} (텔레그램 명령으로 설정)
const alertState = new Map();       // code -> {date, high, low, alertedHigh, alertedLow, trailNear, trailHit, targetHit}

// 신고가/신저가 알림 스팸 방지: 마지막으로 "알림을 보낸" 고점/저점 대비 이 비율(%) 이상
// 갱신됐을 때만 다시 알림. 트레일링 손절 계산은 이 값과 무관하게 실제 당일 고점(st.high)을 그대로 씀.
const ALERT_MIN_MOVE_PCT = 1;

// 텔레그램 /알림끄기, /알림켜기 로 켜고 끄는 전역 스위치.
// 꺼져 있는 동안은 신고가/신저가·트레일링 손절·목표가 알림만 멈추고,
// "오늘의 종목" 요약(자동/수동)은 이 스위치와 무관하게 계속 발송됨.
let alertsPaused = false;
// 2026-11-13: 전략성과1·2(가상 보유 종목) 실시간 푸시 — 신고가·신저가·트레일링 손절선 이탈/근접 — 기본 꺼짐. 다시 켜려면 Render 환경변수 STRATEGY_ALERTS=1.
// 목표가 도달 알림(직접 정한 목표가)·오늘의 종목 요약·매매 엔진 알림은 그대로 보냄.
const STRATEGY_ALERTS = process.env.STRATEGY_ALERTS === '1';

// ----------------------------------------------------------------------------
// 1) approval_key 발급/재발급
// ----------------------------------------------------------------------------
async function issueApprovalKey() {
  const res = await fetch(`${KIS_REST_BASE}/oauth2/Approval`, {
    method: 'POST',
    headers: { 'content-type': 'application/json; utf-8' },
    body: JSON.stringify({
      grant_type: 'client_credentials',
      appkey: KIS_APP_KEY,
      secretkey: KIS_APP_SECRET,
    }),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`approval_key 발급 실패: ${res.status} ${text}`);
  }
  const json = await res.json();
  if (!json.approval_key) {
    throw new Error(`approval_key 응답에 값이 없음: ${JSON.stringify(json)}`);
  }
  approvalKey = json.approval_key;
  approvalKeyIssuedAt = Date.now();
  console.log('[approval_key] 발급 완료');
  return approvalKey;
}

const APPROVAL_KEY_REFRESH_MS = 12 * 60 * 60 * 1000;
// 2026-09-15: 이 타이머는 프로세스 시작 시각 기준 12시간마다 도는데, 재발급 후
// reconnectKisWs()가 소켓을 끊고 다시 붙으면서 등록해 둔 종목 전체를 해제→재등록
// 한다(현재 최대 36종목 = 프레임 72개). 그 재연결 사이 수 초 동안은 실시간 시세가
// 끊겨 상따 손절 판정이 멈추고, 재등록 폭주는 승인키 단위 실시간 등록 한도에도
// 부담이다. 장중(KST 08:30~15:45)에는 건너뛰고 다음 주기로 미룬다 —
// approval_key는 하루 단위 유효라 반나절 미뤄도 문제없고, 어차피 소켓이 실제로
// 끊기면 connectKisWs()의 자동 재연결이 따로 처리한다.
const APPROVAL_REFRESH_SKIP_FROM = 8 * 60 + 30;   // 08:30 KST
const APPROVAL_REFRESH_SKIP_TO   = 15 * 60 + 45;  // 15:45 KST
setInterval(() => {
  const m = kstMinutesNow();
  if (m >= APPROVAL_REFRESH_SKIP_FROM && m <= APPROVAL_REFRESH_SKIP_TO) {
    console.log('[approval_key] 장중이라 정기 재발급 보류 — 다음 주기에 재시도');
    return;
  }
  console.log('[approval_key] 정기 재발급 + 웹소켓 재연결');
  issueApprovalKey()
    .then(() => reconnectKisWs())
    .catch(err => console.error('[approval_key] 재발급 실패:', err.message));
}, APPROVAL_KEY_REFRESH_MS);

// ----------------------------------------------------------------------------
// 2) KIS 웹소켓 연결 + 구독 관리 (구독 대상 = 보유 종목 ∪ 프론트엔드 요청 종목)
// ----------------------------------------------------------------------------
// 2026-09-15: KIS 실시간 등록 한도(승인키당 41건)를 코드로 강제한다. 오늘 장중
// 로그에 "MAX SUBSCRIBE OVER"가 실제로 찍혔음 — 시세(H0STCNT0)와 프로그램매매
// (H0STPGM0)가 같은 슬롯을 나눠 쓰는데, 상따 후보 30 + 프로그램매매 + 전략성과
// 보유분을 합치면 한도를 넘는다. 넘으면 초과분이 조용히 등록 실패하므로(= 그
// 종목은 시세가 안 와서 진입·청산 판정 자체가 안 됨) 예산을 정해 잘라야 한다.
// 우선순위: 상따 보유(청산 판단 필수) → 전략성과 보유 → 프론트 요청 → 상따 후보.
// 시세는 진입·청산 판정의 생명줄이라 프로그램매매보다 항상 우선한다. 특히 보유
// 종목의 시세가 끊기면 손절 자체가 불가능해지므로, 보유·프론트요청 종목은 한도
// 계산과 무관하게 먼저 확보하고 후보를 남은 예산만큼 채운다.
// 한도는 KIS가 직접 알려준 값으로 확인됐다 — 42건에서 "MAX SUBSCRIBE OVER"가
// 나고 38건에서는 정상이었다(2026-09-15 실측). 다만 한도는 "승인키 기준"이라
// ① 재배포 시 구/신 인스턴스가 잠깐 겹치는 구간, ② 사용자가 같은 계정으로 HTS·MTS
// 실시간 시세를 볼 때 이 몫까지 함께 소모될 수 있어, 41에 딱 맞추지 않고 여유를 둔다.
const KIS_SUB_SLOT_LIMIT = 36;
// 2026-11-13: 상따·전략성과 보유 종목은 구독 대상에서 제외(사용자 요청 — 실시간 시세는 프론트가 보는 화면에만 쓴다).
// 프론트 요청 종목을 우선순위(매매 화면 → 최근 활동 접속 → 화면 순위)로 한도 안에서 배분하고, 넘친 종목은 REST 폴링으로 대체한다.
let _subTrimLoggedAt = 0;
// trade 모듈은 파일 아래쪽에서 만들어지므로 호출 시점에 확인한다(장 시간 밖에는 구독하지 않음)
let _tradeHeld = new Set();   // 마지막으로 확인한 매매 보유·미체결 종목(틱 훅에서 빠르게 거르는 용도)
function tradeHeldCodes() {
  try { _tradeHeld = (typeof trade === 'undefined' || !trade || !trade.heldCodes || !pollWindowOpen()) ? new Set() : trade.heldCodes(); } catch (_) { _tradeHeld = new Set(); }
  return _tradeHeld;
}
/* ── 체결 틱으로 매매 엔진 깨우기(2026-11-13) ──
   보유 종목 틱이 손절선·익절가·트레일링 발동선에 닿으면 그 종목만 즉시 점검(엔진의 5초 루프와 같은 코드, REST 시세로 판정).
   틱 가격으로 직접 주문하지 않음. 엔진 쪽에서 2초 간격·장중 정상 동작·마감 정리 시간을 지킴 */
const _tickHook = require('./kick').createTickHook({
  held: () => _tradeHeld,
  watchLines: code => (typeof trade !== 'undefined' && trade && trade.watchLines) ? trade.watchLines(code) : [],
  kick: (eng, code) => trade.kick(eng, code),
  log: m => console.log(m),
});
const _kickStat = _tickHook.stat;
function tradeTickHook(code, price, nowMs) { _tickHook.onTick(code, price, nowMs); }
setInterval(() => { try { reconcileKisSubscriptions(); } catch (_) {} }, 15000);   // 체결·청산으로 보유 종목이 바뀌면 구독도 따라가게
function wantedCodes() {
  const list = [...wsClients].map(c => ({ codes: c.subscribedCodes, hi: c.subHi || new Set(), rank: c.subRank || new Map(), lastActive: c.lastActive || 0 }));
  // 2026-11-13: 실제·가상 매매(스탑·트레일링 감시) 보유 종목 + 미체결 주문 종목은 화면 요청과 무관하게 항상 최우선으로 구독한다
  const held = tradeHeldCodes();
  if (held.size) list.unshift({ codes: held, hi: held, rank: new Map([...held].map((c, i) => [c, i])), lastActive: Number.MAX_SAFE_INTEGER });
  _subAlloc = allocateSubs(list, KIS_SUB_SLOT_LIMIT);
  if (_subAlloc.polled.size) {
    const nowMs = Date.now();
    if (nowMs - _subTrimLoggedAt > 5 * 60 * 1000) {
      _subTrimLoggedAt = nowMs;
      console.warn(`[구독] 한도 초과 ${_subAlloc.polled.size}종목은 멀티시세 폴링으로 대체 — 실시간 ${_subAlloc.ws.size} / 한도 ${KIS_SUB_SLOT_LIMIT}`);
    }
  }
  return _subAlloc.ws;
}
// 각 접속에 "실시간(웹소켓) / 폴링" 구분을 알려준다 — 바뀐 경우에만 보냄
function notifySubStatus() {
  for (const c of wsClients) {
    if (c.readyState !== WebSocket.OPEN) continue;
    const live = [], polled = [];
    for (const code of c.subscribedCodes) (kisWsReady && currentKisSubs.has(code) ? live : polled).push(code);
    const msg = JSON.stringify({ type: 'subStatus', live, polled });
    if (c._subStat === msg) continue;
    c._subStat = msg;
    try { c.send(msg); } catch (_) {}
  }
}
// 넘친 종목(또는 KIS 웹소켓이 끊긴 동안 전체)을 멀티시세로 7초마다 조회해 같은 price 메시지로 내려보낸다
const SUB_POLL_MS = 7000, SUB_POLL_MAX = 90;   // 멀티시세 1회 30종목 → 최대 3회/7초
async function pollOverflowQuotes() {
  if (!pollWindowOpen()) return;
  const req = new Set(); for (const c of wsClients) for (const code of c.subscribedCodes) req.add(code);
  const codes = [...req].filter(code => !(kisWsReady && currentKisSubs.has(code))).slice(0, SUB_POLL_MAX);
  if (!codes.length) return;
  try {
    for (let i = 0; i < codes.length; i += 30) {
      const out = await fetchMultiPrice(codes.slice(i, i + 30));
      for (const o of out) {
        const p = multiRowToPayload(o, v => safeNum(v, null));
        if (!p || (kisWsReady && currentKisSubs.has(p.code))) continue;
        lastPrice.set(p.code, p);
        broadcastToSubscribers(p.code, p);
      }
    }
    _subPoll.at = Date.now(); _subPoll.n = codes.length; _subPoll.err = null;
  } catch (e) { _subPoll.err = e.message; }
}
setInterval(() => { pollOverflowQuotes().catch(() => {}); }, SUB_POLL_MS);

// 실제 사용 중인 슬롯을 주기적으로 확인 — wantedCodes()의 예산이 제대로
// 동작하는지(그리고 한도가 41이 맞는지) 로그로 검증할 수 있게 남겨둔다.
let _subSlotWarnedAt = 0;
function warnIfSubSlotsTight() {
  const used = currentKisSubs.size;
  if (used < KIS_SUB_SLOT_LIMIT - 3) return;
  const nowMs = Date.now();
  if (nowMs - _subSlotWarnedAt < 5 * 60 * 1000) return; // 5분에 한 번만
  _subSlotWarnedAt = nowMs;
  console.warn(`[구독] 실시간 등록 슬롯 ${used}/${KIS_SUB_SLOT_LIMIT} 사용 중`);
}

const KIS_UNSUB_GRACE_MS = 20000;   // 필요 없어진 종목의 KIS 해지 유예(순위 출렁임·화면 왕복 시 해지/재등록 반복 방지)
const _unwantedAt = new Map();
let _unsubTimer = null;
function reconcileKisSubscriptions() {
  const want = wantedCodes();
  const plan = planReconcile(currentKisSubs, want, _unwantedAt, Date.now(), KIS_SUB_SLOT_LIMIT, KIS_UNSUB_GRACE_MS);
  for (const code of plan.remove) {   // 자리를 먼저 비운 뒤 등록
    currentKisSubs.delete(code);
    sendKisSubscribe(code, false);
    lastPrice.delete(code);
    console.log('[구독 해제]', code);
  }
  for (const code of plan.add) {
    currentKisSubs.add(code);
    sendKisSubscribe(code, true);
    console.log('[구독 추가]', code);
  }
  clearTimeout(_unsubTimer); _unsubTimer = null;
  if (plan.nextAt) _unsubTimer = setTimeout(reconcileKisSubscriptions, Math.max(500, plan.nextAt - Date.now() + 200));
  warnIfSubSlotsTight();
  notifySubStatus();
}

// 2026-12-12: 연결 관리는 kis-ws-conn.js로 옮김(12/9 서버 다운 원인 수정 — 그 파일 주석 참고).
const kisConn = require('./kis-ws-conn').createKisConn({
  WebSocket,
  url: KIS_WS_URL,
  onSocket: (ws) => { kisWs = ws; kisWsReady = false; },
  onOpen: () => {
    console.log('[KIS WS] 연결됨');
    kisWsReady = true;
    reconnectAttempt = 0;
    currentKisSubs.clear();          // 새 연결이라 KIS 쪽엔 아무것도 등록 안 된 상태
    reconcileKisSubscriptions();
  },
  onMessage: (raw) => handleKisMessage(raw.toString('utf-8')),
  onClose: (code, reason) => {
    kisWsReady = false;
    notifySubStatus();   // 끊긴 동안은 전 종목 폴링으로 대체된다는 것을 화면에 알림
    console.warn(`[KIS WS] 연결 종료 (code=${code}, reason=${reason}) — 재연결 예약`);
  },
});

function connectKisWs() { kisConn.connect(); }

function reconnectKisWs() { kisConn.reconnect(500); }

// tr_type: '1' = 등록(구독), '2' = 해지.
function sendKisSubscribe(code, subscribe, trId = 'H0STCNT0') {
  if (!kisWsReady || !approvalKey || !kisConn.isOpen()) return;
  const msg = {
    header: {
      approval_key: approvalKey,
      custtype: 'P',
      tr_type: subscribe ? '1' : '2',
      'content-type': 'utf-8',
    },
    body: { input: { tr_id: trId, tr_key: code } },
  };
  kisConn.send(JSON.stringify(msg));
}

const F_CODE = 0, F_TIME = 1, F_PRICE = 2, F_SIGN = 3, F_DIFF = 4, F_RATE = 5;
// H0STCNT0(주식체결) 전체 필드 — 화면용 체결강도·체결량·누적 거래량/대금 (KIS 공식 필드 순서).
const F_HIGH = 8, F_CNTG_VOL = 12, F_ACML_AMT = 14, F_CTTR = 18;
const F_ACML_VOL = 13, F_CCLD_DVSN = 21;   // 누적거래량 · 체결구분(1 매수 · 5 매도 · 3 장전)


// ----------------------------------------------------------------------------
// 3-A2) KIS REST 공용 호출 — 속도 제한·토큰·순위 조회(실시간 화면·매매 감시가 함께 씀)
// ----------------------------------------------------------------------------
// 2026-12-12: 옛 상따(전략성과2) 후보 발굴·가상매매 엔진은 사용 중단으로 삭제(자료는 DB archive 스키마에 보관).
// 2026-09-15: 70ms(≈14건/초) → 200ms(5건/초).
// KIS의 "초당 20건"은 프로세스가 아니라 **앱키 단위** 한도다. 이 릴레이는 장중
// 내내 떠 있고, 같은 앱키로 GitHub Actions 수집 워크플로(03_daily_collect.py 등)가
// 12건/초로 돌기 때문에 둘이 겹치면 합산이 한도를 넘는다. 릴레이가 실제로 쓰는
// 양은 SCAN 2건/분 + 간헐적 시세조회뿐이라 5건/초로 낮춰도 손해가 없고,
// 배치(12) + 릴레이(5) = 17건/초로 한도 안에 들어온다.
const KIS_REST_RATE_MIN_INTERVAL_MS = 200; // 초당 5회
/* 2026-11-16: 예전 구현은 동시에 들어온 호출이 같은 시간만 기다리고 한꺼번에 나가는 버스트가 있었다 → 호출마다 자기 차례를 즉시 예약(kis-throttle.js) */
const KIS_THROTTLE = require('./kis-throttle');
const _kisThrottle = KIS_THROTTLE.createThrottle({ intervalMs: KIS_REST_RATE_MIN_INTERVAL_MS });
const kisStats = KIS_THROTTLE.createStats({ log: m => console.log(m) });
setInterval(() => { try { kisStats.flush(); } catch (_) {} }, 15000).unref();
/* 우선순위 0 = 가상·실전매매 감시 / 1 = 자동매매(1조↑ 후보 풀·보조지표) / 2 = 화면 조회(기본). 호출 경로는 AsyncLocalStorage 로 전달 */
const _kisPrio = new (require('async_hooks').AsyncLocalStorage)();
async function kisRestThrottle(prio) { return _kisThrottle.wait(prio != null ? prio : (_kisPrio.getStore() != null ? _kisPrio.getStore() : 2)); }
/* 2026-11-16: 옛 전략성과1·2(스윙·상따) 감시는 완전 중지 — 다시 켜려면 Render 환경변수 LEGACY_STRATEGY_MONITOR=1 (KIS 호출·구독 용량을 매매 감시에 우선 배분) */
const LEGACY_STRATEGY_MONITOR = process.env.LEGACY_STRATEGY_MONITOR === '1';

let kisAccessToken = null;
let kisAccessTokenExpiresAt = 0; // ms epoch

// KIS REST API(tr_id 기반 시세/랭킹 조회)용 access_token. approval_key(웹소켓
// 전용, /oauth2/Approval)와는 별개 발급 경로(/oauth2/tokenP)라 따로 관리합니다.
// 앱키당 발급 빈도 제한이 있어 만료 10분 전까지는 재사용합니다(기본 유효기간 24시간).
// 2026-09-15: KIS 접근토큰 발급은 "1분당 1회" 제한이 있는데, 토큰 캐시가 빈
// 상태(서버 재시작 직후)에서 두 곳이 동시에 이 함수를 부르면 각자 발급을 시도해
// 한쪽이 403 EGW00133("접근토큰 발급 잠시 후 다시 시도하세요")으로 실패했다.
// SCAN이 등락률순위·거래대금순위를 병렬 호출하도록 바뀌면서 실제로 발생
// (재시작 직후 거래대금순위 조회가 매번 실패). 발급 요청을 하나로 모아
// 동시 호출자가 같은 Promise를 기다리게 한다.
// 2026-09-15: 여기에 더해 **Supabase kis_token 테이블 공유 캐시**를 먼저 본다.
// 이 서버는 Render 무료 플랜이라 인스턴스가 수시로 교체되는데, 그때마다 새로
// 발급받으면 같은 분에 도는 GitHub Actions 수집 워크플로와 충돌해 한쪽이
// EGW00133으로 막힌다. 토큰은 24시간 유효하므로 한 곳에 저장해 나눠 쓴다.
// 테이블이 없거나(마이그레이션 전) service_role 키가 없으면 조용히 기존 방식
// (직접 발급)으로 폴백한다 — 이 변경만으로 서버가 못 뜨는 일은 없다.
const KIS_TOKEN_MIN_REMAIN_MS = 30 * 60 * 1000;
const KIS_TOKEN_CACHE_PATH = 'kis_token?key_name=eq.default';

async function readSharedKisToken() {
  if (!SUPABASE_SERVICE_KEY) return null;
  try {
    const res = await fetch(`${SUPABASE_URL}/rest/v1/${KIS_TOKEN_CACHE_PATH}&select=access_token,expires_at`, {
      headers: { apikey: SUPABASE_SERVICE_KEY, Authorization: `Bearer ${SUPABASE_SERVICE_KEY}` },
    });
    if (!res.ok) return null;                 // 404(테이블 없음) 포함 — 캐시 없이 진행
    const rows = await res.json();
    if (!Array.isArray(rows) || !rows.length) return null;
    const exp = Date.parse(rows[0].expires_at);
    if (!Number.isFinite(exp) || exp - Date.now() < KIS_TOKEN_MIN_REMAIN_MS) return null;
    return { token: rows[0].access_token, expiresAt: exp };
  } catch (_) {
    return null;
  }
}

async function writeSharedKisToken(token, expiresAt) {
  if (!SUPABASE_SERVICE_KEY) return;
  try {
    const res = await fetch(`${SUPABASE_URL}/rest/v1/kis_token`, {
      method: 'POST',
      headers: {
        apikey: SUPABASE_SERVICE_KEY,
        Authorization: `Bearer ${SUPABASE_SERVICE_KEY}`,
        'content-type': 'application/json',
        Prefer: 'resolution=merge-duplicates,return=minimal',
      },
      body: JSON.stringify({
        key_name: 'default',
        access_token: token,
        expires_at: new Date(expiresAt).toISOString(),
        issued_at: new Date().toISOString(),
        issued_by: 'relay-server',
        updated_at: new Date().toISOString(),
      }),
    });
    if (!res.ok) console.warn(`[KIS토큰] 공유 캐시 저장 실패: ${res.status}`);
  } catch (err) {
    console.warn('[KIS토큰] 공유 캐시 저장 실패:', err.message);
  }
}

let _kisTokenInFlight = null;
async function getKisRestToken() {
  if (kisAccessToken && Date.now() < kisAccessTokenExpiresAt - 10 * 60 * 1000) return kisAccessToken;
  if (_kisTokenInFlight) return _kisTokenInFlight;
  _kisTokenInFlight = (async () => {
    const cached = await readSharedKisToken();
    if (cached) {
      kisAccessToken = cached.token;
      kisAccessTokenExpiresAt = cached.expiresAt;
      console.log(`[KIS토큰] 공유 캐시 재사용 (남은 ${((cached.expiresAt - Date.now()) / 3600000).toFixed(1)}시간)`);
      return kisAccessToken;
    }
    // 직접 발급. EGW00133("앱키당 1분 1회")에 걸리면 다른 소비자(수집 워크플로)가
    // 방금 받아간 것이므로, 그쪽이 공유 캐시에 써 줄 때까지 짧게 기다렸다 다시 본다.
    for (let attempt = 1; attempt <= 3; attempt++) {
      const res = await fetch(`${KIS_REST_BASE}/oauth2/tokenP`, {
        method: 'POST',
        headers: { 'content-type': 'application/json; utf-8' },
        body: JSON.stringify({ grant_type: 'client_credentials', appkey: KIS_APP_KEY, appsecret: KIS_APP_SECRET }),
      });
      const json = await res.json().catch(() => ({}));
      if (res.ok && json.access_token) {
        kisAccessToken = json.access_token;
        kisAccessTokenExpiresAt = Date.now() + (Number(json.expires_in) || 86400) * 1000;
        console.log('[KIS토큰] 신규 발급 완료 — 공유 캐시에 저장');
        await writeSharedKisToken(kisAccessToken, kisAccessTokenExpiresAt);
        return kisAccessToken;
      }
      const detail = `${res.status} ${JSON.stringify(json).slice(0, 200)}`;
      if (attempt === 3) throw new Error(`KIS REST 토큰 발급 실패: ${detail}`);
      console.warn(`[KIS토큰] 발급 실패 (${attempt}/3) ${detail} — 공유 캐시를 다시 확인합니다`);
      await new Promise(r => setTimeout(r, 15000));
      const retryCached = await readSharedKisToken();
      if (retryCached) {
        kisAccessToken = retryCached.token;
        kisAccessTokenExpiresAt = retryCached.expiresAt;
        console.log('[KIS토큰] 대기 중 다른 소비자가 저장한 토큰을 받았습니다');
        return kisAccessToken;
      }
    }
    throw new Error('KIS REST 토큰 발급 실패');
  })();
  try {
    return await _kisTokenInFlight;
  } finally {
    _kisTokenInFlight = null; // 실패 시 다음 호출이 다시 시도할 수 있게 항상 해제
  }
}

function kisRestHeaders(token, trId, trCont) {
  return {
    ...(trCont ? { tr_cont: trCont } : {}),   // 연속 조회(다음 페이지)
    'content-type': 'application/json; charset=utf-8',
    authorization: `Bearer ${token}`,
    appkey: KIS_APP_KEY,
    appsecret: KIS_APP_SECRET,
    tr_id: trId,
    custtype: 'P',
  };
}

function safeNum(v, d = 0) {
  if (v == null) return d;
  const s = String(v).replace(/,/g, '').trim();
  if (s === '' || s === '-') return d;
  const n = Number(s);
  return Number.isFinite(n) ? n : d;
}


// FHPST01700000 (국내주식 등락률 순위, 상승율순) — SCAN 단계 전용. 거래대금순위가
// 아니라 등락률순위를 쓰는 이유는 archive/scripts/66_intraday_candidates.py 상단 주석 참고
// (시가총액 큰 종목이 거래대금 상위를 독점하는 문제를 피하기 위함).
// 2026-09-10: 5.0% 기준으로는 09:15~정오까지 KIS 등락률순위 응답이 계속
// 0건이라(로그 확인 결과 오류가 아니라 "조건 만족 종목 없음"으로 판단됨),
// 상따가 데이 트레이딩인 점을 감안해 3.0%로 낮춤. stageScan()의 진단
// 로그(바로 아래 ranked.length===0 분기)로 이후에도 0건이 반복되는지
// 계속 관찰 가능.
const SCAN_MIN_CHANGE_PCT = 3.0, SCAN_MIN_PRICE = 1000, SCAN_MIN_VOL = 10000;

// 2026-09-10: SCAN이 상위 15개를 고를 때 "등락률 단순 내림차순" 대신 "무게
// (weight = 등락률 × 누적거래량 ÷ 상장주식수)" 기준으로 재정렬하기 위한
// 상장주식수 캐시 — sql/01_schema.sql의 daily_price.weight_per_share, 그리고
// stagePreMarket()의 "무게상위" 후보 선정과 동일한 공식(사용자 제안, 2026-09-10).
// 시총 큰 종목이 절대 거래대금만으로 상위를 독점하지 않고, 유통물량 대비
// 실제로 활발히 도는 종목을 우선시함. stocks 테이블이 전체 상장종목(2,774+개)
// 기준이라 SCAN이 훑는 전체 시장 종목을 대부분 커버함. 서버 시작 시 1회 로드
// (상장주식수는 증자/분할 외엔 거의 안 바뀌므로 재배포 시마다 새로 읽는 것으로
// 충분 — 이 서비스가 코드 수정 때마다 자주 재배포되는 걸 감안하면 오히려 자주
// 갱신되는 편).
const listedSharesMap = new Map(); // code -> 상장주식수(주)
async function loadListedSharesCache() {
  try {
    const rows = await sbGet('stocks?select=code,listed_shares&listed_shares=not.is.null');
    rows.forEach(r => listedSharesMap.set(r.code, Number(r.listed_shares)));
    console.log(`[상장주식수] 캐시 로드 완료: ${listedSharesMap.size}종목`);
  } catch (err) {
    console.error('[상장주식수] 캐시 로드 실패:', err.message);
  }
}

// 2026-09-15: FID_TRGT_CLS_CODE를 9자리로 고친 뒤에도 하루 종일 rt_cd='0' + output
// 0건이 반복됐음(Render 로그로 확인 — 같은 시각 다른 앱에서는 +29%대 급등주가
// 20종목 넘게 있었음). 남은 유력 원인은 "상한값을 빈 문자열로 보내는 것"이다.
// KIS 공식 샘플(fluctuation())은 등락비율을 rate1="0"(하한)/rate2="100"(상한)으로
// 넣고 가격·거래량은 아예 공백으로 두며, 대상/제외 구분은 한 자리 "0"을 쓴다.
// 상한을 ''로 보냈을 때 KIS가 이를 0으로 해석하면 조회구간이 [3, 0] / [1000, 0]이
// 되어 "정상 응답 + 0건"이 나온다 — 지금 증상과 정확히 일치.
// 대응: (1) 서버측 필터를 전부 끄고 등락률·가격·거래량 필터는 stageScan()에서
// 우리가 직접 적용, (2) 조합 하나만 믿지 않고 프리셋을 순서대로 시도해 행이 오는
// 조합을 찾으면 그 인덱스를 기억해 다음부터 바로 씀, (3) 0건이어도 msg1을 남겨
// KIS가 뭐라고 답하는지 확인 가능하게 함.
const RANK_PARAM_PRESETS = [
  // ① 공식 샘플 그대로 — 필터 없음, 한 자리 대상코드
  { label: '공식샘플(필터없음)', rate1: '0', rate2: '100', price1: '', price2: '', vol: '', trgt: '0', exls: '0' },
  // ② 필터 없음 + 9자리 대상코드(기존 방식의 대상코드 유지)
  { label: '필터없음+9자리대상', rate1: '0', rate2: '100', price1: '', price2: '', vol: '', trgt: '111111111', exls: '0000000000' },
  // ③ 모든 선택 필드를 공백으로 (상한 자체를 안 보냄)
  { label: '전필드공백', rate1: '', rate2: '', price1: '', price2: '', vol: '', trgt: '0', exls: '0' },
  // ④ 기존 방식(하한만 지정) — 혹시 이게 맞았다면 그대로 살아남도록 마지막에 남겨둠
  { label: '기존(하한만지정)', rate1: String(SCAN_MIN_CHANGE_PCT), rate2: '', price1: String(SCAN_MIN_PRICE), price2: '', vol: String(SCAN_MIN_VOL), trgt: '111111111', exls: '0000000000' },
];
let _rankPresetIdx = 0;          // 마지막으로 성공한 프리셋(행이 왔던 조합)
let _rankPresetProbedAt = 0;     // 프리셋 전수 탐색을 마지막으로 돌린 시각

function buildRankParams(p, sort = '0', iscd = '0000') {
  return new URLSearchParams({
    FID_COND_MRKT_DIV_CODE: 'J', FID_COND_SCR_DIV_CODE: '20170', FID_INPUT_ISCD: iscd,
    FID_RANK_SORT_CLS_CODE: sort, FID_INPUT_CNT_1: '0', FID_PRC_CLS_CODE: '0',
    FID_INPUT_PRICE_1: p.price1, FID_INPUT_PRICE_2: p.price2,
    FID_VOL_CNT: p.vol, FID_TRGT_CLS_CODE: p.trgt,
    FID_TRGT_EXLS_CLS_CODE: p.exls, FID_DIV_CLS_CODE: '0',
    FID_RSFL_RATE1: p.rate1, FID_RSFL_RATE2: p.rate2,
  });
}

// 한 프리셋으로 1회 호출 — {rows, msg} 반환(실패 시 rows=null).
async function callChangeRateRank(preset, sort = '0', iscd = '0000') {
  await kisRestThrottle();
  try {
    const token = await getKisRestToken();
    const res = await fetch(`${KIS_REST_BASE}/uapi/domestic-stock/v1/ranking/fluctuation?${buildRankParams(preset, sort, iscd)}`, {
      headers: kisRestHeaders(token, 'FHPST01700000'),
    });
    if (!res.ok) { console.warn(`[순위조회] 등락률순위 응답코드 ${res.status} (${preset.label}) — 스킵`); return { rows: null, msg: `HTTP ${res.status}` }; }
    const json = await res.json();
    if (json.rt_cd !== '0') { console.warn(`[순위조회] 등락률순위 rt_cd=${json.rt_cd} msg=${json.msg1} (${preset.label})`); return { rows: null, msg: json.msg1 }; }
    const list = json.output || json.output2 || json.output1 || [];
    return { rows: list, msg: json.msg1 || '' };
  } catch (err) {
    console.error(`[순위조회] 등락률순위 조회 실패 (${preset.label}):`, err.message);
    return { rows: null, msg: err.message };
  }
}

// 하락률 순위(FID_RANK_SORT_CLS_CODE=1) — 필터 없는 프리셋 ①→③ 순으로 시도(상승률 쪽에서 검증된 조합)
async function fetchFallRateRank(limit = 30, iscd = '0000') {
  for (const i of [0, 2, 1]) {
    const r = await callChangeRateRank(RANK_PARAM_PRESETS[i], '1', iscd);
    if (r.rows && r.rows.length) return r.rows.slice(0, limit);
  }
  return [];
}
async function fetchChangeRateRank(limit = 30, iscd = '0000') {
  // 먼저 "지난번에 통했던" 프리셋으로 1회 시도 — 정상 상황에선 여기서 끝난다.
  const primary = RANK_PARAM_PRESETS[_rankPresetIdx];
  const first = await callChangeRateRank(primary, '0', iscd);
  if (first.rows && first.rows.length) return first.rows.slice(0, limit);
  // 2026-09-15: rows===null은 "호출 자체가 실패"(토큰 403·HTTP 오류·네트워크)이지
  // "조건 만족 종목 0건"이 아니다. 둘을 구분하지 않으면 재배포 직후 토큰 분당
  // 1회 제한에 걸린 순간을 파라미터 문제로 오인해 프리셋 탐색을 돌리고, 심하면
  // 잘 되던 프리셋을 엉뚱한 것으로 바꿔버릴 수 있다(실제로 오늘 그 로그가 찍힘).
  // 호출 실패는 그냥 이번 주기를 건너뛰고 다음 1분 뒤에 재시도한다.
  if (first.rows === null) {
    console.warn(`[순위조회] 등락률순위 호출 실패 (${primary.label}) — 파라미터 문제가 아니므로 프리셋 탐색 없이 다음 주기 재시도: ${first.msg}`);
    return [];
  }

  // 0건이면 다른 프리셋을 훑어본다. 매분 전수 탐색하면 KIS 호출량이 늘어나므로
  // 10분에 한 번만 탐색하고, 그 사이에는 기본 프리셋 결과(0건)를 그대로 쓴다.
  const nowMs = Date.now();
  if (nowMs - _rankPresetProbedAt < 10 * 60 * 1000) {
    console.warn(`[순위조회] 등락률순위 0건 (${primary.label}) msg1="${first.msg}" — 프리셋 재탐색은 10분 간격으로만 수행`);
    return [];
  }
  _rankPresetProbedAt = nowMs;
  console.warn(`[순위조회] 등락률순위 0건 (${primary.label}) msg1="${first.msg}" — 파라미터 프리셋 전수 탐색 시작`);
  for (let i = 0; i < RANK_PARAM_PRESETS.length; i++) {
    if (i === _rankPresetIdx) continue;
    const p = RANK_PARAM_PRESETS[i];
    const r = await callChangeRateRank(p);
    console.log(`[순위조회] 프리셋 시도 [${p.label}] → ${r.rows ? r.rows.length + '건' : '호출실패(파라미터 무관)'} msg1="${r.msg}"`);
    if (r.rows && r.rows.length) {
      _rankPresetIdx = i;
      console.log(`[순위조회] 파라미터 프리셋 확정: [${p.label}] — 이후 이 조합을 사용`);
      return r.rows.slice(0, limit);
    }
  }
  console.warn('[순위조회] SCAN: 모든 파라미터 프리셋에서 0건 — 거래대금순위(보조 소스)로 대체 시도');
  return [];
}

// ── SCAN 보조 소스: 거래량/거래대금 순위 (FHPST01710000) ─────────────────────
// 2026-09-15: 신규 종목 유입 경로가 등락률순위 하나뿐이라 그 API가 죽으면 하루
// 종일 전날 대형주만 남는 단일 장애점이었음(오늘이 그 상태). 거래대금 순위를
// 병행해 한쪽이 0건이어도 다른 쪽으로 후보가 들어오게 한다.
async function fetchVolumeRank(limit = 30, iscd = '0000') {
  await kisRestThrottle();
  try {
    const token = await getKisRestToken();
    const params = new URLSearchParams({
      FID_COND_MRKT_DIV_CODE: 'J', FID_COND_SCR_DIV_CODE: '20171', FID_INPUT_ISCD: iscd,
      FID_DIV_CLS_CODE: '0',
      FID_BLNG_CLS_CODE: '3',            // 3: 거래금액순
      FID_TRGT_CLS_CODE: '0', FID_TRGT_EXLS_CLS_CODE: '0',
      FID_INPUT_PRICE_1: '', FID_INPUT_PRICE_2: '', FID_VOL_CNT: '', FID_INPUT_DATE_1: '',
    });
    const res = await fetch(`${KIS_REST_BASE}/uapi/domestic-stock/v1/quotations/volume-rank?${params}`, {
      headers: kisRestHeaders(token, 'FHPST01710000'),
    });
    if (!res.ok) { console.warn(`[순위조회] 거래대금순위 응답코드 ${res.status} — 스킵`); return []; }
    const json = await res.json();
    if (json.rt_cd !== '0') { console.warn(`[순위조회] 거래대금순위 rt_cd=${json.rt_cd} msg=${json.msg1}`); return []; }
    const list = json.output || json.output1 || [];
    if (!list.length) console.warn(`[순위조회] 거래대금순위 0건 — msg1="${json.msg1 || ''}"`);
    return list.slice(0, limit);
  } catch (err) {
    console.error('[순위조회] 거래대금순위 조회 실패:', err.message);
    return [];
  }
}

// 2026-09-16: KRX 휴장일. 2026-10-25부터 단일 출처는 저장소의 .github/holidays.txt 입니다 — 서버가 시작할 때와
// 6시간마다 GitHub raw에서 읽어 아래 Set을 갱신하고, 읽기에 실패하면 이 안에 적어 둔 값(폴백)을 그대로 씁니다.
// (폴백도 holidays.txt와 같게 맞춰 두세요. 2027 값은 예상치라 KRX 공지와 대조 필요)
const KRX_HOLIDAYS = new Set([
  '2026-01-01', '2026-02-16', '2026-02-17', '2026-02-18', '2026-03-02',
  '2026-05-01', '2026-05-05', '2026-05-25', '2026-06-03', '2026-07-17',
  '2026-08-17', '2026-09-24', '2026-09-25', '2026-10-05', '2026-10-09',
  '2026-12-25', '2026-12-31',
  '2027-01-01', '2027-02-05', '2027-02-08', '2027-03-01', '2027-05-05', '2027-05-13',
  '2027-08-16', '2027-09-14', '2027-09-15', '2027-09-16', '2027-10-04', '2027-10-11',
  '2027-12-27', '2027-12-31',
]);
const KRX_HOLIDAYS_URL = 'https://raw.githubusercontent.com/bjkim-pixel/stock-radar-data/main/.github/holidays.txt';
async function refreshKrxHolidays() {
  try {
    const r = await fetch(KRX_HOLIDAYS_URL);
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const found = (await r.text()).split('\n').map(l => l.replace(/#.*/, '').trim()).filter(l => /^\d{4}-\d{2}-\d{2}$/.test(l));
    if (found.length < 10) throw new Error('목록이 비정상적으로 짧음(' + found.length + ')');
    KRX_HOLIDAYS.clear(); found.forEach(d => KRX_HOLIDAYS.add(d));
    console.log(`[휴장일] holidays.txt에서 ${found.length}일 갱신`);
  } catch (e) {
    console.warn('[휴장일] 갱신 실패 — 기존 값 유지:', e.message);
  }
}
refreshKrxHolidays();
setInterval(refreshKrxHolidays, 6 * 3600 * 1000);


function kstMinutesNow() {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: KST_TZ, hour: '2-digit', minute: '2-digit', hour12: false,
  }).formatToParts(new Date());
  const h = +parts.find(p => p.type === 'hour').value;
  const m = +parts.find(p => p.type === 'minute').value;
  return h * 60 + m;
}


// service_role 키로 쓰기 + INSERT 결과 반환(대기 중인 id를 바로 알아야 해서
// 기존 sbWrite의 Prefer:return=minimal 대신 return=representation 사용).
async function sbWriteReturning(path, method, body) {
  if (!SUPABASE_SERVICE_KEY) throw new Error('SUPABASE_SERVICE_KEY 미설정');
  const res = await fetch(`${SUPABASE_URL}/rest/v1/${path}`, {
    method,
    headers: {
      apikey: SUPABASE_SERVICE_KEY,
      Authorization: `Bearer ${SUPABASE_SERVICE_KEY}`,
      'content-type': 'application/json',
      Prefer: 'return=representation',
    },
    body: body != null ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`${method} ${path} ${res.status} ${await res.text().catch(() => '')}`);
  return res.json();
}


function handleKisMessage(text) {
  if (text[0] === '{') {
    let json;
    try { json = JSON.parse(text); } catch (_) { return; }
    const trId = json.header && json.header.tr_id;
    if (trId === 'PINGPONG') {
      kisConn.send(text);
      return;
    }
    if (json.body && json.body.rt_cd && json.body.rt_cd !== '0') {
      console.warn('[KIS WS] 구독 응답 에러:', json.body.msg1 || json);
    }
    return;
  }

  const parts = text.split('|');
  if (parts.length < 4) return;
  const [encFlag, trId, countStr, dataStr] = parts;
  if (trId !== 'H0STCNT0') return;

  const count = parseInt(countStr, 10) || 1;
  const fields = dataStr.split('^');
  const perRecord = Math.floor(fields.length / count);
  if (perRecord <= 0) return;

  for (let i = 0; i < count; i++) {
    const rec = fields.slice(i * perRecord, (i + 1) * perRecord);
    const code = rec[F_CODE];
    if (!code) continue;
    const price = Number(rec[F_PRICE]);
    const rate = Number(rec[F_RATE]);
    if (!Number.isFinite(price)) continue;

    const dayHigh = trackDayHighLow(code, price); // 보유 종목이면 당일 고가/저가를 틱마다 갱신(트레일링·화면표시 공용)
    const tickNow = Date.now();

    const payload = {
      type: 'price',
      code,
      price,
      changePct: Number.isFinite(rate) ? rate : null,
      sign: rec[F_SIGN] || null,
      time: rec[F_TIME] || null,
    };
    { const op = Number(rec[7]); if (Number.isFinite(op) && op > 0) payload.open = op; }
    { const hp = Number(rec[F_HIGH]); if (Number.isFinite(hp) && hp > 0) payload.dayHighPx = hp; }   // 실시간 종목 '당일 신고가' 표시용(보유 종목용 dayHigh와 별개)   // H0STCNT0 8번째 필드 = 주식 시가
    {   // 2026-11-13 매매 화면 실시간 체결 목록·체결강도용: 이번 체결 수량, 매수/매도 체결 구분, 체결강도, 누적 거래량·대금
      const cv = Number(rec[F_CNTG_VOL]), ct = Number(rec[F_CTTR]), av = Number(rec[F_ACML_VOL]), aa = Number(rec[F_ACML_AMT]);
      if (Number.isFinite(cv) && cv > 0) payload.tickVol = cv;
      const sd = rec[F_CCLD_DVSN]; if (sd === '1' || sd === '5') payload.side = sd === '1' ? 'buy' : 'sell';
      if (Number.isFinite(ct)) payload.cttr = ct;
      if (Number.isFinite(av) && av > 0) payload.accVol = av;
      if (Number.isFinite(aa) && aa > 0) payload.accAmt = aa;
    }
    if (dayHigh) {
      // 프론트 "전략성과" 표의 "고점"/"고점시각" 컬럼을 시세와 같은 틱으로 즉시 갱신하기 위한 필드.
      payload.dayHigh = dayHigh.high;
      payload.dayHighAt = dayHigh.highAt;
    }
    lastPrice.set(code, payload);
    broadcastToSubscribers(code, payload);
    try { tradeTickHook(code, price, tickNow); } catch (_) {}   // 매매 보유 종목: 손절·트레일링 선에 닿으면 엔진 즉시 점검
    checkAlerts(code, price);
    if (dayHigh) maybePersistPeak(code, dayHigh); // Supabase에 스로틀 저장(재시작/재접속 대비 영속화)
  }
}

function broadcastToSubscribers(code, payload) {
  const set = subscribers.get(code);
  if (!set || set.size === 0) return;
  const msg = JSON.stringify(payload);
  for (const client of set) {
    if (client.readyState ===WebSocket.OPEN) client.send(msg);
  }
}

// ----------------------------------------------------------------------------
// 3) 보유 종목 조회 (Supabase) — 프론트엔드가 안 열려있어도 알림은 계속 돌게 함
// ----------------------------------------------------------------------------
// 2026-11-12: DB 읽기가 "로그인한 주인만"으로 잠긴 뒤(161_lock_data_to_login.sql) anon 키로는 읽을 수 없으므로
// 서버 전용 service 키로 읽는다. service 키가 없을 때만 예전처럼 anon 키(잠금 전 환경 호환).
async function sbGet(path) {
  const key = SUPABASE_SERVICE_KEY || SUPABASE_ANON_KEY;
  const res = await fetch(`${SUPABASE_URL}/rest/v1/${path}`, {
    headers: { apikey: key, Authorization: `Bearer ${key}` },
  });
  if (!res.ok) throw new Error(`${path} ${res.status} ${await res.text().catch(() => '')}`);
  return res.json();
}

const sleep = ms => new Promise(r => setTimeout(r, ms));

// PostgREST statement timeout(57014)이 종종 발생하는 무거운 뷰 조회용 —
// 짧은 간격을 두고 최대 attempts회 재시도하고, 그래도 실패하면 fallback으로
// 넘어가서 "오늘의 종목 요약" 전체가 죽지 않도록 함(개별 섹션만 빠짐).
async function sbGetResilient(path, { attempts = 3, delayMs = 4000, label = path, fallback = [] } = {}) {
  let lastErr;
  for (let i = 0; i < attempts; i++) {
    try {
      return await sbGet(path);
    } catch (err) {
      lastErr = err;
      console.error(`[오늘의 종목 요약] ${label} 조회 실패 (시도 ${i + 1}/${attempts}):`, err.message);
      if (i < attempts - 1) await sleep(delayMs);
    }
  }
  console.error(`[오늘의 종목 요약] ${label} 최종 실패, 해당 섹션 생략:`, lastErr?.message);
  return fallback;
}

// service_role 키로 쓰기 (alert_targets 전용, RLS 우회)
async function sbWrite(path, method, body) {
  if (!SUPABASE_SERVICE_KEY) throw new Error('SUPABASE_SERVICE_KEY 미설정');
  const res = await fetch(`${SUPABASE_URL}/rest/v1/${path}`, {
    method,
    headers: {
      apikey: SUPABASE_SERVICE_KEY,
      Authorization: `Bearer ${SUPABASE_SERVICE_KEY}`,
      'content-type': 'application/json',
      Prefer: method === 'POST' ? 'resolution=merge-duplicates,return=minimal' : 'return=minimal',
    },
    body: body != null ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`${method} ${path} ${res.status} ${await res.text().catch(() => '')}`);
}

// ── 목표가 영속 저장 (alert_targets 테이블) ─────────────────────────────
async function loadTargetPrices() {
  try {
    const rows = await sbGet('alert_targets?select=code,target_price');
    targetPrices.clear();
    rows.forEach(r => targetPrices.set(r.code, { price: +r.target_price }));
    console.log(`[목표가] Supabase에서 ${rows.length}건 로드`);
  } catch (err) {
    console.error('[목표가] 로드 실패:', err.message);
  }
}

async function persistTargetPrice(code, price) {
  try {
    await sbWrite('alert_targets', 'POST', [{ code, target_price: price, updated_at: new Date().toISOString() }]);
  } catch (err) {
    console.error('[목표가] 저장 실패 (메모리에는 반영됨):', err.message);
  }
}

async function deleteTargetPrice(code) {
  try {
    await sbWrite(`alert_targets?code=eq.${code}`, 'DELETE');
  } catch (err) {
    console.error('[목표가] 삭제 실패 (메모리에서는 반영됨):', err.message);
  }
}

// ── 웹푸시(PWA 앱 알림) 구독 저장/발송 ──────────────────────────────────
// endpoint(브라우저가 발급하는 구독 고유 URL) 기준으로 Map에 들고, Supabase
// push_subscriptions 테이블에도 영구 저장(Render 재배포로 날아가지 않게).
const pushSubscriptions = new Map(); // endpoint -> {endpoint, keys:{p256dh,auth}}

async function loadPushSubscriptions() {
  try {
    const rows = await sbGet('push_subscriptions?select=endpoint,p256dh,auth');
    pushSubscriptions.clear();
    rows.forEach(r => pushSubscriptions.set(r.endpoint, {
      endpoint: r.endpoint,
      keys: { p256dh: r.p256dh, auth: r.auth },
    }));
    console.log(`[push] Supabase에서 구독 ${rows.length}건 로드`);
  } catch (err) {
    console.error('[push] 구독 로드 실패:', err.message);
  }
}

async function savePushSubscription(sub) {
  pushSubscriptions.set(sub.endpoint, sub);
  try {
    await sbWrite('push_subscriptions', 'POST', [{
      endpoint: sub.endpoint,
      p256dh: sub.keys && sub.keys.p256dh,
      auth: sub.keys && sub.keys.auth,
      created_at: new Date().toISOString(),
    }]);
  } catch (err) {
    console.error('[push] 구독 저장 실패 (메모리에는 반영됨):', err.message);
  }
}

async function removePushSubscription(endpoint) {
  pushSubscriptions.delete(endpoint);
  try {
    await sbWrite(`push_subscriptions?endpoint=eq.${encodeURIComponent(endpoint)}`, 'DELETE');
  } catch (err) {
    console.error('[push] 구독 삭제 실패:', err.message);
  }
}

// 등록된 모든 기기에 웹푸시 발송. 구독이 만료/취소된 경우(410/404) 자동 정리.
let _pushLogPruned = '';
function logPush(payload) {   // 2026-12-06: 알림 모음 페이지용 — 보낸 팝업을 push_log 에 기록(실패해도 발송에는 영향 없음), 14일 지난 기록은 하루 한 번 정리
  try {
    sbWrite('push_log', 'POST', [{ title: String(payload.title || '').slice(0, 200), body: String(payload.body || '').slice(0, 4000), tag: payload.tag ? String(payload.tag).slice(0, 80) : null }]).catch(() => {});
    const day = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
    if (_pushLogPruned !== day) { _pushLogPruned = day; sbWrite(`push_log?ts=lt.${encodeURIComponent(new Date(Date.now() - 14 * 86400e3).toISOString())}`, 'DELETE').catch(() => {}); }
  } catch (_) {}
}
async function sendWebPushToAll(payload) {
  logPush(payload);
  if (!(VAPID_PUBLIC_KEY && VAPID_PRIVATE_KEY)) return;
  const body = JSON.stringify(payload);
  for (const sub of [...pushSubscriptions.values()]) {
    try {
      await webpush.sendNotification(sub, body);
    } catch (err) {
      if (err.statusCode === 404 || err.statusCode === 410) {
        await removePushSubscription(sub.endpoint);
      } else {
        console.error('[push] 발송 실패:', err.statusCode, err.message);
      }
    }
  }
}

// 텔레그램 + 웹푸시 동시 발송 (알림 조건 감지·오늘의 종목 요약에서 공용으로 사용)
async function notifyAll(text, opts = {}) {
  await sendTelegram(text);
  await sendWebPushToAll({
    title: opts.title || 'STOCK RADAR',
    body: text,
    url: opts.url || 'https://bjkim-pixel.github.io/stock-radar-data/',
    tag: opts.tag,
  });
}

async function refreshHoldings() {
  if (!LEGACY_STRATEGY_MONITOR) return;   // 2026-11-16 전략성과1(스윙) 보유 종목 감시 중지 — 고점 추적·목표가 알림 포함
  try {
    // entry_price는 2026-09-15 추가 — 손절선 계산(고점수익 구간별 트레일링 폭 +
    // 손익분기 보호선)이 "최초 매수가" 기준이라 반드시 필요함(checkAlerts 참고).
    const positions = await sbGet('positions?select=code,entry_price,avg_price,peak_price,quantity,invested,strategy&portfolio=eq.VIRTUAL&status=eq.OPEN');
    const newHeld = new Set(positions.map(p => p.code));

    positionsByCode.clear();
    positions.forEach(p => positionsByCode.set(p.code, p));

    const missingNames = [...newHeld].filter(c => !codeNames.has(c));
    if (missingNames.length) {
      const rows = await sbGet(`stocks?select=code,name&code=in.(${missingNames.join(',')})`);
      rows.forEach(r => codeNames.set(r.code, r.name));
    }

    heldCodes.clear();
    newHeld.forEach(c => heldCodes.add(c));
    reconcileKisSubscriptions();
  } catch (err) {
    console.error('[holdings] 갱신 실패:', err.message);
  }
}
const HOLDINGS_POLL_MS = 5 * 60 * 1000; // 보유 종목은 하루 단위로만 바뀌므로 5분이면 충분
setInterval(refreshHoldings, HOLDINGS_POLL_MS);

// ----------------------------------------------------------------------------
// 4) 알림 조건 감지 (당일 신고가/신저가, 트레일링 손절 근접/도달, 목표가 도달)
// ----------------------------------------------------------------------------
function getAlertState(code) {
  const today = kstDateStr();
  let st = alertState.get(code);
  if (!st || st.date !== today) {
    st = { date: today, high: null, low: null, highAt: null, lowAt: null,
           alertedHigh: null, alertedLow: null, trailNear: false, trailHit: false, targetHit: false };
    alertState.set(code, st);
  }
  return st;
}

// 틱마다(브로드캐스트 이전에) 보유 종목의 당일 고가/저가와 그 시각을 갱신.
// 알림 스팸 방지용 임계치(alertedHigh/alertedLow)와는 별개로, 실제 당일 고점/저점
// 자체는 여기서 매 틱 정확하게 추적해서 화면 표시(전략성과 "고점"/"고점시각")와
// 트레일링 손절 판정에 공용으로 씀. 보유 종목이 아니면 추적하지 않고 null 반환.
function trackDayHighLow(code, price) {
  if (!heldCodes.has(code)) return null;
  const st = getAlertState(code);
  const now = Date.now();
  st._isNewHigh = false;
  st._isNewLow = false;
  if (st.high == null) {
    st.high = price; st.low = price;
    st.highAt = now; st.lowAt = now;
    st.alertedHigh = price; st.alertedLow = price;
  } else {
    if (price > st.high) { st.high = price; st.highAt = now; st._isNewHigh = true; }
    if (price < st.low) { st.low = price; st.lowAt = now; st._isNewLow = true; }
  }
  return { high: st.high, highAt: st.highAt };
}

// positions.peak_price가 재배포/재시작 후에도 살아남도록, 그리고 relay-server를
// 안 보고 있던 다른 기기·다음 방문에서도 정확한 고점이 보이도록 Supabase에
// 스로틀(종목당 최소 간격)을 두고 써둠. 배치(06_portfolio.py)가 매일 밤 이
// 값을 다시 계산해서 덮어쓰므로, 여기서는 "오늘 하루" 동안만 유효한 값.
const lastPeakWriteAt = new Map(); // code -> 마지막 DB 기록 시각(ms)
const PEAK_WRITE_MIN_INTERVAL_MS = 5000;

async function maybePersistPeak(code, dayHigh) {
  const pos = positionsByCode.get(code);
  if (!pos) return;
  const known = +pos.peak_price || 0;
  if (dayHigh.high <= known) return;              // DB에 이미 반영된 값보다 높지 않으면 쓸 필요 없음
  const last = lastPeakWriteAt.get(code) || 0;
  if (Date.now() - last < PEAK_WRITE_MIN_INTERVAL_MS) return;  // 너무 잦은 쓰기 방지
  lastPeakWriteAt.set(code, Date.now());
  pos.peak_price = dayHigh.high;                  // 로컬 캐시도 즉시 갱신 → effPeak 계산에 바로 반영
  try {
    await sbWrite(
      `positions?portfolio=eq.VIRTUAL&status=eq.OPEN&code=eq.${code}`,
      'PATCH',
      { peak_price: dayHigh.high, peak_at: new Date(dayHigh.highAt).toISOString() }
    );
  } catch (err) {
    console.error(`[peak] ${code} 고점 영속화 실패(다음 틱에 재시도):`, err.message);
  }
}

// 매수가/수익률/수익금을 알림 문구에 덧붙이기 위한 요약 문자열
// (수익률은 사이트 "보유 중" 표와 동일하게 현재가 기준으로 계산: (현재가-매수가)/현재가)
// ── 추세추종(VIRTUAL) 손절선 — 06_portfolio.py와 같은 규칙을 실시간용으로 이식 ──
// 두 곳이 어긋나면 알림이 거짓말을 하게 되므로, 값을 바꿀 때는 반드시 양쪽을
// 함께 고칠 것(06_portfolio.py의 STOP_TIERS / BREAKEVEN_TRIGGER_PCT / BREAKEVEN_FLOOR_PCT).
const VIRTUAL_STOP_TIERS = [
  [0.05, -7], // 고점수익 <5%   → 고점 대비 -7%
  [0.15, -5], // 5~15%          → -5%
  [0.30, -4], // 15~30%         → -4%
  [null, -3], // 30%↑           → -3%
];
const BREAKEVEN_TRIGGER_PCT = 0.05;  // 고점이 매수가 +5%를 넘긴 적 있으면 보호선 가동
const BREAKEVEN_FLOOR_PCT   = 0.003; // 매수가 +0.3% (왕복비용 0.24% 커버)

function virtualStopLine(entryPrice, peakPrice) {
  const peakGain = peakPrice / entryPrice - 1;
  let trailPct = VIRTUAL_STOP_TIERS[VIRTUAL_STOP_TIERS.length - 1][1];
  for (const [ceiling, pct] of VIRTUAL_STOP_TIERS) {
    if (ceiling === null || peakGain < ceiling) { trailPct = pct; break; }
  }
  const trail = peakPrice * (1 + trailPct / 100);
  if (peakGain >= BREAKEVEN_TRIGGER_PCT) {
    const floor = entryPrice * (1 + BREAKEVEN_FLOOR_PCT);
    if (floor > trail) return { line: floor, type: 'BREAKEVEN', trailPct };
  }
  return { line: trail, type: 'TRAIL', trailPct };
}

function posInfo(code, price) {
  const pos = positionsByCode.get(code);
  if (!pos) return null;
  const avg = +pos.avg_price;
  if (!Number.isFinite(avg) || avg <= 0) return null;
  const qty = +pos.quantity, invested = +pos.invested;
  // 2026-09-15 버그 수정: 수익률 분모가 매수가가 아니라 현재가였음
  // (매수가 10,000 → 현재가 11,000이면 +10%인데 +9.09%로 표시됐음).
  const retPct = (price - avg) / avg * 100;
  const pnl = (Number.isFinite(qty) && Number.isFinite(invested)) ? Math.round(qty * price - invested) : null;
  const sign = v => (v >= 0 ? '+' : '');
  const bits = [`매수가 ${fmt(avg)}원`, `수익률 ${sign(retPct)}${retPct.toFixed(2)}%`];
  if (pnl != null) bits.push(`수익금 ${sign(pnl)}${fmt(pnl)}원`);
  return bits.join(' · ');
}

function checkAlerts(code, price) {
  if (!heldCodes.has(code)) return; // 보유 중인 종목만 알림 대상
  const name = codeNames.get(code) || code;
  const st = getAlertState(code);
  const info = posInfo(code, price);
  const infoSuffix = info ? ` (${info})` : '';

  // ── 당일 신고가/신저가 알림 ─────────────────────────────────────────
  // st.high/st.low 자체는 trackDayHighLow()가 브로드캐스트 전에 이미 갱신해둠
  // (화면 표시·트레일링 손절 계산 공용). 여기서는 "알림을 보낼지"만 판단 —
  // 마지막으로 알림을 보낸 고점/저점 대비 ALERT_MIN_MOVE_PCT% 이상 갱신됐을
  // 때만 보내서, 상승/하락 추세에서 틱마다 알림이 쏟아지는 걸 방지.
  if (STRATEGY_ALERTS && st._isNewHigh && !alertsPaused && price >= st.alertedHigh * (1 + ALERT_MIN_MOVE_PCT / 100)) {
    st.alertedHigh = price;
    notifyAll(`📈 ${name}(${code}) 당일 신고가 갱신: ${fmt(price)}원${infoSuffix}`, { title: `📈 ${name} 신고가`, tag: `high-${code}` });
  }
  if (STRATEGY_ALERTS && st._isNewLow && !alertsPaused && price <= st.alertedLow * (1 - ALERT_MIN_MOVE_PCT / 100)) {
    st.alertedLow = price;
    notifyAll(`📉 ${name}(${code}) 당일 신저가 갱신: ${fmt(price)}원${infoSuffix}`, { title: `📉 ${name} 신저가`, tag: `low-${code}` });
  }

  // ── 추세추종 손절선 이탈 알림 (2026-09-15 전면 수정) ────────────────
  // 기존에는 "고점 대비 -7%" 고정이었는데, 실제 배치(06_portfolio.py) 규칙은
  // ① 고점수익 구간별로 트레일링 폭이 -7/-5/-4/-3%로 좁아지고
  // ② 고점이 매수가 +5%를 넘긴 뒤에는 손익분기 보호선(매수가 +0.3%)이 적용된다.
  // 그래서 실제로는 이미 손절 조건인데 알림은 안 오거나(폭이 좁아진 구간),
  // 반대로 아직 아닌데 알림이 오는(보호선 구간) 불일치가 있었다.
  //
  // 더 중요한 배경: 배치는 일봉이라 "그날 종가"로만 청산할 수 있어, 장중에
  // 손절선을 깨고 종가까지 더 밀리면 그 하락분을 고스란히 떠안는다(실거래에서
  // BREAKEVEN_STOP 3건이 전부 손실, 평균 -6.9%였던 이유). 가상매매 회계 자체는
  // 배치가 결정론적으로 재계산하므로 바꾸지 않되, 장중에 손절선을 이탈하는
  // 순간을 실시간으로 알려 사용자가 그날 안에 대응할 수 있게 한다.
  const pos = positionsByCode.get(code);
  if (pos) {
    const effPeak = Math.max(+pos.peak_price || 0, st.high || 0);
    const entry = +pos.entry_price || +pos.avg_price || 0;
    if (effPeak > 0 && entry > 0) {
      const stop = virtualStopLine(entry, effPeak);
      const drawdown = (price / effPeak - 1) * 100;
      const gapPct = (price / stop.line - 1) * 100;   // 손절선 대비 여유(%)
      const label = stop.type === 'BREAKEVEN'
        ? `손익분기 보호선(매수가 +${(BREAKEVEN_FLOOR_PCT * 100).toFixed(1)}%)`
        : `트레일링 손절선(고점 대비 ${stop.trailPct.toFixed(0)}%)`;
      if (!STRATEGY_ALERTS) { /* 전략성과 손절선 알림 꺼짐 */ }
      else if (price <= stop.line && !st.trailHit && !alertsPaused) {
        st.trailHit = true;
        notifyAll(`🚨 ${name}(${code}) ${label} 이탈! 현재가 ${fmt(price)}원 · 손절선 ${fmt(Math.round(stop.line))}원 · 고점 대비 ${drawdown.toFixed(1)}%${infoSuffix}`,
          { title: `🚨 ${name} 손절선 이탈`, tag: `trail-hit-${code}` });
      } else if (gapPct <= 1.5 && !st.trailNear && !st.trailHit && !alertsPaused) {
        st.trailNear = true;
        notifyAll(`⚠️ ${name}(${code}) ${label} 근접: 현재가 ${fmt(price)}원 · 손절선까지 ${gapPct.toFixed(1)}%${infoSuffix}`,
          { title: `⚠️ ${name} 손절 근접`, tag: `trail-near-${code}` });
      }
    }
  }

  // ── 목표가 도달 (평단보다 높으면 상향 도달, 낮으면 하향 도달로 판단) ──
  const target = targetPrices.get(code);
  if (target && !st.targetHit) {
    const avg = pos ? +pos.avg_price : null;
    const upward = avg == null || target.price >= avg;
    const reached = upward ? price >= target.price : price <= target.price;
    if (reached && !alertsPaused) {
      st.targetHit = true;
      notifyAll(`🎯 ${name}(${code}) 목표가(${fmt(target.price)}원) 도달! 현재가 ${fmt(price)}원${infoSuffix}`, { title: `🎯 ${name} 목표가 도달`, tag: `target-${code}` });
    }
  }
}

// ----------------------------------------------------------------------------
// 5) 텔레그램 전송 + 명령 처리 (목표가 등록/삭제/조회)
// ----------------------------------------------------------------------------
async function sendTelegramTo(chatId, text) {
  if (!TELEGRAM_BOT_TOKEN || !chatId) return;
  try {
    const res = await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ chat_id: chatId, text }),
    });
    if (!res.ok) console.error('[telegram] 전송 실패:', res.status, await res.text().catch(() => ''));
  } catch (err) {
    console.error('[telegram] 전송 에러:', err.message);
  }
}
function sendTelegram(text) {
  if (!TELEGRAM_CHAT_ID) {
    console.warn('[telegram] TELEGRAM_CHAT_ID 미설정 — 메시지 스킵:', text);
    return;
  }
  return sendTelegramTo(TELEGRAM_CHAT_ID, text);
}

function parsePriceNum(s) { return Number(String(s).replace(/[^\d]/g, '')); }

// 종목코드(6자리 숫자) 또는 종목명(보유 종목 기준, 정확히/부분 일치)을 코드로 변환.
// 여러 종목이 부분 일치하면 ambiguous:true와 후보 목록을 돌려줌.
function resolveCode(token) {
  const t = String(token).trim();
  if (/^[0-9A-Z]{6}$/.test(t)) return { code: t };
  for (const [code, name] of codeNames.entries()) {
    if (name === t) return { code };
  }
  const partial = [...codeNames.entries()].filter(
    ([, name]) => name.includes(t) || t.includes(name)
  );
  if (partial.length === 1) return { code: partial[0][0] };
  if (partial.length > 1) {
    return { ambiguous: true, candidates: partial.map(([c, n]) => `${n}(${c})`) };
  }
  return { notFound: true };
}

function telegramHelpText() {
  return '📌 사용 가능한 명령어\n' +
      '/목표가 [종목코드 또는 종목명] [가격] — 목표가 설정 (예: /목표가 005930 165000, /목표가 삼성전자 165000)\n' +
      '/목표가삭제 [종목코드 또는 종목명] — 목표가 삭제\n' +
      '/목표가확인 — 현재 설정 목록\n' +
      '/오늘요약 — "오늘의 종목" 요약 즉시 받기 (매 거래일 수집·계산이 끝나면 자동 발송)\n' +
      '/알림끄기 — 신고가·신저가·손절·목표가 알림 일시정지 (오늘의 종목 요약은 계속 발송)\n' +
      '/알림켜기 — 알림 다시 켜기\n' +
      '/status — 매매 상태(스위치·정지·잠금·세션)\n/lock — 열린 거래 세션 모두 종료\n/kill — 긴급 정지(신규 매수 차단)\n/실전잠금 — 해킹 의심 시: 세션 종료 + 실전 스위치·실전 자동매매 끔 + 새 실전 입장 차단 · /실전해제 — 잠금 풀기(텔레그램에서만 가능)\n/승인 코드 · /거부 코드 — (TRADE_APPROVAL=1 일 때만) 거래 세션 열기 승인/거부\n' +
      '/자동켜기 · /자동끄기 · /자동상태 — 자동매매(평일 10:05 선정 · 10:15 후보 알림)\n/매수정지 — 자동매매 신규 매수만 정지 · /자동정지 — 자동매매 전체 정지(손절·익절 감시는 계속) · /자동재개 — 풀기 · /대사 — 일일 대사 지금 실행 · /대사해제 — 대사 불일치로 막힌 전략 풀기 · /정지 — 긴급 정지(직접 매수 포함) · /실전정지 — 사이트 "실전 주문" 스위치 끄기(실전 신규 매수만 멈춤, 손절·익절·이월 매도는 계속)\n/매수 1 3 · /매수 전체 · /패스 — 후보 승인(10:30까지, 가상매매로 매수)\n/자동후보 — 후보 다시 고르기(승인 전만)\n/정리 1 · /정리 전체 · /유지 — 15:10 종가 판정 답장(15:18까지)\n' +
      '※ 종목명은 현재 보유 중인 종목만 인식돼요.\n\n' +
      `보유 종목의 당일 신고가·신저가 갱신(직전 알림 대비 ${ALERT_MIN_MOVE_PCT}% 이상 갱신 시), 트레일링 손절(-7%) 근접·도달은 자동으로 알려드려요.`;
}

async function handleTelegramCommand(chatId, text) {
  let m;
  // 2026-11-15: 매매 보안 명령 — 등록된 채팅(TELEGRAM_CHAT_ID)에서만 동작
  if ((m = text.match(/^\/(status|상태|lock|잠금|kill|정지)(?:@\w+)?\s*$/i))) {
    if (!TELEGRAM_CHAT_ID || String(chatId) !== String(TELEGRAM_CHAT_ID)) return;
    const c = m[1].toLowerCase();
    if (c === 'status' || c === '상태') { await sendTelegramTo(chatId, trade.adminStatus()); return; }
    if (c === 'lock' || c === '잠금') { const n = await trade.adminLock('telegram'); await sendTelegramTo(chatId, `🔒 열려 있던 거래 세션 ${n}개를 모두 종료했어요. (PIN을 다시 입력해야 해요)`); return; }
    const saved = await trade.adminKill('telegram');
    await sendTelegramTo(chatId, '🛑 긴급 정지: 신규 매수를 막았어요. (보유 종목 매도·취소는 가능)' + (saved ? '' : '\n⚠ 기록 저장 실패 — 서버가 재시작되면 풀릴 수 있어요. Render에서 TRADING_ENABLED=0 으로 막으세요.'));
    return;
  }
  if (/^\/?(?:실전잠금|실전해제)(?:@\w+)?\s*$/.test(text)) {   // 2026-11-25 해킹 대비: 실전잠금(세션 전부 종료·실전 스위치/자동매매 끔·새 실전 입장 불가). 풀기는 여기서만
    if (!TELEGRAM_CHAT_ID || String(chatId) !== String(TELEGRAM_CHAT_ID)) return;
    try {
      if (/실전잠금/.test(text)) { const r = await trade.adminLockReal('telegram'); await sendTelegramTo(chatId, '🔒 실전잠금을 걸었어요. 풀려면 /실전해제' + (r.saved ? '' : '\n⚠ 기록 저장 실패 — 서버가 재시작되면 풀릴 수 있어요. Render에서 REAL_TRADING_ENABLED=0 으로도 막으세요.')); }
      else { const r = await trade.adminUnlockReal('telegram'); await sendTelegramTo(chatId, '🔓 실전잠금을 풀었어요. 실전 주문 스위치·실전 자동매매는 꺼진 채이니 사이트에서 PIN으로 다시 켜세요.' + (r.saved ? '' : '\n⚠ 기록 저장 실패 — 재시작되면 다시 잠길 수 있어요.')); }
    } catch (e) { await sendTelegramTo(chatId, '실패: ' + e.message); }
    return;
  }
  if (/^\/?(?:실전정지|실전끄기)(?:@\w+)?\s*$/.test(text)) {   // 사이트 "실전 주문" 스위치 끄기(실전 신규 매수만 멈춤 — 손절·익절·이월 매도는 계속). 켜기는 사이트에서 PIN 으로만
    if (!TELEGRAM_CHAT_ID || String(chatId) !== String(TELEGRAM_CHAT_ID)) return;
    try { const r = await trade.setRealOn(false, null, 'telegram'); if (!r.saved) await sendTelegramTo(chatId, '⚠ 꺼졌지만 기록 저장에 실패했어요. 서버가 재시작되면 다시 켜질 수 있으니 확인하세요.'); }
    catch (e) { await sendTelegramTo(chatId, '실패: ' + e.message); }
    return;
  }
  if (/^\/?(?:매수|buy|패스|pass|skip)(?:@\w+)?(?:\s|$)/i.test(text)) {   // 자동매매 후보 승인(1단계: 기록만)
    if (!TELEGRAM_CHAT_ID || String(chatId) !== String(TELEGRAM_CHAT_ID)) return;
    const r = await autoTrade.handleApproval(text.replace(/@\w+/, '')).catch(e => '처리 실패: ' + e.message);
    if (r) await sendTelegramTo(chatId, r);
    return;
  }
  if (/^\/?(?:정리|유지)(?:@\w+)?(?:\s|$)/.test(text)) {   // 자동매매 15:10 종가 판정 답장
    if (!TELEGRAM_CHAT_ID || String(chatId) !== String(TELEGRAM_CHAT_ID)) return;
    const r = await autoTrade.handleEod(text.replace(/@\w+/, '')).catch(e => '처리 실패: ' + e.message);
    if (r) await sendTelegramTo(chatId, r);
    return;
  }
  if ((m = text.match(/^\/?(매수정지|자동정지|자동재개)(?:@\w+)?\s*$/))) {   // 2단계 정지 단계: ① 자동매매 신규 매수만 ② 자동매매 전체(손절·익절 감시는 계속) · 해제. ③ 긴급 정지는 /정지
    if (!TELEGRAM_CHAT_ID || String(chatId) !== String(TELEGRAM_CHAT_ID)) return;
    const lv = { 매수정지: 'buy', 자동정지: 'all', 자동재개: null }[m[1]];
    try {
      await autoTrade.setHalt(lv, 'telegram');
      await sendTelegramTo(chatId, lv === 'buy' ? '⏸ 자동매매 신규 매수를 멈췄어요. 이미 산 종목의 손절·익절·정리는 계속돼요. (/자동재개 로 풀기)'
        : lv === 'all' ? '⏹ 자동매매를 전체 멈췄어요(선정·알림·주문 관리·종가 정리 모두). 손절·익절 감시는 엔진이 계속해요. (/자동재개 로 풀기)'
        : '▶ 자동매매 정지를 풀었어요.');
    } catch (e) { await sendTelegramTo(chatId, '실패: ' + e.message); }
    return;
  }
  if ((m = text.match(/^\/?(대사|대사해제)(?:@\w+)?\s*(\S*)\s*$/))) {   // 3단계: 일일 대사 지금 실행 · 대사 불일치로 막힌 전략 풀기
    if (!TELEGRAM_CHAT_ID || String(chatId) !== String(TELEGRAM_CHAT_ID)) return;
    try {
      if (m[1] === '대사') { const r = await recon.run(null); await sendTelegramTo(chatId, !r.ok ? '대사 실패: ' + (r.error || '') : r.ok && r.issues.length ? `대사 불일치 ${r.issues.length}건\n` + r.issues.slice(0, 8).map(i => '· ' + i.text).join('\n') : `✅ 대사 이상 없음 — 우리 주문 ${r.stats.ours}건 · 직접 주문 ${r.stats.direct}건 · 보유 ${r.stats.positions}종목`); }
      else { const n = await recon.clear(m[2] || null); await sendTelegramTo(chatId, n ? `대사 정지 ${n}건을 풀었어요. (한국투자증권 앱에서 계좌를 먼저 확인하세요)` : '풀 대사 정지가 없어요.'); }
    } catch (e) { await sendTelegramTo(chatId, '실패: ' + e.message); }
    return;
  }
  if ((m = text.match(/^\/?(자동켜기|자동끄기|자동상태|자동후보)(?:@\w+)?\s*$/))) {
    if (!TELEGRAM_CHAT_ID || String(chatId) !== String(TELEGRAM_CHAT_ID)) return;
    const c = m[1];
    try {
      if (c === '자동상태') { const st = autoTrade.status(); const r = await sbGet('auto_config?select=value&key=eq.main&limit=1').catch(() => []); await sendTelegramTo(chatId, `🤖 자동매매 ${(r[0] && r[0].value && r[0].value.on) ? '켜짐' : '꺼짐'}\n오늘 기록: ${st.run ? `${st.run.status} · 후보 ${st.run.picks}개${Object.keys(st.run.orders || {}).length ? ' · 주문 ' + Object.entries(st.run.orders).map(([k, v]) => k + ' ' + v).join(', ') : ''}` : '없음'}${st.lastErr ? '\n최근 오류: ' + st.lastErr : ''}`); }
      else if (c === '자동후보') { const r = await autoTrade.runSelection(true); if (r.ok) { await autoTrade.sendNotice(true); } else await sendTelegramTo(chatId, r.why || '후보 선정 중이에요. 잠시 뒤 다시 시도하세요.'); }
      else { const on = c === '자동켜기'; const cur = await sbGet('auto_config?select=value&key=eq.main&limit=1').catch(() => []); const val = { perStockKrw: 1000000, ...((cur[0] && cur[0].value) || {}), on }; await sbWrite('auto_config?on_conflict=key', 'POST', [{ key: 'main', value: val, updated_at: new Date().toISOString() }]); await sendTelegramTo(chatId, on ? '🤖 자동매매를 켰어요. 평일 10:05에 후보를 고르고 10:15에 알려드려요.' : '⏹ 자동매매를 껐어요.'); }
    } catch (e) { await sendTelegramTo(chatId, '실패: ' + e.message); }
    return;
  }
  if ((m = text.match(/^\/(승인|approve|거부|deny)(?:@\w+)?\s+(\d{4})\s*$/i))) {   // 거래 세션 승인/거부
    if (!TELEGRAM_CHAT_ID || String(chatId) !== String(TELEGRAM_CHAT_ID)) return;
    await sendTelegramTo(chatId, await trade.adminDecide(m[2], /^(승인|approve)$/i.test(m[1])));
    return;
  }
  if ((m = text.match(/^\/?(?:target|목표가)\s+(\S+)\s+([\d,]+)\s*원?\s*$/i))) {
    const price = parsePriceNum(m[2]);
    const r = resolveCode(m[1]);
    if (r.notFound) {
      await sendTelegramTo(chatId, `"${m[1]}" 종목을 찾지 못했어요. 종목코드로 시도하거나, 보유 종목명으로 정확히 입력해보세요.`);
      return;
    }
    if (r.ambiguous) {
      await sendTelegramTo(chatId, `"${m[1]}"에 해당하는 종목이 여러 개예요: ${r.candidates.join(', ')}\n종목코드로 다시 시도해주세요.`);
      return;
    }
    const code = r.code;
    if (!Number.isFinite(price) || price <= 0) {
      await sendTelegramTo(chatId, '목표가 형식이 올바르지 않아요. 예) /목표가 005930 165000 또는 /목표가 삼성전자 165000');
      return;
    }
    targetPrices.set(code, { price });
    getAlertState(code).targetHit = false;
    await persistTargetPrice(code, price);
    const savedNote = SUPABASE_SERVICE_KEY ? '' : ' (⚠ 영구저장 미설정 — 서버 재배포 시 초기화될 수 있어요)';
    await sendTelegramTo(chatId, `✅ ${codeNames.get(code) || code}(${code}) 목표가 ${fmt(price)}원으로 설정했어요.${savedNote}`);
    return;
  }
  if ((m = text.match(/^\/?(?:target|목표가)\s*(?:clear|삭제|취소)\s+(\S+)\s*$/i))) {
    const r = resolveCode(m[1]);
    if (r.notFound) {
      await sendTelegramTo(chatId, `"${m[1]}" 종목을 찾지 못했어요.`);
      return;
    }
    if (r.ambiguous) {
      await sendTelegramTo(chatId, `"${m[1]}"에 해당하는 종목이 여러 개예요: ${r.candidates.join(', ')}\n종목코드로 다시 시도해주세요.`);
      return;
    }
    const code = r.code;
    targetPrices.delete(code);
    await deleteTargetPrice(code);
    await sendTelegramTo(chatId, `🗑 ${codeNames.get(code) || code}(${code}) 목표가를 삭제했어요.`);
    return;
  }
  if (/^\/?(?:target|목표가)\s*(?:list|목록|확인)\s*$/i.test(text)) {
    if (!targetPrices.size) {
      await sendTelegramTo(chatId, '설정된 목표가가 없어요.');
      return;
    }
    const lines = [...targetPrices.entries()].map(([code, t]) => `${codeNames.get(code) || code}(${code}): ${fmt(t.price)}원`);
    await sendTelegramTo(chatId, '📋 현재 목표가 설정\n' + lines.join('\n'));
    return;
  }
  if (/^\/?(?:알림끄기|알림중지|알림일시정지|mute|pause)\s*$/i.test(text)) {
    alertsPaused = true;
    await sendTelegramTo(chatId, '🔕 신고가·신저가·손절·목표가 알림을 일시정지했어요. ("오늘의 종목" 요약은 계속 발송돼요)\n다시 켜려면 /알림켜기');
    return;
  }
  if (/^\/?(?:알림켜기|알림재개|알림켜|unmute|resume)\s*$/i.test(text)) {
    alertsPaused = false;
    await sendTelegramTo(chatId, '🔔 알림을 다시 켰어요.');
    return;
  }
  if (/^\/?(?:오늘요약|todaysummary|today)\s*$/i.test(text)) {
    await sendTelegramTo(chatId, '오늘의 종목 요약을 불러오는 중…');
    try {
      const text2 = await buildDailySummaryText();
      await sendTelegramTo(chatId, text2);
    } catch (err) {
      await sendTelegramTo(chatId, `요약 생성 실패: ${err.message}`);
    }
    return;
  }
  if (/^\/?(?:help|도움말|start)\s*$/i.test(text)) {
    await sendTelegramTo(chatId, telegramHelpText());
    return;
  }
  if (text.startsWith('/')) {
    await sendTelegramTo(chatId, '이해하지 못했어요. /help 로 사용법을 확인하세요.');
  }
}

let tgUpdateOffset = 0;
/* 2026-12-23 Render 대역폭 절약: 4초마다 묻던 방식(timeout=0, 하루 약 2만 번) → 롱폴링(timeout=50).
   텔레그램이 새 메시지가 올 때까지 최대 50초 기다렸다가 답하므로, 명령 반응은 같거나 더 빠르고 요청 수는 약 95% 줄어든다.
   요청이 겹치면 텔레그램이 409 를 주므로 setInterval 대신 한 번 끝나면 다음을 거는 루프로 돈다. */
const TG_LONG_POLL_SEC = 50;
async function pollTelegramCommands() {
  if (!TELEGRAM_BOT_TOKEN) return 60000;
  /* 검토 #8: 배포 겹침 중 다른 인스턴스가 주문 권한을 확실히 쥐고 있으면 이 인스턴스는 텔레그램을 읽지 않음(명령은 권한 쥔 쪽만 처리).
     권한 상태를 모를 때(잠금 오류 등)는 계속 읽는다 — /정지 같은 명령이 묻히지 않게 */
  try { const a = orderLock.status(); if (!a.held && a.holder && a.holder !== a.me && !a.lastErr) return 4000; } catch (_) {}
  try {
    const res = await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/getUpdates?offset=${tgUpdateOffset}&timeout=${TG_LONG_POLL_SEC}`,
      { signal: AbortSignal.timeout((TG_LONG_POLL_SEC + 15) * 1000) });
    const json = await res.json();
    if (!json.ok) return res.status === 409 ? 5000 : 10000;   // 409: 배포 겹침 등으로 다른 쪽이 읽는 중 → 잠시 뒤 다시
    for (const upd of json.result) {
      tgUpdateOffset = upd.update_id + 1;
      const msg = upd.message;
      if (!msg || !msg.text) continue;
      if (!TELEGRAM_CHAT_ID) {
        console.log(`[telegram] 새 메시지 수신 — chat_id=${msg.chat.id} (이 값을 Render 환경변수 TELEGRAM_CHAT_ID로 등록하세요)`);
      }
      handleTelegramCommand(msg.chat.id, msg.text.trim());
    }
    return 0;
  } catch (err) {
    console.error('[telegram] getUpdates 에러:', err.message);
    return 5000;
  }
}
(function tgLoop() {
  pollTelegramCommands().then(d => d, () => 5000).then(d => { const t = setTimeout(tgLoop, Math.max(200, d || 0)); if (t.unref) t.unref(); });
})();

// ----------------------------------------------------------------------------
// 6) "오늘의 종목" 요약 — 매일 장마감 후 텔레그램으로 발송
// ----------------------------------------------------------------------------
// 사이트의 "오늘의 종목" 탭(종합스코어/섹터RS/수급 상위)과 동일한 로직을
// 서버에서 재계산해 텔레그램 메시지로 요약합니다. 발송 시점(수집·계산 완료 직후)에는
// Render 무료 플랜이 이미 슬립 상태일 수 있어, 서버 내부 타이머 대신
// GitHub Actions 크론이 /trigger-daily-summary 를 호출하는 방식으로 깨움+발송을
// 한 번에 처리합니다(daily_summary_trigger.yml 참고).
const DAILY_SUMMARY_TOKEN = process.env.DAILY_SUMMARY_TOKEN || '';
if (!DAILY_SUMMARY_TOKEN) {
  console.warn('[오늘의 종목 요약] DAILY_SUMMARY_TOKEN 미설정 — /trigger-daily-summary 가 인증 없이 열려있습니다.');
}

const N1 = (v, d = 0) => (v == null || isNaN(+v)) ? '–' : (+v).toLocaleString('ko-KR', { minimumFractionDigits: d, maximumFractionDigits: d });
const pm1 = (v, d = 2) => (v == null || isNaN(+v)) ? '–' : (v > 0 ? '+' : '') + N1(v, d);

async function buildDailySummaryText() {
  const EOK = 1e8, JO = 1e12;
  const TODAY_LIQ_CAP = 1e11, TODAY_LIQ_AMT = 1e9, TODAY_FLOW_CAP = 1e11;

  const dateRows = await sbGet('v_market_overview?select=trade_date&order=trade_date.desc&limit=1');
  const date = dateRows[0]?.trade_date;
  if (!date) throw new Error('기준일(trade_date)을 찾지 못함');

  const [kospiRows, kosdaqRows, amtRows, flowRow, screener, flowPeriods, sectors] = await Promise.all([
    sbGet('market_daily?select=trade_date,index_close,regime&market=eq.KOSPI&order=trade_date.desc&limit=2'),
    sbGet('market_daily?select=trade_date,index_close&market=eq.KOSDAQ&order=trade_date.desc&limit=2'),
    sbGet('v_market_amount_real?select=*&order=trade_date.desc&limit=1'),
    // 이 뷰는 종종 몇 초 걸려서 PostgREST statement timeout에 걸릴 때가 있음 —
    // 실패해도 "최다 순매수 주체" 한 줄만 빠질 뿐 나머지 요약은 정상 발송되게
    // 요약 전체를 막지 않고 null로 넘어감(트리거 워크플로의 3회 재시도와 별개 방어).
    sbGetResilient('v_market_flow_periods?select=*', { label: 'v_market_flow_periods', fallback: [] }).then(r => r[0] || null),
    sbGetResilient(`v_screener?select=*&trade_date=eq.${date}`, { label: 'v_screener', fallback: [] }),
    sbGetResilient('v_stock_flow_periods?select=code,foreign_1d,inst_1d,fin_inv_1d,inv_trust_1d,pension_1d,pe_1d,program_1d', { label: 'v_stock_flow_periods', fallback: [] }),
    sbGetResilient('v_sector_rank?select=*', { label: 'v_sector_rank', fallback: [] }),
  ]);

  const idxChg = rows => (rows.length >= 2 && rows[1].index_close) ? ((+rows[0].index_close / +rows[1].index_close - 1) * 100) : null;
  const kospiChg = idxChg(kospiRows), kosdaqChg = idxChg(kosdaqRows);
  const regime = kospiRows[0]?.regime || null;
  const regimeKr = { RISK_ON: '양호', RISK_OFF: '위험', NEUTRAL: '중립' }[regime] || '–';
  const amt = amtRows[0];

  // 시장 요약 타일의 "최다 순매수 주체" 계산용 (사이트와 동일한 8개 주체)
  const MKT_SUBJ_COLS = ['foreign', 'inst', 'fin_inv', 'inv_trust', 'pension', 'pe', 'corp_other', 'individual'];
  const MKT_SUBJ_SHORT = { foreign: '외국인', inst: '기관', fin_inv: '금투', inv_trust: '투신', pension: '연금', pe: '사모', corp_other: '기타', individual: '개인' };
  function flowVal(row, subj, period) {
    if (subj === 'combo') return (+row['foreign_' + period] || 0) + (+row['inst_' + period] || 0);
    return +row[subj + '_' + period] || 0;
  }
  let topSubj = null, topSubjV = -Infinity;
  if (flowRow) {
    MKT_SUBJ_COLS.forEach(k => { const v = flowVal(flowRow, k, '1d'); if (v > topSubjV) { topSubjV = v; topSubj = k; } });
  }

  const byFlowCode = new Map(flowPeriods.map(p => [p.code, p]));
  const raw = screener.map(r => ({ ...r, ...(byFlowCode.get(r.code) || {}) }));

  // 섹터 RS 상위의 "매수/매도 X/7" 태그 계산용 — 독립 7개 주체(사이트 sectorFlowMap과 동일)
  const FLOW_COMMON_SUBJ = ['foreign', 'fin_inv', 'inv_trust', 'pension', 'pe', 'individual', 'corp_other'];
  function sectorFlowMap(rows) {
    const m = {};
    FLOW_COMMON_SUBJ.forEach(subj => {
      rows.forEach(r => {
        if (!r.sector) return;
        const v = flowVal(r, subj, '1d');
        if (!v) return;
        const g = m[r.sector] || (m[r.sector] = { buySet: new Set(), sellSet: new Set(), net: 0 });
        (v > 0 ? g.buySet : g.sellSet).add(subj);
        g.net += v;
      });
    });
    const out = {};
    Object.keys(m).forEach(k => { out[k] = { buyN: m[k].buySet.size, sellN: m[k].sellSet.size, net: m[k].net }; });
    return out;
  }
  const sflow = sectorFlowMap(raw);

  const todayLiqOk = r => +r.market_cap >= TODAY_LIQ_CAP && +r.trade_amount >= TODAY_LIQ_AMT;
  const universe = raw.filter(todayLiqOk);

  const top5Sectors = sectors.filter(s => s.rs_rank).sort((a, b) => a.rs_rank - b.rs_rank).slice(0, 5);

  // 오늘 강했던 종목 — 사이트 renderTodayMomentum과 동일: 무게/주식수 desc, 개별RS desc, Top10
  const momentumTop = [...universe]
    .sort((a, b) => (+b.weight_per_share || 0) - (+a.weight_per_share || 0)
      || (+(b.rs20_vs_mkt || -999) - +(a.rs20_vs_mkt || -999)))
    .slice(0, 10);

  // 수급 주체별 매수 상위 종목 — 사이트 tdFlowSubjSel의 8개 주체 탭을 전부 순회
  // (pgtr 칩은 "program_*" 컬럼을 씀 — TODAY_FLOW_KEY_MAP과 동일)
  const FLOW_SUBJ_TABS = [
    { key: 'combo', label: '외국인+기관합계' },
    { key: 'foreign', label: '외국인' },
    { key: 'inst', label: '기관합계' },
    { key: 'pgtr', label: '프로그램', col: 'program' },
    { key: 'fin_inv', label: '금융투자' },
    { key: 'inv_trust', label: '투신' },
    { key: 'pension', label: '연기금' },
    { key: 'pe', label: '사모' },
  ];
  const FLOW_TOP_N = 5;
  const flowBySubj = FLOW_SUBJ_TABS.map(tab => {
    const col = tab.col || tab.key;
    const rows = raw.filter(r => +r.market_cap >= TODAY_FLOW_CAP)
      .map(r => {
        const v = flowVal(r, col, '1d');
        const ratio = +r.market_cap > 0 ? v / (+r.market_cap) * 100 : null;
        return { ...r, v, ratio };
      })
      .filter(r => r.v > 0 && r.ratio != null)
      .sort((a, b) => b.ratio - a.ratio)
      .slice(0, FLOW_TOP_N);
    return { ...tab, rows };
  });

  const lines = [];
  lines.push(`📊 오늘의 종목 요약 (${date})`);
  lines.push('');
  lines.push('📈 시장');
  lines.push(`코스피 ${N1(kospiRows[0]?.index_close, 2)} (${pm1(kospiChg, 2)}%) · 코스닥 ${N1(kosdaqRows[0]?.index_close, 2)} (${pm1(kosdaqChg, 2)}%)`);
  if (amt) {
    const ok = +amt.total_amount >= +amt.amt_ma20;
    lines.push(`거래대금 ${N1(+amt.total_amount / JO, 1)}조 (20일평균 ${ok ? '상회' : '하회'})`);
  }
  lines.push(`시장레짐 ${regimeKr}${topSubj ? ` · 최다 순매수 ${MKT_SUBJ_SHORT[topSubj]}(${pm1(topSubjV / EOK, 0)}억)` : ''}`);

  if (top5Sectors.length) {
    lines.push('');
    lines.push('🏭 주도업종 Top5');
    top5Sectors.forEach((s, i) => {
      const sf = sflow[s.sector];
      const flowTag = sf ? (sf.buyN > sf.sellN ? `매수${sf.buyN}/7` : sf.sellN > sf.buyN ? `매도${sf.sellN}/7` : '중립') : '–';
      lines.push(`${i + 1}. ${s.sector} (RS ${s.rs_rank}위, ${pm1(+s.avg_change_pct)}%, ${flowTag})`);
    });
  }

  if (momentumTop.length) {
    lines.push('');
    lines.push('🔥 오늘 강했던 종목');
    momentumTop.forEach((r, i) => {
      const rsTxt = r.rs20_vs_mkt == null ? '–' : `${pm1(+r.rs20_vs_mkt, 1)}%p`;
      const secRankTxt = r.sector_rs_rank ? `섹터RS${r.sector_rs_rank}위` : '섹터RS–';
      lines.push(`${i + 1}. ${r.name} ${pm1(+r.change_pct)}% · 무게${N1(+r.weight_per_share, 2)} · 개별RS${rsTxt} · ${secRankTxt}`);
    });
  }

  const anyFlow = flowBySubj.some(g => g.rows.length);
  if (anyFlow) {
    lines.push('');
    lines.push('💰 수급 주체별 매수 상위 종목 (시가총액 대비 비중순)');
    flowBySubj.forEach(g => {
      if (!g.rows.length) return;
      lines.push(`[${g.label}]`);
      g.rows.forEach((r, i) => {
        lines.push(`${i + 1}. ${r.name} ${pm1(+r.change_pct)}% · ${pm1(r.v / EOK, 0)}억 · ${r.ratio != null ? pm1(r.ratio, 2) + '%' : '–'}`);
      });
    });
  }

  return lines.join('\n');
}

let lastDailySummaryDate = null;
async function sendDailySummary(force = false) {
  const today = kstDateStr();
  if (!force && lastDailySummaryDate === today) {
    console.log('[오늘의 종목 요약] 오늘 이미 발송함, 스킵');
    return;
  }
  const text = await buildDailySummaryText();
  await notifyAll(text, { title: '📊 오늘의 종목 요약', tag: 'daily-summary' });
  lastDailySummaryDate = today;
  console.log('[오늘의 종목 요약] 발송 완료');
}

// ----------------------------------------------------------------------------
// 7) 프론트엔드용 웹소켓 서버
// ----------------------------------------------------------------------------
function readBody(req, max = 1e6) {
  return new Promise((resolve, reject) => {
    let data = '';
    req.on('data', (chunk) => { data += chunk; if (data.length > max) req.destroy(); });
    req.on('end', () => resolve(data));
    req.on('error', reject);
  });
}

/* ════════════════════════════════════════════════════════════════════════
   접속 기록 (2026-10-30) — 사이트가 열릴 때마다 /visit-log 로 알려오면 Supabase access_log에 한 줄 저장.
   조회(/access-log)는 토큰이 있어야 하고, 토큰은 Render 환경변수 ACCESS_LOG_TOKEN(없으면 DAILY_SUMMARY_TOKEN)으로만 설정.
   IP는 Render 프록시 헤더(cf-connecting-ip / x-forwarded-for)에서 읽고, 위치·통신사는 ip-api.com으로 조회(24시간 캐시).
   ════════════════════════════════════════════════════════════════════════ */
const ACCESS_LOG_TOKEN = process.env.ACCESS_LOG_TOKEN || process.env.DAILY_SUMMARY_TOKEN || '';
const ACCESS_LOG_KEEP_DAYS = 180;
const _geoCache = new Map();       // ip -> {t, v}
const _visitRate = new Map();      // ip -> [timestamps]
function clientIp(req) {
  let ip = req.headers['cf-connecting-ip'] || (req.headers['x-forwarded-for'] || '').split(',')[0].trim() || (req.socket && req.socket.remoteAddress) || '';
  return String(ip).replace(/^::ffff:/, '').slice(0, 64);
}
function isPrivateIp(ip) {
  return !ip || /^(10\.|127\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.|::1|fc|fd|fe80)/i.test(ip);
}
async function geoLookup(ip) {
  if (isPrivateIp(ip)) return null;
  const hit = _geoCache.get(ip);
  if (hit && Date.now() - hit.t < 24 * 3600 * 1000) return hit.v;
  try {
    const r = await fetch(`http://ip-api.com/json/${encodeURIComponent(ip)}?fields=status,country,regionName,city,isp,mobile,proxy&lang=ko`, { signal: AbortSignal.timeout(4000) });
    const j = await r.json();
    const v = j && j.status === 'success' ? j : null;
    _geoCache.set(ip, { t: Date.now(), v });
    return v;
  } catch (_) { return null; }
}
function parseUa(ua) {
  ua = ua || '';
  const os = /Android/i.test(ua) ? 'Android' : /iPhone|iPad|iPod/i.test(ua) ? 'iOS' : /Windows/i.test(ua) ? 'Windows' : /Mac OS X|Macintosh/i.test(ua) ? 'macOS' : /Linux/i.test(ua) ? 'Linux' : '기타';
  const browser = /SamsungBrowser/i.test(ua) ? '삼성 인터넷' : /Whale/i.test(ua) ? 'Whale' : /Edg\//i.test(ua) ? 'Edge' : /Firefox|FxiOS/i.test(ua) ? 'Firefox' : /CriOS|Chrome/i.test(ua) ? 'Chrome' : /Safari/i.test(ua) ? 'Safari' : '기타';
  const device = /iPad|Tablet/i.test(ua) || (/Android/i.test(ua) && !/Mobile/i.test(ua)) ? '태블릿' : /Mobi|iPhone|Android/i.test(ua) ? '모바일' : 'PC';
  return { os, browser, device };
}
const _cut = (v, n = 300) => (v == null ? null : String(v).slice(0, n));
function visitRateOk(ip) {
  const now = Date.now(), arr = (_visitRate.get(ip) || []).filter(t => now - t < 3600 * 1000);
  if (arr.length >= 60) { _visitRate.set(ip, arr); return false; }
  arr.push(now); _visitRate.set(ip, arr); return true;
}
function accessCors(req, res, methods) {
  const origin = req.headers.origin;
  res.setHeader('Access-Control-Allow-Origin', (origin && ALLOWED_ORIGINS.includes(origin)) ? origin : ALLOWED_ORIGINS[0]);
  res.setHeader('Access-Control-Allow-Methods', methods);
  res.setHeader('Access-Control-Allow-Headers', 'content-type, x-access-token');
  res.setHeader('Vary', 'Origin');
}
function tokenOk(req) {
  const given = String(req.headers['x-access-token'] || '');
  if (!ACCESS_LOG_TOKEN || !given) return false;
  const a = Buffer.from(given), b = Buffer.from(ACCESS_LOG_TOKEN);
  return a.length === b.length && require('crypto').timingSafeEqual(a, b);
}
async function recordVisit(req, body) {
  const ip = clientIp(req);
  const vid = /^[A-Za-z0-9-]{8,64}$/.test(body.vid || '') ? body.vid : null;
  if (body.mark !== undefined) {            // "내 기기" 표시/해제 — 그 기기의 기존 기록 전체에 반영
    if (!vid) return;
    await sbWrite(`access_log?visitor_id=eq.${encodeURIComponent(vid)}`, 'PATCH', { is_owner: !!body.mark });
    return;
  }
  if (!visitRateOk(ip)) return;
  const ua = _cut(body.ua || req.headers['user-agent'], 400);
  const p = parseUa(ua), g = await geoLookup(ip);
  await sbWrite('access_log', 'POST', [{
    visitor_id: vid, session_id: _cut(body.sid, 64), ip,
    country: g ? g.country : null, region: g ? g.regionName : null, city: g ? g.city : null, isp: g ? g.isp : null,
    is_mobile_net: g ? !!g.mobile : null, is_proxy: g ? !!g.proxy : null,
    ua, os: p.os, browser: p.browser, device: p.device,
    screen: _cut(body.screen, 40), lang: _cut(body.lang, 20), tz: _cut(body.tz, 60),
    referrer: _cut(body.ref, 300), view: _cut(body.view, 80),
    is_owner: !!body.owner, is_bot: /bot|crawl|spider|slurp|preview|facebookexternalhit|monitor|uptime|lighthouse/i.test(ua || ''),
  }]);
}
async function cleanupAccessLog() {
  if (!SUPABASE_SERVICE_KEY) return;
  try { await sbWrite(`access_log?ts=lt.${encodeURIComponent(new Date(Date.now() - ACCESS_LOG_KEEP_DAYS * 864e5).toISOString())}`, 'DELETE'); }
  catch (e) { if (!/42P01|does not exist/.test(e.message)) console.warn('[access_log] 정리 실패:', e.message); }
}
setTimeout(cleanupAccessLog, 60 * 1000); setInterval(cleanupAccessLog, 6 * 3600 * 1000);
if (!ACCESS_LOG_TOKEN) console.warn('[access_log] ACCESS_LOG_TOKEN(또는 DAILY_SUMMARY_TOKEN) 미설정 — 접속 기록 조회가 비활성화됩니다(기록은 계속 저장).');

/* ── 투자일지 (2026-10-31) — 나만 보는 게시판. 접속 기록과 같은 토큰(ACCESS_LOG_TOKEN)으로만 읽기·쓰기 ── */
const JOURNAL_KINDS = ['매수', '매도', '관찰', '복기', '메모'];
function journalClean(b) {
  const num = v => (v === '' || v == null || !isFinite(+v)) ? null : +v;
  const date = /^\d{4}-\d{2}-\d{2}$/.test(b.entry_date || '') ? b.entry_date : new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
  const tags = (Array.isArray(b.tags) ? b.tags : []).map(t => String(t).trim().slice(0, 30)).filter(Boolean).slice(0, 12);
  const code = /^[0-9A-Za-z]{1,12}$/.test(b.stock_code || '') ? b.stock_code : null;
  return {
    entry_date: date, kind: JOURNAL_KINDS.includes(b.kind) ? b.kind : '메모',
    title: _cut(b.title, 200), body: _cut(b.body, 20000),
    stock_code: code, stock_name: code ? _cut(b.stock_name, 80) : _cut(b.stock_name, 80),
    price: num(b.price), qty: num(b.qty), tags,
  };
}
function handleJournal(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path !== '/journal') return false;
  accessCors(req, res, 'GET, POST, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const json = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  if (!ACCESS_LOG_TOKEN) { json(503, { ok: false, error: 'token not configured' }); return true; }
  if (!tokenOk(req)) { json(401, { ok: false, error: 'unauthorized' }); return true; }
  const sbGet = async p => {
    const r = await fetch(`${SUPABASE_URL}/rest/v1/${p}`, { headers: { apikey: SUPABASE_SERVICE_KEY, Authorization: `Bearer ${SUPABASE_SERVICE_KEY}` } });
    if (!r.ok) throw new Error(`db ${r.status}`);
    return r.json();
  };
  if (req.method === 'GET') {
    const imgId = +((req.url.split('?')[1] || '').match(/(?:^|&)img=(\d+)/) || [])[1];
    (imgId
      ? sbGet(`journal_images?select=data&id=eq.${imgId}`).then(r => json(200, { ok: true, data: r[0] ? r[0].data : null }))
      : Promise.all([
          sbGet('journal_entries?select=*&order=entry_date.desc,id.desc&limit=2000'),
          sbGet('journal_images?select=id,entry_id&order=id.asc&limit=10000'),
        ]).then(([rows, imgs]) => {
          const m = {}; imgs.forEach(i => (m[i.entry_id] = m[i.entry_id] || []).push(i.id));
          rows.forEach(r => { r.images = m[r.id] || []; });
          json(200, { ok: true, rows });
        })
    ).catch(e => json(500, { ok: false, error: e.message }));
    return true;
  }
  if (req.method === 'POST') {
    readBody(req, 3e6).then(async raw => {
      let b; try { b = JSON.parse(raw); } catch (_) { json(400, { ok: false, error: 'invalid JSON' }); return; }
      if (!b || typeof b !== 'object') { json(400, { ok: false, error: 'invalid body' }); return; }
      if (b.action === 'img_add') {
        const eid = +b.entry_id;
        if (!Number.isInteger(eid) || eid < 1 || !/^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+\/=]+$/.test(b.data || '') || b.data.length > 2.5e6) { json(400, { ok: false, error: 'bad image' }); return; }
        const cnt = await (await fetch(`${SUPABASE_URL}/rest/v1/journal_images?select=id&entry_id=eq.${eid}`, { headers: { apikey: SUPABASE_SERVICE_KEY, Authorization: `Bearer ${SUPABASE_SERVICE_KEY}` } })).json();
        if (Array.isArray(cnt) && cnt.length >= 8) { json(400, { ok: false, error: '이미지는 일지당 8장까지' }); return; }
        const out = await sbWriteReturning('journal_images', 'POST', [{ entry_id: eid, data: b.data }]);
        json(200, { ok: true, id: out[0] && out[0].id }); return;
      }
      if (b.action === 'img_del') {
        const iid = +b.img_id;
        if (!Number.isInteger(iid) || iid < 1) { json(400, { ok: false, error: 'id required' }); return; }
        await sbWrite(`journal_images?id=eq.${iid}`, 'DELETE');
        json(200, { ok: true }); return;
      }
      const id = Number.isInteger(+b.id) && +b.id > 0 ? +b.id : null;
      if (b.action === 'delete') {
        if (!id) { json(400, { ok: false, error: 'id required' }); return; }
        await sbWrite(`journal_entries?id=eq.${id}`, 'DELETE');
        json(200, { ok: true }); return;
      }
      const row = journalClean(b);
      const out = id
        ? await sbWriteReturning(`journal_entries?id=eq.${id}`, 'PATCH', { ...row, updated_at: new Date().toISOString() })
        : await sbWriteReturning('journal_entries', 'POST', [row]);
      json(200, { ok: true, row: out[0] || null });
    }).catch(e => json(500, { ok: false, error: e.message }));
    return true;
  }
  res.writeHead(405); res.end(); return true;
}

/* ── 내 종목 목록 (관심 fav · 투자 hold) — 브라우저 목록을 서버에 보관해 AI 브리핑(Actions)이 읽게 함. 투자일지와 같은 토큰 ── */
function handleWatchlist(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path !== '/watchlist') return false;
  accessCors(req, res, 'GET, POST, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const json = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  if (!ACCESS_LOG_TOKEN) { json(503, { ok: false, error: 'token not configured' }); return true; }
  if (!tokenOk(req)) { json(401, { ok: false, error: 'unauthorized' }); return true; }
  if (req.method === 'GET') {
    fetch(`${SUPABASE_URL}/rest/v1/my_watchlist?select=kind,code,name,added_at&order=added_at.asc&limit=1000`,
      { headers: { apikey: SUPABASE_SERVICE_KEY, Authorization: `Bearer ${SUPABASE_SERVICE_KEY}` } })
      .then(async r => { if (!r.ok) throw new Error(`db ${r.status}`); json(200, { ok: true, rows: await r.json() }); })
      .catch(e => json(500, { ok: false, error: e.message }));
    return true;
  }
  if (req.method === 'POST') {
    readBody(req, 2e5).then(async raw => {
      let b; try { b = JSON.parse(raw); } catch (_) { json(400, { ok: false, error: 'invalid JSON' }); return; }
      // 본문: { fav: [{code,name}], hold: [{code,name}] } — 넘어온 종류만 통째로 교체
      const out = {};
      for (const kind of ['fav', 'hold']) {
        if (!Array.isArray(b && b[kind])) continue;
        const seen = new Set(), rows = [];
        for (const it of b[kind].slice(0, 300)) {
          const code = String((it && it.code) || it || '').trim();
          if (!/^[0-9A-Za-z]{1,12}$/.test(code) || seen.has(code)) continue;
          seen.add(code); rows.push({ kind, code, name: _cut(it && it.name, 80) });
        }
        await sbWrite(`my_watchlist?kind=eq.${kind}`, 'DELETE');
        if (rows.length) await sbWrite('my_watchlist', 'POST', rows);
        out[kind] = rows.length;
      }
      json(200, { ok: true, saved: out });
    }).catch(e => json(500, { ok: false, error: e.message }));
    return true;
  }
  res.writeHead(405); res.end(); return true;
}

/* ── 단체상승 테마(관심종목 페이지) — 브라우저에 있던 테마 묶음을 서버에 통째로 보관(기기 간 동기화). 투자일지와 같은 토큰 ──
   my_themes 테이블의 id='all' 한 행에 { ts, themes:[{id,name,dates,codes,notes}] } 를 저장. 최신 ts 쪽이 이긴다(판단은 브라우저가 함). */
function handleThemes(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path !== '/themes') return false;
  accessCors(req, res, 'GET, POST, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const json = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  if (!ACCESS_LOG_TOKEN) { json(503, { ok: false, error: 'token not configured' }); return true; }
  if (!tokenOk(req)) { json(401, { ok: false, error: 'unauthorized' }); return true; }
  if (req.method === 'GET') {
    fetch(`${SUPABASE_URL}/rest/v1/my_themes?id=eq.all&select=payload`,
      { headers: { apikey: SUPABASE_SERVICE_KEY, Authorization: `Bearer ${SUPABASE_SERVICE_KEY}` } })
      .then(async r => { if (!r.ok) throw new Error(`db ${r.status}`); const a = await r.json(); json(200, { ok: true, payload: (a[0] && a[0].payload) || null }); })
      .catch(e => json(500, { ok: false, error: e.message }));
    return true;
  }
  if (req.method === 'POST') {
    readBody(req, 5e5).then(async raw => {
      let b; try { b = JSON.parse(raw); } catch (_) { json(400, { ok: false, error: 'invalid JSON' }); return; }
      if (!b || !Array.isArray(b.themes)) { json(400, { ok: false, error: 'themes required' }); return; }
      const themes = b.themes.slice(0, 200).map(t => ({
        id: _cut(t && t.id, 40), name: _cut(t && t.name, 60),
        dates: (Array.isArray(t && t.dates) ? t.dates : []).filter(d => /^\d{4}-\d{2}-\d{2}$/.test(d)).slice(0, 200),
        codes: (Array.isArray(t && t.codes) ? t.codes : []).map(c => String(c)).filter(c => /^[0-9A-Za-z]{1,12}$/.test(c)).slice(0, 100),
        notes: (Array.isArray(t && t.notes) ? t.notes : []).slice(0, 300).map(n => ({ id: _cut(n && n.id, 40), d: _cut(n && n.d, 12), t: _cut(n && n.t, 500) })),
      })).filter(t => t.id && t.name);
      const payload = { ts: Number(b.ts) || Date.now(), themes };
      await sbWrite('my_themes?id=eq.all', 'DELETE');
      await sbWrite('my_themes', 'POST', [{ id: 'all', payload }]);
      json(200, { ok: true, saved: themes.length, ts: payload.ts });
    }).catch(e => json(500, { ok: false, error: e.message }));
    return true;
  }
  res.writeHead(405); res.end(); return true;
}

/* ── 실시간 종목 기본 조건(기기 간 동기화) — 테마와 같은 토큰·같은 표(my_themes)의 별도 행 id='live_def'. payload={ts, cond|null}. null=처음 조건으로 되돌림 ── */
function cleanLiveCond(c) {
  if (!c || typeof c !== 'object' || Array.isArray(c)) return null;
  const str = v => (typeof v === 'string' || typeof v === 'number') ? String(v).slice(0, 40) : '';
  const out = { side: c.side === 'down' ? 'down' : 'up', min: Number(c.min) || 0, amt: Number(c.amt) || 0, lf: {} };
  for (const k of ['fg', 'ob', 'pg', 'cs', 'k6', 'k8', 'lp', 'mr', 'lq', 'oh']) out[k] = str(c[k]);
  for (const [k, v] of Object.entries(c.lf && typeof c.lf === 'object' ? c.lf : {}).slice(0, 60))
    if (/^[A-Za-z0-9_]{1,20}$/.test(k) && str(v) !== '') out.lf[k] = str(v);
  return out;
}
function handleLiveDefault(req, res) {
  if ((req.url || '').split('?')[0] !== '/live-default') return false;
  accessCors(req, res, 'GET, POST, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const json = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  if (!ACCESS_LOG_TOKEN) { json(503, { ok: false, error: 'token not configured' }); return true; }
  if (!tokenOk(req)) { json(401, { ok: false, error: 'unauthorized' }); return true; }
  if (req.method === 'GET') {
    sbGet('my_themes?id=eq.live_def&select=payload')
      .then(a => json(200, { ok: true, payload: (a[0] && a[0].payload) || null }))
      .catch(e => json(500, { ok: false, error: e.message }));
    return true;
  }
  if (req.method === 'POST') {
    readBody(req, 2e4).then(async raw => {
      let b; try { b = JSON.parse(raw); } catch (_) { json(400, { ok: false, error: 'invalid JSON' }); return; }
      if (!b || (b.cond !== null && !cleanLiveCond(b.cond))) { json(400, { ok: false, error: 'cond required' }); return; }
      const payload = { ts: Number(b.ts) || Date.now(), cond: b.cond === null ? null : cleanLiveCond(b.cond) };
      await sbWrite('my_themes?id=eq.live_def', 'DELETE');
      await sbWrite('my_themes', 'POST', [{ id: 'live_def', payload }]);
      json(200, { ok: true, ts: payload.ts });
    }).catch(e => json(500, { ok: false, error: e.message }));
    return true;
  }
  res.writeHead(405); res.end(); return true;
}

/* ── 실시간 종목 페이지: 등락률 상위 후보를 8초 캐시로 내려준다. 화면이 열려 있는 동안만 호출되고(요청이 올 때만 갱신),
   가격 자체는 브라우저가 웹소켓으로 따로 구독해 실시간으로 갱신한다.
   min=0(전체) : 전체 시장 KIS 등락률순위(FHPST01700000) 상위 30.
   min=10000|40000|100000(억원: 1조·4조·10조) : 순위 API엔 시총 필터가 없어, DB 최근 시총이 min 이상인 종목만 관심종목 시세(FHKST11300006, 30종목씩)로 훑어 등락률 상위를 고른다. */
const PREF_NAME_RE = /(우[A-C]?|우\(전환\)|[0-9]우[A-C]?)$/;
const isPreferred = (code, name) => PREF_NAME_RE.test(name || '') || /^\d{5}[5-9]$/.test(code) || /^\d{4}[0-9A-Z][KLM]$/.test(code);
let _liveUni = { at: 0, rows: [] };                 // [{code, cap(원)}] — DB 최근 시총 1조↑
async function loadLiveUniverse() {
  if (Date.now() - _liveUni.at < 3600e3 && _liveUni.rows.length) return _liveUni.rows;
  const d = await sbGet('daily_price?select=trade_date&order=trade_date.desc&limit=1');
  const rows = await sbGet(`daily_price?select=code,market_cap&trade_date=eq.${d[0].trade_date}&market_cap=gte.0&limit=3000`);   // 2026-12-01: 시총 하한 없음 — DB 전 종목(시총 기준은 호출한 쪽에서 거름)
  _liveUni = { at: Date.now(), rows: rows.map(r => ({ code: r.code, cap: Number(r.market_cap) })) };
  return _liveUni.rows;
}
async function fetchMultiPrice(codes) {                 // 관심종목 시세 — 최대 30종목/호출
  const q = new URLSearchParams();
  codes.forEach((c, i) => { q.set(`FID_COND_MRKT_DIV_CODE_${i + 1}`, 'J'); q.set(`FID_INPUT_ISCD_${i + 1}`, c); });
  await kisRestThrottle();
  const token = await getKisRestToken();
  const res = await fetch(`${KIS_REST_BASE}/uapi/domestic-stock/v1/quotations/intstock-multprice?${q}`, { headers: kisRestHeaders(token, 'FHKST11300006') });
  if (!res.ok) throw new Error(`multprice HTTP ${res.status}`);
  const j = await res.json();
  if (j.rt_cd !== '0') throw new Error(`multprice ${j.msg1 || j.rt_cd}`);
  return j.output || [];
}
const _liveTop = new Map();                             // min -> {at, rows, err}
const _liveBusy = new Map();
function refreshLiveTop(min, side = 'up') {
  const key = side === 'down' ? min + 'd' : min;
  if (_liveBusy.has(key)) return _liveBusy.get(key);
  const pr = _kisPrio.run(min > 1 ? 1 : 2, async () => {   // 시총 기준(1조↑ 등) 풀은 자동매매가 쓰므로 우선순위 1, 순위 목록은 화면 전용(2)
    const shares = c => listedSharesMap.get(c) || 0;
    try {
      let rows;
      let loseRows = null;
      let allUp = null, allDn = null;
      if (!min) {
        const r = side === 'down' ? await fetchFallRateRank(30) : await fetchChangeRateRank(30);
        rows = r.map(o => ({ code: o.stck_shrn_iscd || o.mksc_shrn_iscd, name: o.hts_kor_isnm || '', price: safeNum(o.stck_prpr), changePct: safeNum(o.prdy_ctrt), vol: safeNum(o.acml_vol), amt: safeNum(o.acml_tr_pbmn), high: safeNum(o.stck_hgpr) }));
        try {   // 순위 응답에는 시가가 없어 멀티시세로 보강(1회 호출)
          const ids = rows.map(r => r.code).filter(Boolean).slice(0, 30);
          const mpr = await fetchMultiPrice(ids), mp = new Map(mpr.map(o => [o.inter_shrn_iscd, safeNum(o.inter2_oprc)])), mh = new Map(mpr.map(o => [o.inter_shrn_iscd, safeNum(o.inter2_hgpr)]));
          rows.forEach(r => { const op = mp.get(r.code); if (op > 0) r.open = op; const hp = mh.get(r.code); if (hp > 0) r.high = hp; });
        } catch (_) { /* 시가 없이 진행 */ }
      } else {
        const uni = (await loadLiveUniverse()).filter(u => u.cap >= min * 1e8);
        const all = [];
        for (let i = 0; i < uni.length; i += 30) {
          const out = await fetchMultiPrice(uni.slice(i, i + 30).map(u => u.code));
          out.forEach(o => all.push({ code: o.inter_shrn_iscd, name: o.inter_kor_isnm || '', price: safeNum(o.inter2_prpr), open: safeNum(o.inter2_oprc), high: safeNum(o.inter2_hgpr), changePct: safeNum(o.prdy_ctrt), vol: safeNum(o.acml_vol), amt: safeNum(o.acml_tr_pbmn) }));
        }
        const okAll = all.filter(r => r.code && r.price > 0);
        const upAll = okAll.slice().sort((a, b) => b.changePct - a.changePct), dnAll = okAll.slice().sort((a, b) => a.changePct - b.changePct);
        rows = upAll.slice(0, 40); allUp = upAll;     // 화면에서 이평선 등 조건을 걸면 상위 40위 밖 종목도 봐야 해서 전체도 보관
        loseRows = dnAll.slice(0, 40); allDn = dnAll;
      }
      const fin = arr => { let x = arr.filter(r => r.code && (min === 1 || !isPreferred(r.code, r.name))).map((r, i) => ({ ...r, rank: i + 1, shares: shares(r.code), cap: shares(r.code) * r.price }));
        if (min > 1) x = x.filter(r => !r.cap || r.cap >= min * 1e8);   // 실시간 가격으로 다시 계산한 시총이 기준 아래로 내려간 종목 제외
        return x; };
      const put = (k, arr, all) => _liveTop.set(k, { at: Date.now(), err: arr.length ? null : '순위 응답 없음', rows: arr, all: all || arr });
      if (loseRows) { put(min, fin(rows), fin(allUp)); put(min + 'd', fin(loseRows), fin(allDn)); }   // 시총 필터(유니버스 방식)는 한 번 조회로 상승·하락 둘 다 채움
      else put(key, fin(rows));
    } catch (e) { const old = _liveTop.get(key); _liveTop.set(key, { at: Date.now(), rows: old ? old.rows : [], all: old ? old.all : undefined, err: e.message }); }
    finally { _liveBusy.delete(key); }
  });
  _liveBusy.set(key, pr);
  return pr;
}
/* ── 장초 상승 포착(시동) 추적기(2026-11-25): 시총 하한~상한 유니버스를 KIS 멀티시세(30종목/호출)로 1분마다 훑어 종목별 시세 이력을 쌓는다.
   자동매매(auto.js selectIgnite)가 이 이력으로 "거래가 붙으며 오르기 시작하는" 종목을 판정. 켜진 장초 상승 포착 전략이 있을 때만 09:00~14:35 동안 돈다. ── */
const IGN = require('./ignite');
const _ign = { tr: IGN.createTracker(), day: '', rows: new Map(), at: 0, err: null, uni: { key: '', at: 0, rows: [] }, busy: null };
async function loadIgniteUniverse(minEok, maxEok) {
  const key = `${minEok}|${maxEok}`;
  if (_ign.uni.key === key && Date.now() - _ign.uni.at < 3600e3 && _ign.uni.rows.length) return _ign.uni.rows;
  const d = await sbGet('daily_price?select=trade_date&order=trade_date.desc&limit=1');
  const rows = [];
  for (let off = 0; off < 4000; off += 1000) {
    const part = await sbGet(`daily_price?select=code,market_cap&trade_date=eq.${d[0].trade_date}&market_cap=gte.${minEok * 1e8}${maxEok > 0 ? `&market_cap=lt.${maxEok * 1e8}` : ''}&order=code.asc&limit=1000&offset=${off}`);
    rows.push(...part.map(r => ({ code: r.code, cap: Number(r.market_cap) })));
    if (part.length < 1000) break;
  }
  _ign.uni = { key, at: Date.now(), rows };
  return rows;
}
function igniteScan(P) {
  if (_ign.busy) return _ign.busy;
  const pr = _kisPrio.run(1, async () => {
    try {
      const day = kstDateStr();
      if (_ign.day !== day) { _ign.tr.reset(); _ign.rows.clear(); _ign.day = day; }
      const uni = (await loadIgniteUniverse(P.capMinEok == null ? 3000 : +P.capMinEok || 0, +P.capMaxEok || 0)).filter(u => !isPreferred(u.code, ''));
      const now = Date.now(), min = kstMinutesNow(), got = [];
      for (let i = 0; i < uni.length; i += 30) {
        const out = await fetchMultiPrice(uni.slice(i, i + 30).map(u => u.code));
        out.forEach(o => { const r = { code: o.inter_shrn_iscd, name: o.inter_kor_isnm || '', price: safeNum(o.inter2_prpr), open: safeNum(o.inter2_oprc), high: safeNum(o.inter2_hgpr), changePct: safeNum(o.prdy_ctrt), vol: safeNum(o.acml_vol), amt: safeNum(o.acml_tr_pbmn) }; if (r.code && r.price > 0) got.push(r); });
      }
      _ign.tr.ingest(got, now, min);
      for (const r of got) _ign.rows.set(r.code, r);
      _ign.at = now; _ign.err = null;
    } catch (e) { _ign.err = e.message; }
    finally { _ign.busy = null; }
  });
  _ign.busy = pr;
  return pr;
}
/* 장초 상승 포착 대상(2026-12-07): 노필터 종목 '거래대금 상위 70 중 상승(0%↑)' 목록 — 서버 캐시(45초)를 쓰고 오래되면 새로 받는다 */
async function liveAmtUpCodes() {
  let c = _liveAll.get('amtup');
  if (!c || !c.rows || Date.now() - c.at > 45000) { await refreshLiveAll('amtup', false); c = _liveAll.get('amtup'); }
  return { codes: new Set(((c && c.rows) || []).map(r => r.code)), at: c ? c.at : 0, err: c ? c.err : '목록 없음' };
}
async function ignitePool(P) {
  if (!_ign.at || Date.now() - _ign.at > 45000) await igniteScan(P);
  return { rows: [..._ign.rows.values()], get: c => _ign.tr.get(c), scanAt: _ign.at ? new Date(_ign.at).toISOString() : null, scanErr: _ign.err, size: _ign.tr.size() };
}
/* 켜진 장초 상승 포착 전략이 있으면 평일 08:59~14:36 에 1분마다(자동매매 선정과 별개로) 이력을 쌓는다 */
let _ignTick = false;
setInterval(async () => {
  if (_ignTick) return; _ignTick = true;
  try {
    const d = kstDateStr(), m = kstMinutesNow(), dow = new Date(`${d}T00:00:00Z`).getUTCDay();
    if (dow === 0 || dow === 6 || KRX_HOLIDAYS.has(d) || m < 8 * 60 + 59 || m > 14 * 60 + 36) return;
    const P = typeof autoTrade !== 'undefined' && autoTrade.igniteParams ? await autoTrade.igniteParams() : null;
    if (P) await igniteScan(P);
  } catch (e) { console.error('[시동] 추적 실패:', e.message); } finally { _ignTick = false; }
}, 60000).unref();
/* ── 실시간 종목 참고 지표(2026-11-13): KIS 주식현재가 시세(FHKST01010100)에서 프로그램 순매수(당일 누적)·회전율·52주 고가를 종목별로 조회. 30초 캐시.
   웹소켓 슬롯을 쓰지 않고 REST만 사용. 필드명은 실서버 확인 전 → /live-power?code=종목&raw=1 로 원본 확인 ── */
const _power = new Map();   // code -> {at, v}
const POWER_TTL = 30e3;
async function fetchPower(code, raw) {
  const c = _power.get(code);
  if (!raw && c && Date.now() - c.at < POWER_TTL) return c.v;
  await kisRestThrottle();
  const token = await getKisRestToken();
  const res = await fetch(`${KIS_REST_BASE}/uapi/domestic-stock/v1/quotations/inquire-price?FID_COND_MRKT_DIV_CODE=J&FID_INPUT_ISCD=${code}`, { headers: kisRestHeaders(token, 'FHKST01010100') });
  const j = await res.json().catch(() => ({}));
  if (raw) return { http: res.status, body: j };
  if (!res.ok || j.rt_cd !== '0') { const v = { err: j.msg1 || ('HTTP ' + res.status) }; _power.set(code, { at: Date.now() - POWER_TTL + 10e3, v }); return v; }   // 실패는 10초 뒤 재시도
  const v = parseQuotePower(j.output, v2 => safeNum(v2, null)) || { err: '응답 없음' };
  _power.set(code, { at: Date.now(), v }); return v;
}
function handleLivePower(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path !== '/live-power') return false;
  accessCors(req, res, 'GET, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const sp = new URLSearchParams((req.url.split('?')[1]) || '');
  const json = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  const one = (sp.get('code') || '').trim();
  if (one && sp.get('raw') === '1') {
    if (!/^[0-9A-Z]{6}$/.test(one)) { json(400, { ok: false, error: 'bad code' }); return true; }
    fetchPower(one, true).then(r => json(200, { ok: true, ...r })).catch(e => json(500, { ok: false, error: e.message }));
    return true;
  }
  const codes = (sp.get('codes') || '').split(',').map(x => x.trim()).filter(x => /^[0-9A-Z]{6}$/.test(x)).slice(0, 25);
  if (!codes.length) { json(400, { ok: false, error: 'codes required' }); return true; }
  (async () => {
    const rows = {};
    for (const c of codes) { try { rows[c] = await fetchPower(c); } catch (e) { rows[c] = { err: e.message }; } }
    json(200, { ok: true, ts: Date.now(), rows });
  })();
  return true;
}

/* ── 구독 현황 모니터링(2026-11-13): 슬롯 사용량 · 실시간/폴링 종목 · 접속 수 ── */
function handleSubStatus(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path !== '/sub-status') return false;
  accessCors(req, res, 'GET, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const reqCnt = new Map();
  for (const c of wsClients) for (const code of c.subscribedCodes) reqCnt.set(code, (reqCnt.get(code) || 0) + 1);
  const hi = new Set(_subAlloc.order.filter(o => o.hi).map(o => o.code));
  const tradeHeld = tradeHeldCodes();
  const row = code => ({ code, clients: reqCnt.get(code) || 0, hi: hi.has(code), trade: tradeHeld.has(code) });
  res.writeHead(200, { 'content-type': 'application/json', 'cache-control': 'no-store' });
  res.end(JSON.stringify({
    ok: true, ts: Date.now(), kisWsReady, limit: KIS_SUB_SLOT_LIMIT, kisHardLimit: 41,
    used: currentKisSubs.size, price: currentKisSubs.size, program: 0,
    clients: wsClients.size, requested: reqCnt.size,
    live: [...currentKisSubs].map(row), polled: [..._subAlloc.polled].map(row),
    tradeKick: { ..._kickStat, held: [..._tradeHeld] },
    poll: { intervalMs: SUB_POLL_MS, windowOpen: pollWindowOpen(), lastAt: _subPoll.at || null, lastCount: _subPoll.n, err: _subPoll.err },
  }));
  return true;
}

/* ── 노필터 종목 리스트(사이트 "실시간 종목" 맨 아래 카드): 일반종목 + ETF(인버스·레버리지 포함) + 우선주까지 걸러내지 않고
   KIS 순위(등락률 상/하위·거래대금)를 그대로 돌려준다. 자동 갱신 없이 사이트에서 누를 때만 호출(5초 캐시). 순위 API 한 번에 30종목 → 코스피·코스닥 따로 받아 합쳐 상위 50. ── */
const _liveAll = new Map();
const kindOfName = (code, name) => /인버스|곱버스|레버리지|2X|3X/i.test(name) ? 'ETF' : /ETN/.test(name) ? 'ETN'
  : /KODEX|TIGER|KBSTAR|ARIRANG|HANARO|KOSEF|SOL |ACE |RISE |PLUS |TIMEFOLIO|WON |BNK |마이티|히어로즈|KIWOOM|1Q /.test(name) ? 'ETF' : isPreferred(code, name) ? '우선주' : /스팩/.test(name) ? '스팩' : '일반';
/* 시가총액용 상장주식수: 순위 응답(거래대금순위에만 lstn_stcn 있음) → 우리 DB 캐시 → KIS 주식현재가(lstn_stcn) 순. 한 번 받으면 하루 동안 기억 */
const _sharesCache = new Map();   // code -> {at, n}
const _sectorCache = new Map();   // code -> 업종명(KIS inquire-price bstp_kor_isnm)
async function fetchShares(code) {
  const c = _sharesCache.get(code);
  if (c && Date.now() - c.at < 24 * 3600e3) return c.n;
  try {
    await kisRestThrottle();
    const token = await getKisRestToken();
    const res = await fetch(`${KIS_REST_BASE}/uapi/domestic-stock/v1/quotations/inquire-price?FID_COND_MRKT_DIV_CODE=J&FID_INPUT_ISCD=${code}`, { headers: kisRestHeaders(token, 'FHKST01010100') });
    const j = await res.json().catch(() => ({}));
    const n = res.ok && j.rt_cd === '0' ? Number(String(j.output && j.output.lstn_stcn || '').replace(/,/g, '')) || null : null;
    if (n) _sharesCache.set(code, { at: Date.now(), n });
    if (res.ok && j.output && j.output.bstp_kor_isnm) _sectorCache.set(code, String(j.output.bstp_kor_isnm));
    return n;
  } catch (_) { return null; }
}
let _etfList = { at: 0, rows: [] };
async function loadEtfList() {
  if (Date.now() - _etfList.at < 3600e3 && _etfList.rows.length) return _etfList.rows;
  const rows = await sbGet('etf_master?select=code,name&limit=3000');
  _etfList = { at: Date.now(), rows: rows.map(r => ({ code: r.code, name: r.name || '' })) };
  return _etfList.rows;
}
async function refreshLiveAll(sort, etf) {
  const key = etf ? 'etf:' + sort : sort;
  const amtUp = sort === 'amtup'; if (amtUp) sort = 'amt';   // 거래대금 순 + 상승(등락률 0% 이상)만
  const pr = _kisPrio.run(2, async () => {
    if (etf) {   // ETF만: 순위 API 상위 30에는 ETF가 거의 안 들어와서, 사이트가 추적하는 ETF 전 종목을 멀티시세로 직접 조회
      const list = await loadEtfList(), out = [];
      for (let i = 0; i < list.length; i += 30) out.push(...(await fetchMultiPrice(list.slice(i, i + 30).map(u => u.code))));
      const nm = new Map(list.map(u => [u.code, u.name]));
      let rows = out.map(o => ({ code: o.inter_shrn_iscd, name: nm.get(o.inter_shrn_iscd) || o.inter_kor_isnm || '', kind: 'ETF', price: safeNum(o.inter2_prpr), changePct: safeNum(o.prdy_ctrt), vol: safeNum(o.acml_vol), amt: safeNum(o.acml_tr_pbmn) })).filter(r => r.code && r.price > 0);
      rows.sort(sort === 'amt' ? (a, b) => b.amt - a.amt : sort === 'down' ? (a, b) => a.changePct - b.changePct : (a, b) => b.changePct - a.changePct);
      if (amtUp) rows = rows.filter(r => r.changePct >= 0);
      rows = rows.slice(0, 70).map((r, i) => ({ ...r, rank: i + 1 }));
      _liveAll.set(key, { at: Date.now(), rows, err: rows.length ? null : 'ETF 시세 없음' });
      return;
    }
    /* 2026-12-05: 순위 API는 한 번에 30개가 한계 → 코스피(0001)·코스닥(1001)을 따로 받아 합친 뒤 정렬해 상위 50개 */
    const one = (iscd) => sort === 'amt' ? fetchVolumeRank(30, iscd) : sort === 'down' ? fetchFallRateRank(30, iscd) : fetchChangeRateRank(30, iscd);
    let raw = [];
    for (const iscd of ['0001', '1001']) raw.push(...await one(iscd));
    const _cnt = { ks: raw.length };
    /* 코스피·코스닥 중 한쪽이 빈 응답이어도 빠지지 않도록 전체(0000) 상위 30도 함께 받아 합집합 */
    raw.push(...await one('0000'));
    const seen = new Set(); raw = raw.filter(o => { const c = o.stck_shrn_iscd || o.mksc_shrn_iscd; if (!c || seen.has(c)) return false; seen.add(c); return true; });
    const kn = (o) => sort === 'amt' ? Number(o.acml_tr_pbmn) || 0 : Number(o.prdy_ctrt) || 0;
    raw.sort(sort === 'down' ? (a, b) => kn(a) - kn(b) : (a, b) => kn(b) - kn(a));
    /* 거래대금 순위는 시장별 30개가 한계라 최대 60개 — 70위까지 채우려고 최근 거래일 DB 거래대금 상위 100 종목(등록 종목)의 현재 시세를 추가로 받아 합친다 */
    if (sort === 'amt') {
      try {
        const dd = await sbGet('daily_price?select=trade_date&code=eq.005930&order=trade_date.desc&limit=1');
        const top = dd[0] ? await sbGet(`daily_price?select=code&trade_date=eq.${dd[0].trade_date}&trade_amount=not.is.null&order=trade_amount.desc&limit=100`) : [];
        const have = new Set(raw.map(o => o.stck_shrn_iscd || o.mksc_shrn_iscd));
        const extra = top.map(x => x.code).filter(c => !have.has(c));
        for (let i = 0; i < extra.length; i += 30) {
          for (const o of await fetchMultiPrice(extra.slice(i, i + 30))) raw.push({ stck_shrn_iscd: o.inter_shrn_iscd, hts_kor_isnm: o.inter_kor_isnm || '', stck_prpr: o.inter2_prpr, prdy_ctrt: o.prdy_ctrt, acml_vol: o.acml_vol, acml_tr_pbmn: o.acml_tr_pbmn });
        }
        const seen2 = new Set(); raw = raw.filter(o => { const c = o.stck_shrn_iscd || o.mksc_shrn_iscd; if (!c || seen2.has(c)) return false; seen2.add(c); return true; });
        raw.sort((a, b) => kn(b) - kn(a));
      } catch (_) { /* 보강 실패해도 순위 API 결과는 그대로 */ }
    }
    if (amtUp) raw = raw.filter(o => (Number(o.prdy_ctrt) || 0) >= 0);
    raw = raw.slice(0, 70);
    const rows = raw.map((o, i) => { const code = o.stck_shrn_iscd || o.mksc_shrn_iscd, name = o.hts_kor_isnm || '';
      const sh = Number(o.lstn_stcn) || null; if (sh) _sharesCache.set(code, { at: Date.now(), n: sh });
      return { rank: i + 1, code, name, sec: _sectorCache.get(code) || null, kind: kindOfName(code, name), price: safeNum(o.stck_prpr), changePct: safeNum(o.prdy_ctrt), vol: safeNum(o.acml_vol), amt: safeNum(o.acml_tr_pbmn) }; }).filter(r => r.code);
    for (const r of rows) {   // 시가총액(원) = 현재가 × 상장주식수 — ETF·주식수 모르는 종목은 null
      let n = (_sharesCache.get(r.code) || {}).n || listedSharesMap.get(r.code) || null;
      if (!n && r.kind !== 'ETF' && r.kind !== 'ETN') n = await fetchShares(r.code);
      r.cap = n && r.price ? Math.round(r.price * n) : null;
      if (!r.sec) r.sec = _sectorCache.get(r.code) || null;
    }
    _liveAll.set(key, { at: Date.now(), rows, err: rows.length ? null : '순위 응답 없음' });
  });
  await pr;
}
/* 2026-12-05: 노필터 종목 일별 스냅샷 — 2026-12-07(월)부터 거래일 20:05(KST)에 거래대금·상승률·하락률 상위 70(전체 시장)을 live_all_snap 에 저장 */
const LIVE_SNAP_START = '2026-12-07', LIVE_SNAP_MIN = 20 * 60 + 5;
let _liveSnapDone = null;
async function runLiveSnapshot() {
  const today = kstDateStr();
  if (_liveSnapDone === today || today < LIVE_SNAP_START || kstMinutesNow() < LIVE_SNAP_MIN || kstMinutesNow() > 23 * 60 + 30) return;
  const dow = new Date(`${today}T00:00:00Z`).getUTCDay();
  if (dow === 0 || dow === 6 || KRX_HOLIDAYS.has(today)) { _liveSnapDone = today; return; }
  _liveSnapDone = today;
  try {
    const have = await sbGet(`live_all_snap?select=sort&trade_date=eq.${today}&limit=1`);
    if (have.length) { console.log(`[노필터스냅샷] ${today} 이미 저장됨 — 생략`); return; }
    const out = [];
    for (const sort of ['amt', 'up', 'down']) {
      await refreshLiveAll(sort, false);
      const c = _liveAll.get(sort);
      if (!c || !c.rows || !c.rows.length) throw new Error(`${sort} 순위 비어있음: ${c && c.err}`);
      for (const r of c.rows) out.push({ trade_date: today, sort, rank: r.rank, code: r.code, name: r.name, kind: r.kind, sec: r.sec || null, price: r.price, change_pct: r.changePct, vol: r.vol, amt: r.amt, cap: r.cap });
    }
    await sbWrite('live_all_snap?on_conflict=trade_date,sort,code', 'POST', out);
    console.log(`[노필터스냅샷] ${today} ${out.length}행 저장 완료`);
  } catch (err) {
    console.error('[노필터스냅샷] 저장 실패(다음 점검에 재시도):', err.message);
    _liveSnapDone = null;
  }
}
setInterval(() => { runLiveSnapshot().catch(() => {}); }, 60 * 1000).unref();
function handleLiveAll(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path !== '/live-all') return false;
  accessCors(req, res, 'GET, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const q = new URLSearchParams((req.url.split('?')[1]) || '').get('sort');
  const sort = q === 'down' ? 'down' : q === 'amt' ? 'amt' : q === 'amtup' ? 'amtup' : 'up';
  const etf = new URLSearchParams((req.url.split('?')[1]) || '').get('etf') === '1', key = etf ? 'etf:' + sort : sort;
  const send = () => { const c = _liveAll.get(key) || { at: 0, rows: [], err: '없음' }; res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify({ ok: !c.err, ts: c.at, err: c.err, sort, rows: c.rows })); };
  const c = _liveAll.get(key);
  if (c && Date.now() - c.at < 5000) { send(); return true; }
  refreshLiveAll(sort, etf).then(send).catch(e => { res.writeHead(500, { 'content-type': 'application/json' }); res.end(JSON.stringify({ ok: false, error: e.message })); });
  return true;
}

function handleLiveTop(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path !== '/live-top') return false;
  accessCors(req, res, 'GET, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const m = Number(new URLSearchParams((req.url.split('?')[1]) || '').get('min')) || 0;
  const min = [1, 10000, 40000, 100000].includes(m) ? m : 0;   // 1 = 추적 종목 전체(주도주 상황판)
  const side = new URLSearchParams((req.url.split('?')[1]) || '').get('side') === 'down' ? 'down' : 'up';
  const ckey = side === 'down' ? min + 'd' : min;
  const wantAll = new URLSearchParams((req.url.split('?')[1]) || '').get('all') === '1';   // 조건 필터용: 상위 40위 밖 종목까지 전체(1조↑ 방식일 때만)
  const send = () => { const c = _liveTop.get(ckey) || { at: 0, rows: [], err: '없음' }; res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify({ ok: !c.err, ts: c.at, err: c.err, min, side, rows: wantAll && c.all ? c.all : c.rows })); };
  const c = _liveTop.get(ckey);
  if (c && Date.now() - c.at < (min === 1 ? 50e3 : 8000)) { send(); return true; }   // 전체(454종목 = 16회 호출)는 1분에 한 번만
  refreshLiveTop(min, side).then(send).catch(e => { res.writeHead(500, { 'content-type': 'application/json' }); res.end(JSON.stringify({ ok: false, error: e.message })); });
  return true;
}

/* ── 외국인·기관 잠정(추정) 순매수: KIS 종목별 외인기관 추정가집계(HHPTJ04160200). 증권사 직원이 입력·집계하는 값이라
   외국인 09:30·11:20·13:20·14:30, 기관 10:00·11:20·13:20·14:30 경에만 갱신된다(실시간 체결 합계 아님). 수량만 주므로 금액은 화면에서 현재가를 곱해 추정.
   응답 필드명을 아직 실서버로 확인하지 못해 이름 패턴(frgn…ntby_qty / orgn…ntby_qty)으로 읽는다. /live-flow?code=종목&raw=1 로 원본 확인. ── */
const _flowEst = new Map();                              // code -> {at, v}
const FLOW_TTL = 60e3;
const BSOP_HOUR = { 1: '09:30', 2: '10:00', 3: '11:20', 4: '13:20', 5: '14:30' };
function parseFlowEst(j) {
  const o2 = j && (j.output2 || j.output);
  const rows = Array.isArray(o2) ? o2 : (o2 && typeof o2 === 'object' ? [o2] : []);
  const pick = (r, re) => { const k = Object.keys(r).find(x => re.test(x)); return k == null ? null : (r[k] === '' || r[k] == null ? null : Number(String(r[k]).replace(/,/g, ''))); };
  let best = null;
  rows.forEach(r => {
    const f = pick(r, /frgn.*ntby_qty|frgn.*qty/i), o = pick(r, /orgn.*ntby_qty|orgn.*qty/i);
    const gb = Number(r.bsop_hour_gb) || 0;
    if ((f == null || !f) && (o == null || !o)) return;     // 아직 입력 전(빈값·0)
    if (!best || gb >= best.gb) best = { gb, f, o };
  });
  const lastF = {}, lastO = {};
  rows.forEach(r => { const gb = Number(r.bsop_hour_gb) || 0, f = pick(r, /frgn.*ntby_qty|frgn.*qty/i), o = pick(r, /orgn.*ntby_qty|orgn.*qty/i);
    if (f) { if (!(lastF.gb >= gb)) { lastF.gb = gb; lastF.v = f; } } if (o) { if (!(lastO.gb >= gb)) { lastO.gb = gb; lastO.v = o; } } });
  /* KIS 가 슬롯 시각(예 10:00) 전에 그 슬롯 행에 값을 미리 채워 보내는 경우가 있어, 아직 오지 않은 시각은 표시하지 않고 지금 시각(현재 집계 기준)으로 표기 */
  const nm = kstMinutesNow(), nowHM = `${String(Math.floor(nm / 60)).padStart(2, '0')}:${String(nm % 60).padStart(2, '0')}`;
  const cap = t => t && t > nowHM ? nowHM : t;
  return { fq: lastF.v == null ? null : lastF.v, ft: lastF.gb ? cap(BSOP_HOUR[lastF.gb] || null) : null, oq: lastO.v == null ? null : lastO.v, ot: lastO.gb ? cap(BSOP_HOUR[lastO.gb] || null) : null };
}
/* ── 마감 뒤(NXT 시간 ~20시)에도 외국인·기관 수급을 채우는 보완 (2026-11-16) ──
   KIS 잠정 집계(HHPTJ04160200)는 장중 슬롯(14:30까지)만 값이 있고 마감 뒤엔 비어요. 그래서 비면 차례로:
   ① 주식현재가 투자자(FHKST01010900)의 오늘자 행(마감 뒤 집계, 정규장 기준) ② 장중 마지막 잠정값(14:40·15:05·15:25에 상위 종목을 미리 받아 저장) */
const _flowSnap = new Map();                              // code -> {d, fq, ft, oq, ot}
let _flowSnapLoaded = false, _flowSnapDirty = false, _flowFbLog = 0;
async function flowSnapLoad() {
  if (_flowSnapLoaded) return;
  _flowSnapLoaded = true;
  try {
    const r = await sbGet('auto_config?select=value&key=eq.flow_snap&limit=1');
    const v = r && r[0] && r[0].value;
    if (v && v.d === kstDateStr() && v.rows) Object.entries(v.rows).forEach(([c, x]) => { if (!_flowSnap.has(c)) _flowSnap.set(c, { d: v.d, ...x }); });
  } catch (_) {}
}
async function flowSnapSave() {
  if (!_flowSnapDirty) return;
  _flowSnapDirty = false;
  const d = kstDateStr(), rows = {};
  _flowSnap.forEach((x, c) => { if (x.d === d) rows[c] = { fq: x.fq, ft: x.ft, oq: x.oq, ot: x.ot }; });
  try { await sbWrite('auto_config?on_conflict=key', 'POST', [{ key: 'flow_snap', value: { d, rows }, updated_at: new Date().toISOString() }]); } catch (e) { _flowSnapDirty = true; console.error('[수급 스냅샷] 저장 실패:', e.message); }
}
function flowSnapPut(code, v) {
  const d = kstDateStr(), old = _flowSnap.get(code);
  const o = old && old.d === d ? old : { d };
  const n = { d, fq: v.fq != null ? v.fq : (o.fq == null ? null : o.fq), ft: v.fq != null ? v.ft : (o.ft || null), oq: v.oq != null ? v.oq : (o.oq == null ? null : o.oq), ot: v.oq != null ? v.ot : (o.ot || null) };
  if (!old || old.fq !== n.fq || old.oq !== n.oq || old.ft !== n.ft || old.ot !== n.ot) { _flowSnap.set(code, n); _flowSnapDirty = true; }
}
/* 정규장 마감 집계(주식현재가 투자자의 오늘자 행) */
async function flowDay(code) {
  const d = kstDateStr();
  try {
    const r = await kisQuoteGet('/uapi/domestic-stock/v1/quotations/inquire-investor', 'FHKST01010900', { FID_COND_MRKT_DIV_CODE: 'J', FID_INPUT_ISCD: code });
    const row = r.ok ? parseInvestor(r.body).find(x => x.d === d.replace(/-/g, '')) : null;
    if (_flowFbLog++ < 8) console.log(`[수급 대체] ${code} 오늘자 투자자 행: ${row ? `외국인 ${row.frgnQ} · 기관 ${row.orgnQ}` : (r.ok ? '없음' : 'HTTP ' + r.http)}`);
    if (row && (row.frgnQ || row.orgnQ)) return { fq: row.frgnQ || null, ft: '마감', oq: row.orgnQ || null, ot: '마감', src: 'day' };
  } catch (_) {}
  return null;
}
async function flowFallback(code) {
  await flowSnapLoad();
  const d = kstDateStr();
  if (kstMinutesNow() >= 930) { const fd = await flowDay(code); if (fd) return fd; }
  const s = _flowSnap.get(code);
  if (s && s.d === d && (s.fq != null || s.oq != null)) return { fq: s.fq, ft: s.ft, oq: s.oq, ot: s.ot, src: 'snap' };
  return null;
}
async function fetchFlowEst(code, raw) {
  const c = _flowEst.get(code);
  if (!raw && c && Date.now() - c.at < FLOW_TTL) return c.v;
  /* 15:45 이후엔 14:30 잠정치 대신 정규장 마감 집계를 우선(마감 집계가 아직 안 올라왔으면 아래 잠정치 그대로) */
  if (!raw && kstMinutesNow() >= 945 && !(c && c.v && c.v.src === 'day')) {
    const dv = await flowDay(code);
    if (dv) { _flowEst.set(code, { at: Date.now(), v: dv }); return dv; }
  }
  await kisRestThrottle();
  const token = await getKisRestToken();
  const res = await fetch(`${KIS_REST_BASE}/uapi/domestic-stock/v1/quotations/investor-trend-estimate?${new URLSearchParams({ MKSC_SHRN_ISCD: code })}`, { headers: kisRestHeaders(token, 'HHPTJ04160200'), signal: AbortSignal.timeout(8000) });
  const j = await res.json().catch(() => ({}));
  if (raw) return { http: res.status, body: j };
  let v = (!res.ok || j.rt_cd !== '0') ? { err: j.msg1 || ('HTTP ' + res.status) } : parseFlowEst(j);
  if (v.err || (v.fq == null && v.oq == null)) {   // 비었거나 실패 → 마감 뒤 대체값
    const fb = await flowFallback(code).catch(() => null);
    if (fb) v = fb;
  } else { v.src = 'est'; flowSnapPut(code, v); }
  _flowEst.set(code, { at: v.err ? Date.now() - FLOW_TTL + 15e3 : Date.now(), v });   // 실패는 15초 뒤 재시도
  return v;
}
/* 장중 마지막 잠정값 미리 받기: 14:40·15:05·15:25 에 등락률 상위 종목(1조↑·전체)을 낮은 우선순위로 조회해 저장 */
const _flowWarmDone = new Set();
async function flowWarm() {
  const d = kstDateStr(), m = kstMinutesNow(), dow = new Date(`${d}T00:00:00Z`).getUTCDay();
  if (dow === 0 || dow === 6 || KRX_HOLIDAYS.has(d)) return;
  const slot = [880, 905, 925].filter(t => m >= t && m < t + 8)[0];
  const id = slot != null ? d + slot : null;
  if (!id || _flowWarmDone.has(id)) return;
  _flowWarmDone.add(id);
  await flowSnapLoad();
  await _kisPrio.run(2, async () => {
    const seen = new Map();
    for (const k of [1, 0]) {   // 1 = DB 전 종목 풀(자동매매), 0 = 증권사 상승률 순위
      await refreshLiveTop(k, 'up').catch(() => {});
      const x = _liveTop.get(k); ((x && (x.all || x.rows)) || []).forEach(r => { if (r && r.code && !seen.has(r.code)) seen.set(r.code, r.changePct || 0); });
    }
    const codes = [...seen.entries()].sort((a, b) => b[1] - a[1]).slice(0, 45).map(x => x[0]);
    let n = 0;
    for (const code of codes) { try { const v = await fetchFlowEst(code); if (v && v.src === 'est') n++; } catch (_) {} }
    await flowSnapSave();
    console.log(`[수급 스냅샷] ${d} ${Math.floor(slot / 60)}:${String(slot % 60).padStart(2, '0')} 상위 ${codes.length}종목 중 ${n}종목 잠정값 저장`);
  });
}
setInterval(() => { flowWarm().catch(e => console.error('[수급 스냅샷] 실패:', e.message)); }, 60e3).unref();
function handleLiveFlow(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path !== '/live-flow') return false;
  accessCors(req, res, 'GET, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const sp = new URLSearchParams((req.url.split('?')[1]) || '');
  const json = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  const one = (sp.get('code') || '').trim();
  if (one && sp.get('raw') === '1') {
    if (!/^[0-9A-Z]{6}$/.test(one)) { json(400, { ok: false, error: 'bad code' }); return true; }
    fetchFlowEst(one, true).then(r => json(200, { ok: true, ...r })).catch(e => json(500, { ok: false, error: e.message }));
    return true;
  }
  const codes = (sp.get('codes') || '').split(',').map(x => x.trim()).filter(x => /^[0-9A-Z]{6}$/.test(x)).slice(0, 30);
  if (!codes.length) { json(400, { ok: false, error: 'codes required' }); return true; }
  (async () => {
    const rows = {};
    await Promise.all(codes.map(async c => { try { rows[c] = await fetchFlowEst(c); } catch (e) { rows[c] = { err: e.message }; } }));   // 병렬 — KIS 호출 속도는 throttle 이 조절
    json(200, { ok: true, ts: Date.now(), rows });
  })();
  return true;
}

/* ── 체결강도(2026-11-15): KIS 주식현재가 체결(FHKST01010300)의 당일 체결강도(tday_rltv). 실시간 종목 "체결강도 100%↑" 조건용. 종목별 20초 캐시 ── */
const _cttr = new Map();
const CTTR_TTL = 20e3;
async function fetchCttr(code) {
  const c = _cttr.get(code);
  if (c && Date.now() - c.at < CTTR_TTL) return c.v;
  const r = await kisQuoteGet('/uapi/domestic-stock/v1/quotations/inquire-ccnl', 'FHKST01010300', { FID_COND_MRKT_DIV_CODE: 'J', FID_INPUT_ISCD: code });
  const r0 = Array.isArray(r.body && r.body.output) ? r.body.output[0] : null;
  const n = r0 && r0.tday_rltv !== '' && r0.tday_rltv != null ? Number(String(r0.tday_rltv).replace(/,/g, '')) : null;
  const v = r.ok && Number.isFinite(n) ? { cttr: n } : { err: (r.body && r.body.msg1) || ('HTTP ' + r.http) };
  _cttr.set(code, { at: Date.now() - (v.err ? CTTR_TTL - 8e3 : 0), v });   // 실패는 8초 뒤 재시도
  return v;
}
function handleLiveCttr(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path !== '/live-cttr') return false;
  accessCors(req, res, 'GET, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const sp = new URLSearchParams((req.url.split('?')[1]) || '');
  const json = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  const codes = (sp.get('codes') || '').split(',').map(x => x.trim()).filter(x => /^[0-9A-Z]{6}$/.test(x)).slice(0, 30);
  if (!codes.length) { json(400, { ok: false, error: 'codes required' }); return true; }
  (async () => {
    const rows = {};
    for (const c of codes) { try { rows[c] = await fetchCttr(c); } catch (e) { rows[c] = { err: e.message }; } }
    json(200, { ok: true, ts: Date.now(), rows });
  })();
  return true;
}

/* ── 실시간 종목 상단 박스(2026-11-13): 코스피·코스닥 지수 현재가(FHPUP02100000) · 시장별 투자자 매매동향(FHPTJ04030000, 장중 잠정).
   KIS 응답 필드명은 이름 패턴으로 읽음(이 환경에서 응답을 확인하지 못함) — /live-market?raw=1 로 원본 확인. 20초 캐시 ── */
let _mktLive = { at: 0, v: null };
const MKT_IDX = { KOSPI: { iscd: '0001', grp: 'KSP' }, KOSDAQ: { iscd: '1001', grp: 'KSQ' } };
function pickAmt(o, re) { for (const k of Object.keys(o || {})) if (re.test(k)) { const v = numOf(o[k]); if (v != null) return v; } return null; }
function parseMktInvestor(j) {
  let o = j && j.output; if (Array.isArray(o)) { o = o.slice().sort((a, b) => String(b.bsop_hour || b.stck_bsop_date || '').localeCompare(String(a.bsop_hour || a.stck_bsop_date || '')))[0]; }
  if (Array.isArray(j && j.output2) && !o) o = j.output2[0];
  o = o || {};
  // 거래대금(백만원) 우선, 없으면 null — 수량(주) 필드는 금액이 아니므로 쓰지 않음
  const f = pickAmt(o, /^frgn.*ntby.*(tr_pbmn|pbmn|amt)$/i), g = pickAmt(o, /^orgn.*ntby.*(tr_pbmn|pbmn|amt)$/i), p = pickAmt(o, /^prsn.*ntby.*(tr_pbmn|pbmn|amt)$/i);
  return { frgn: f == null ? null : f / 100, orgn: g == null ? null : g / 100, prsn: p == null ? null : p / 100, keys: Object.keys(o) };   // 백만원 → 억원
}
function parseMktIndex(j) {
  const o = (j && (Array.isArray(j.output) ? j.output[0] : j.output)) || {};
  const price = numOf(o.bstp_nmix_prpr), vrss = numOf(o.bstp_nmix_prdy_vrss), pct = numOf(o.bstp_nmix_prdy_ctrt), sign = String(o.prdy_vrss_sign || '');
  const dn = sign === '4' || sign === '5';                      // 4 하락 · 5 하한
  return { price, chg: vrss == null ? null : (dn && vrss > 0 ? -vrss : vrss), pct: pct == null ? null : (dn && pct > 0 ? -pct : pct), open: numOf(o.bstp_nmix_oprc), high: numOf(o.bstp_nmix_hgpr), low: numOf(o.bstp_nmix_lwpr) };
}
async function fetchLiveMarket(raw) {
  if (!raw && _mktLive.v && Date.now() - _mktLive.at < 20000) return _mktLive.v;
  const out = { ts: Date.now(), idx: {}, inv: {}, errs: [] }, rawOut = {};
  for (const [mk, c] of Object.entries(MKT_IDX)) {
    try {
      const r = await kisQuoteGet('/uapi/domestic-stock/v1/quotations/inquire-index-price', 'FHPUP02100000', { FID_COND_MRKT_DIV_CODE: 'U', FID_INPUT_ISCD: c.iscd });
      if (raw) rawOut['idx_' + mk] = r.body;
      if (r.ok) out.idx[mk] = parseMktIndex(r.body); else out.errs.push(`idx ${mk}: ${r.body.msg1 || r.http}`);
    } catch (e) { out.errs.push(`idx ${mk}: ${e.message}`); }
    try {
      const r = await kisQuoteGet('/uapi/domestic-stock/v1/quotations/inquire-investor-time-by-market', 'FHPTJ04030000', { FID_INPUT_ISCD: c.grp, FID_INPUT_ISCD_2: c.iscd });
      if (raw) rawOut['inv_' + mk] = r.body;
      if (r.ok) out.inv[mk] = parseMktInvestor(r.body); else out.errs.push(`inv ${mk}: ${r.body.msg1 || r.http}`);
    } catch (e) { out.errs.push(`inv ${mk}: ${e.message}`); }
  }
  if (raw) out.raw = rawOut;
  if (!raw) _mktLive = { at: Date.now(), v: out };
  return out;
}
function handleLiveMarket(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path !== '/live-market') return false;
  accessCors(req, res, 'GET, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const sp = new URLSearchParams((req.url.split('?')[1]) || '');
  const json = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  fetchLiveMarket(sp.get('raw') === '1').then(r => json(200, { ok: true, ...r })).catch(e => json(500, { ok: false, error: e.message }));
  return true;
}

/* ── 매매 화면 거래원·투자자 탭(2026-11-13): KIS 주식현재가 회원사(FHKST01010600) · 주식현재가 투자자(FHKST01010900). 30초 캐시.
   응답 필드명은 이름 패턴으로 읽음 — /stock-member?code=…&raw=1, /stock-investor?code=…&raw=1 로 원본 확인 ── */
const _stkInfo = new Map();                                // key -> {at, v}
async function kisQuoteGet(path, tr, params) {
  const t0 = Date.now(); let waitMs = 0;
  try {
    waitMs = await kisRestThrottle();
    const token = await getKisRestToken();
    const res = await fetch(`${KIS_REST_BASE}${path}?${new URLSearchParams(params)}`, { headers: kisRestHeaders(token, tr), signal: AbortSignal.timeout(8000) });
    const j = await res.json().catch(() => ({}));
    const ok = res.ok && j.rt_cd === '0';
    kisStats.record({ trId: tr, ok, kind: ok ? null : (j.msg_cd === 'EGW00201' || res.status === 429 ? 'ratelimit' : 'other'), waitMs, ms: Date.now() - t0, msg: ok ? null : `${tr} ${res.status} ${j.msg_cd || ''}` });
    return { http: res.status, ok, body: j };
  } catch (e) {
    kisStats.record({ trId: tr, ok: false, kind: KIS_THROTTLE.classify(e), waitMs, ms: Date.now() - t0, msg: `${tr} ${e.message}`.slice(0, 120) });
    throw e;
  }
}
const numOf = v => { if (v == null || v === '') return null; const n = Number(String(v).replace(/,/g, '')); return Number.isFinite(n) ? n : null; };
function parseMember(j) {
  const o = (j && (Array.isArray(j.output) ? j.output[0] : j.output)) || {};
  const side = (pre) => {
    const out = [];
    for (let i = 1; i <= 5; i++) {
      const name = o[`${pre}_mbcr_name${i}`]; if (!name) continue;
      out.push({ name: String(name).trim(), qty: numOf(o[`total_${pre}_qty${i}`]), ratio: numOf(o[`${pre}_mbcr_rlim${i}`]), chg: numOf(o[`${pre}_qty_icdc${i}`]), glob: o[`${pre}_mbcr_glob_yn_${i}`] === 'Y' || o[`${pre}_mbcr_glob_yn${i}`] === 'Y' });
    }
    return out;
  };
  return { sell: side('seln'), buy: side('shnu'),
    glob: { sell: numOf(o.glob_total_seln_qty), buy: numOf(o.glob_total_shnu_qty), net: numOf(o.glob_ntby_qty) } };
}
function parseInvestor(j) {
  const rows = Array.isArray(j && j.output) ? j.output : [];
  return rows.map(r => ({ d: r.stck_bsop_date, close: numOf(r.stck_clpr),
    prsn: numOf(r.prsn_ntby_tr_pbmn), frgn: numOf(r.frgn_ntby_tr_pbmn), orgn: numOf(r.orgn_ntby_tr_pbmn),   // 백만원
    prsnQ: numOf(r.prsn_ntby_qty), frgnQ: numOf(r.frgn_ntby_qty), orgnQ: numOf(r.orgn_ntby_qty) })).filter(r => r.d);
}
const STK_EP = {
  '/stock-member': { path: '/uapi/domestic-stock/v1/quotations/inquire-member', tr: 'FHKST01010600', parse: parseMember, ttl: 30e3 },
  '/stock-investor': { path: '/uapi/domestic-stock/v1/quotations/inquire-investor', tr: 'FHKST01010900', parse: parseInvestor, ttl: 60e3 },
};
function handleStockInfo(req, res) {
  const path = (req.url || '').split('?')[0];
  const ep = STK_EP[path]; if (!ep) return false;
  accessCors(req, res, 'GET, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const sp = new URLSearchParams((req.url.split('?')[1]) || '');
  const json = (c, o) => { res.writeHead(c, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  const code = (sp.get('code') || '').trim();
  if (!/^[0-9A-Z]{6}$/.test(code)) { json(400, { ok: false, error: 'bad code' }); return true; }
  const raw = sp.get('raw') === '1', key = path + code, c = _stkInfo.get(key);
  if (!raw && c && Date.now() - c.at < ep.ttl) { json(200, { ok: true, ts: c.at, ...c.v }); return true; }
  kisQuoteGet(ep.path, ep.tr, { FID_COND_MRKT_DIV_CODE: 'J', FID_INPUT_ISCD: code }).then(r => {
    if (raw) return json(200, { ok: true, http: r.http, body: r.body });
    if (!r.ok) return json(200, { ok: false, error: (r.body && (r.body.msg1 || r.body.msg_cd)) || ('HTTP ' + r.http) });
    const v = { data: ep.parse(r.body) }; _stkInfo.set(key, { at: Date.now(), v });
    json(200, { ok: true, ts: Date.now(), ...v });
  }).catch(e => json(500, { ok: false, error: e.message }));
  return true;
}

/* ── 시간봉 수집(2026-12-03): 정시 +3분마다 직전 1시간 봉을 일반종목 전체에 대해 저장. 기본 꺼짐(수집은 GitHub Actions hourly_collect.yml) — 릴레이로 돌리려면 HOURLY_ON=1 ──
   /hourly-diag?status=1 → 수집 상태(시장 모드·완료 시간·최근 메시지)
   /hourly-diag?code=005930&t=100000&mkt=UN → KIS 분봉 원본 응답(시장구분 UN·J·NX 확인용) */
const HOURLY = require('./hourly-bars');
const hourlyCol = HOURLY.createCollector({
  kisGet: p => kisQuoteGet('/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice', 'FHKST03010200', p),
  sbGet, sbWrite,
});
function hourlyNow() {
  const date = kstDateStr(), d = new Date(date + 'T00:00:00Z').getUTCDay();
  return { date, sec: kstMinutesNow() * 60, tradingDay: d !== 0 && d !== 6 && !KRX_HOLIDAYS.has(date) };
}
if (process.env.HOURLY_ON === '1') setInterval(() => { hourlyCol.tick(hourlyNow()).catch(e => console.error('[시간봉] tick 실패:', e.message)); }, 30000).unref();
function handleHourlyDiag(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path !== '/hourly-diag') return false;
  accessCors(req, res, 'GET, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
  const sp = new URLSearchParams((req.url.split('?')[1]) || '');
  const json = (c, o) => { res.writeHead(c, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  if (sp.get('status') === '1') { json(200, { ok: true, off: process.env.HOURLY_ON !== '1', now: hourlyNow(), ...hourlyCol.state() }); return true; }
  const code = (sp.get('code') || '').trim(), mkt = sp.get('mkt') || 'UN', t = sp.get('t') || '100000';
  if (!/^[0-9A-Z]{6}$/.test(code) || !/^(UN|J|NX)$/.test(mkt) || !/^\d{6}$/.test(t)) { json(400, { ok: false, error: 'bad params' }); return true; }
  kisQuoteGet('/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice', 'FHKST03010200', { FID_ETC_CLS_CODE: '', FID_COND_MRKT_DIV_CODE: mkt, FID_INPUT_ISCD: code, FID_INPUT_HOUR_1: t, FID_PW_DATA_INCU_YN: 'N' })
    .then(r => json(200, { ok: r.ok, http: r.http, rt_cd: r.body && r.body.rt_cd, msg: r.body && r.body.msg1, n: (r.body && r.body.output2 || []).length, first: (r.body && r.body.output2 || [])[0], last: (r.body && r.body.output2 || []).slice(-1)[0] }))
    .catch(e => json(500, { ok: false, error: e.message }));
  return true;
}

function handleAccessLog(req, res) {
  const path = (req.url || '').split('?')[0];
  if (path === '/visit-log') {
    accessCors(req, res, 'POST, OPTIONS');
    if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
    if (req.method !== 'POST') { res.writeHead(405); res.end(); return true; }
    readBody(req).then(raw => {
      res.writeHead(204); res.end();      // 응답은 바로 — 기록은 뒤에서
      let body; try { body = JSON.parse(raw); } catch (_) { return; }
      if (!body || typeof body !== 'object') return;
      return recordVisit(req, body);
    }).catch(err => { if (!/42P01|does not exist/.test(err.message)) console.warn('[access_log] 기록 실패:', err.message); });
    return true;
  }
  if (path === '/access-log') {
    accessCors(req, res, 'GET, OPTIONS');
    if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return true; }
    const json = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
    if (!ACCESS_LOG_TOKEN) { json(503, { ok: false, error: 'token not configured' }); return true; }
    if (!tokenOk(req)) { json(401, { ok: false, error: 'unauthorized' }); return true; }
    const days = Math.min(180, Math.max(1, +new URL(req.url, 'http://x').searchParams.get('days') || 14));
    const since = new Date(Date.now() - days * 864e5).toISOString();
    fetch(`${SUPABASE_URL}/rest/v1/access_log?select=*&ts=gte.${encodeURIComponent(since)}&order=ts.desc&limit=3000`, {
      headers: { apikey: SUPABASE_SERVICE_KEY, Authorization: `Bearer ${SUPABASE_SERVICE_KEY}` },
    }).then(async r => {
      if (!r.ok) { json(502, { ok: false, error: `db ${r.status}`, detail: (await r.text().catch(() => '')).slice(0, 200) }); return; }
      json(200, { ok: true, rows: await r.json() });
    }).catch(e => json(500, { ok: false, error: e.message }));
    return true;
  }
  return false;
}

/* ── 주문 권한 잠금(실거래 전환 0단계, 2026-11-18): 배포 중 옛·새 인스턴스가 겹쳐도 주문·손절은 한쪽만 — relay-server/engine-guard.js ──
   Supabase engine_lock 한 줄(45초 임대, 15초마다 연장, 종료 때 반납 — 2026-12-11 5초→15초: DB 쓰기 1/3로). 테이블이 없으면 잠금 없이 동작하고 알린다.
   ORDER_LOCK=0 이면 잠금을 쓰지 않는다(로컬 시험용). */
const BOOT_AT = Date.now();
const ENGINE_INSTANCE = `${process.env.RENDER_INSTANCE_ID || require('os').hostname()}-${process.pid}-${Math.random().toString(36).slice(2, 6)}`;
async function sbRest(path, method, body, prefer) {   // 잠금 전용: PostgREST 응답을 그대로(조건부 PATCH·중복 무시 POST 에 필요한 Prefer 지정)
  const res = await fetch(`${SUPABASE_URL}/rest/v1/${path}`, {
    method,
    headers: { apikey: SUPABASE_SERVICE_KEY, Authorization: `Bearer ${SUPABASE_SERVICE_KEY}`, 'content-type': 'application/json', ...(prefer ? { Prefer: prefer } : {}) },
    body: body != null ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(6000),
  });
  const text = await res.text().catch(() => '');
  if (!res.ok) throw new Error(`${method} ${path.split('?')[0]} ${res.status} ${text.slice(0, 200)}`);
  if (!text) return [];
  try { const j = JSON.parse(text); return Array.isArray(j) ? j : [j]; } catch (_) { return []; }
}
const orderLock = require('./engine-guard').createOrderLock({
  rest: (SUPABASE_SERVICE_KEY && process.env.ORDER_LOCK !== '0') ? sbRest : null,
  instanceId: ENGINE_INSTANCE,
  ttlMs: 45000, renewMs: 15000,   // 갱신 한 번 실패해도 다음 갱신(15초 뒤)까지 권한 유지(임대 45초 - 여유 5초 = 40초)
  log: m => console.log(m),
  notify: t => { notifyAll(t, { tag: 'engine-lock' }).catch(() => {}); },
  strict: () => process.env.REAL_TRADING_ENABLED === '1',   // 실전 스위치가 켜져 있으면 잠금 테이블이 없을 때 주문 권한 없음
  onAcquire: () => { try { trade.reloadEngines(); } catch (_) {} },   // 권한을 새로 얻으면 그 사이 다른 인스턴스가 바꾼 주문·보유 기록을 다시 읽는다
});

/* ── 매매 보안 기반(1단계): 로그인 토큰·거래 PIN·재전송 방어·긴급 정지·한도·감사 — relay-server/trade.js ── */
const trade = require('./trade').createTrade({
  env: { ...process.env, SUPABASE_URL, SUPABASE_ANON_KEY }, sbWrite, sbGet: SUPABASE_SERVICE_KEY ? sbGet : null, allowedOrigins: ALLOWED_ORIGINS,
  authority: () => orderLock.hasAuthority(),
  notify: (text, opts) => notifyAll(text, opts),
  // 주말·휴장일 기동 알림 생략용
  isTradingDay: () => { const d = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10); const dow = new Date(`${d}T00:00:00Z`).getUTCDay(); return dow !== 0 && dow !== 6 && !KRX_HOLIDAYS.has(d); },
  // KIS 시세 조회(읽기 전용): 기존 REST 토큰·호출 간격 제한을 그대로 사용
  /* 2026-11-16: 읽기 전용이라 일시 오류(한도 초과·타임아웃·네트워크)는 짧게 한 번 더 시도하고, 실패하면 원인을 로그에 남긴다 */
  kisGet: async (path, trId, params, opts) => {   // opts.trCont: 연속 조회 'N' — 응답의 tr_cont 머리말은 j.__trCont 로 돌려줌
    const who = (params && (params.FID_INPUT_ISCD || params.PDNO)) || '';
    let retried = false;
    for (let attempt = 0; ; attempt++) {
      const t0 = Date.now(); let waitMs = 0;
      try {
        waitMs = await kisRestThrottle(0);
        const token = await getKisRestToken();
        const res = await fetch(`${KIS_REST_BASE}${path}?${new URLSearchParams(params)}`, { headers: kisRestHeaders(token, trId, opts && opts.trCont), signal: AbortSignal.timeout(8000) });
        if (!res.ok) {   // 2026-12-14: 오류 응답 본문의 KIS 사유(msg_cd·msg1)를 e.kisWhy 로 남김 — 메시지·재시도 판단은 그대로
          const e = new Error(`KIS ${trId} ${res.status}`);
          try { const b = await res.json(); const why = [b && b.msg_cd, b && b.msg1].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim().slice(0, 100); if (why) e.kisWhy = why; } catch (_) {}
          throw e;
        }
        const j = await res.json();
        try { const tc = res.headers.get('tr_cont'); if (tc) Object.defineProperty(j, '__trCont', { value: tc, enumerable: false }); } catch (_) {}
        if (j.rt_cd !== '0') throw new Error(`KIS ${trId} ${j.msg_cd || ''} ${j.msg1 || ''}`.trim());
        kisStats.record({ trId, ok: true, waitMs, ms: Date.now() - t0, retried });
        return j;
      } catch (e) {
        const kind = KIS_THROTTLE.classify(e), ms = Date.now() - t0;
        const cause = e && e.cause && (e.cause.code || e.cause.message) ? ` (${e.cause.code || e.cause.message})` : '';
        const willRetry = attempt < 1 && KIS_THROTTLE.retryable(kind);
        console.log(`[KIS실패] ${trId} ${who} ${kind} ${ms}ms 대기 ${waitMs}ms${willRetry ? ' → 재시도' : ''} — ${e.message}${e.kisWhy ? ' [사유 ' + e.kisWhy + ']' : ''}${cause}`);
        kisStats.record({ trId, ok: false, kind, waitMs, ms, retried, msg: `${trId} ${who} ${e.message}`.slice(0, 120) });
        if (!willRetry) throw e;
        retried = true;
        await new Promise(r => setTimeout(r, kind === 'ratelimit' ? 600 : 250));
      }
    }
  },
  /* 실전 주문 전용(kis-order.js 만 사용). 자동 재시도 없음 — 응답을 못 받으면 code='UNKNOWN'(주문이 들어갔을 수도 있음),
     KIS 가 처리를 거부하면 code='REJECT'(주문 안 됨). 요청 본문(계좌번호 포함)은 로그에 남기지 않음 */
  kisPost: async (path, trId, body) => {
    await kisRestThrottle();
    const token = await getKisRestToken();
    let res, text;
    try {
      res = await fetch(`${KIS_REST_BASE}${path}`, { method: 'POST', headers: kisRestHeaders(token, trId), body: JSON.stringify(body), signal: AbortSignal.timeout(10000) });
      text = await res.text();
    } catch (e) { const err = new Error(`KIS ${trId} 응답 없음: ${e.message}`); err.code = 'UNKNOWN'; throw err; }
    let j = null; try { j = JSON.parse(text); } catch (_) {}
    if (!j) { const err = new Error(`KIS ${trId} HTTP ${res.status} 해석 불가`); err.code = 'UNKNOWN'; throw err; }
    if (j.rt_cd !== '0') { const err = new Error(`${j.msg1 || 'KIS 거부'} (${j.msg_cd || res.status})`); err.code = 'REJECT'; err.msgCd = j.msg_cd; throw err; }
    return j;
  },
});

/* ── 자동매매(2026-11-15): 1단계 후보 선정·점수·텔레그램 알림·그림자 기록 + 2단계 승인 → 가상 매수(손절 5%·5분할 익절). 실전 주문 없음 ── */
/* ── 일일 대사(3단계): 15:45·20:10 에 한국투자증권 오늘 주문·잔고와 우리 기록·자동매매 몫을 맞춰 본다. 불일치 → 해당 전략 신규 매수 정지 ── */
const recon = require('./recon').createRecon({
  live: trade.live, sbGet, sbWrite, authority: () => orderLock.hasAuthority(),
  notify: t => { notifyAll(t, { tag: 'recon' }).catch(() => {}); },
  kstNow: () => ({ date: kstDateStr(), min: kstMinutesNow() }),
  isTradingDay: d => { const dow = new Date(`${d}T00:00:00Z`).getUTCDay(); return dow !== 0 && dow !== 6 && !KRX_HOLIDAYS.has(d); },
});
trade.attachRecon(recon);
setInterval(() => { recon.tick().catch(e => console.error('[대사] tick 실패:', e.message)); }, 30000);

const autoTrade = require('./auto').createAuto({
  sbGet, sbWrite, sendTelegram,
  paper: trade.paper,                                     // 가상매매 엔진(없으면 승인은 기록만)
  dry: trade.dry || null,                                 // 드라이런 장부(실전매매 드라이런 전략의 주문 — 가상과 따로, 2026-11-19)
  live: trade.live,                                       // 실전매매 엔진(전략의 실행 모드가 실전·드라이런일 때 씀 — 2단계)
  liveReady: () => (!trade.live ? { ok: false, why: '실전 계좌(KIS_ACCOUNT_NO)가 설정되지 않았습니다' } : !trade.cfg.enabled ? { ok: false, why: '매매 스위치(TRADING_ENABLED)가 꺼져 있습니다' }
    : !trade.cfg.realEnabled ? { ok: false, why: '실전 스위치(REAL_TRADING_ENABLED)가 꺼져 있습니다' } : { ok: true }),
  realOrdersOn: () => trade.realOrdersOn(),                // 사이트 "실전 주문" 스위치(꺼져 있으면 실전 전략 신규 매수를 건너뜀)
  reconBlock: sid => recon.blockedFor(sid),                // 일일 대사 불일치로 막힌 실전 전략(3단계)
  liveLimits: () => trade.cfg.limits.REAL,                // 실전 오작동 상한(1회·1일·종목 수) — 금액 자동 조정의 상한
  getQuote: code => _kisPrio.run(1, () => trade.getQuote(code, true)),
  getQuoteUi: code => _kisPrio.run(2, () => trade.getQuote(code)),   // 사이트 자동매매 화면용(우선순위 최하, 1.5초 캐시)
  loadChart: async code => {   // 주식은 v_stock_chart, 없으면(ETF — 인버스·사이드카 전략) etf_daily 로
    const r = await sbGet(`v_stock_chart?select=trade_date,close,high,low,trade_amount,individual_net&code=eq.${code}&order=trade_date.desc&limit=1000`);
    if (r && r.length) return r.reverse();
    const e = await sbGet(`etf_daily?select=trade_date,close,high,low,amount&code=eq.${code}&order=trade_date.desc&limit=300`).catch(() => []);
    return (e || []).reverse().map(x => ({ trade_date: x.trade_date, close: +x.close, high: +x.high, low: +x.low, trade_amount: +x.amount || 0, individual_net: 0 }));
  },   // 최근 1000일(매매 화면과 같은 이력)
  kstNow: () => ({ date: kstDateStr(), min: kstMinutesNow() }),
  isTradingDay: d => { const dow = new Date(`${d}T00:00:00Z`).getUTCDay(); return dow !== 0 && dow !== 6 && !KRX_HOLIDAYS.has(d); },
  livePool: async (cap0 = 0) => {   // 장중 전략의 시총 하한(억원) — 0 = 하한 없음(DB 전 종목 시세 조회)
    const cap = Math.max(1, +cap0 || 0);
    const c = _liveTop.get(cap);
    if (!c || Date.now() - c.at > 20000) await refreshLiveTop(cap, 'up');
    const x = _liveTop.get(cap);
    return (x && (x.all || x.rows)) || [];
  },
  ignitePool,
  liveAmtUpCodes,
  pbQuotes: codes => _kisPrio.run(1, async () => {   // 눌림목: 관찰 종목의 현재가·저가·거래대금(멀티시세 30개씩)
    const out = [];
    for (let i = 0; i < codes.length; i += 30) {
      const part = await fetchMultiPrice(codes.slice(i, i + 30));
      part.forEach(o => { const r = { code: o.inter_shrn_iscd, name: o.inter_kor_isnm || '', price: safeNum(o.inter2_prpr), open: safeNum(o.inter2_oprc), high: safeNum(o.inter2_hgpr), low: safeNum(o.inter2_lwpr), changePct: safeNum(o.prdy_ctrt), vol: safeNum(o.acml_vol), amt: safeNum(o.acml_tr_pbmn) }; if (r.code && r.price > 0) out.push(r); });
    }
    return out;
  }),
  /* 눌림목 시간별 종가(2026-12-03): sec(KST 0시부터 초) 시점까지의 마지막 체결 분봉 종가. 통합(UN) 먼저 — 거래량 0 채움 분봉은 버림, 없으면 KRX(J) */
  pbMinuteClose: (code, sec) => _kisPrio.run(1, async () => {
    for (const m of ['UN', 'J']) {
      const r = await kisQuoteGet('/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice', 'FHKST03010200', { FID_ETC_CLS_CODE: '', FID_COND_MRKT_DIV_CODE: m, FID_INPUT_ISCD: code, FID_INPUT_HOUR_1: HOURLY.hhmmss(sec), FID_PW_DATA_INCU_YN: 'N' }).catch(() => null);
      if (!r || !r.ok) continue;
      const x = HOURLY.parseMinuteRows(r.body).filter(y => y.v > 0 && y.t <= sec).sort((a, b) => b.t - a.t)[0];
      if (x) return { px: x.c, mkt: m, at: HOURLY.hhmmss(x.t).slice(0, 4).replace(/^(..)/, '$1:') };
    }
    return null;
  }),
  fetchFlow: code => _kisPrio.run(1, () => fetchFlowEst(code)).catch(e => ({ err: e.message })),
  fetchPower: code => _kisPrio.run(1, () => fetchPower(code)).catch(e => ({ err: e.message })),
  fetchCttr: code => _kisPrio.run(1, () => fetchCttr(code)).catch(e => ({ err: e.message })),
  marketIdx: async () => { const m = await fetchLiveMarket(false); const g = k => (m.idx && m.idx[k] && m.idx[k].pct != null ? m.idx[k].pct : null); return { 코스피: g('KOSPI'), 코스닥: g('KOSDAQ') }; },
  prevTradingDay: d => { const x = new Date(`${d}T00:00:00Z`); for (let i = 0; i < 14; i++) { x.setUTCDate(x.getUTCDate() - 1); const s2 = x.toISOString().slice(0, 10), w = x.getUTCDay(); if (w === 0 || w === 6 || KRX_HOLIDAYS.has(s2)) continue; return s2; } return null; },
  marketState: async () => {
    const m = await fetchLiveMarket(false);
    const k = m.idx && m.idx.KOSPI;
    return k && k.pct != null && k.pct <= -1 ? `코스피 ${k.pct.toFixed(2)}% — 장이 약한 날이에요. 신중하게 판단하세요.` : null;
  },
});
trade.attachAuto(autoTrade);   // 사이트 자동매매 카드(/trade/auto/state·config)
// 재시작·교체 직후에는 보유 종목 손절 점검을 한 바퀴 먼저 마친 뒤에야(trade.sweepReady) 자동매매가 새 주문·선정을 시작한다. 주문 권한이 없는 인스턴스도 쉰다.
setInterval(() => { if (!trade.sweepReady()) return; autoTrade.tick().catch(e => console.error('[자동매매] tick 실패:', e.message)); }, 30000);

// GitHub 예약(cron)이 수시간 늦거나 빠지는 문제 → 이 서버가 KST 정시에 [상시1·3·5] 워크플로를 직접 실행 요청(gh-cron.js, 토큰 GH_DISPATCH_TOKEN)
const ghCron = require('./gh-cron').createGhCron({ token: process.env.GH_DISPATCH_TOKEN || '', notify: (m) => sendTelegram(m) });
setInterval(() => { ghCron.tick().catch(e => console.error('[gh-cron] tick 실패:', e.message)); }, 30000);
// 배포 누락 감시(deploy-watch.js, 2026-12-23): 지금 돌고 있는 커밋에 relay-server 마지막 수정이 없으면 텔레그램으로 알림
const deployWatch = require('./deploy-watch').createDeployWatch({ commit: process.env.RENDER_GIT_COMMIT || '', token: process.env.GH_DISPATCH_TOKEN || '', notify: (m) => sendTelegram(m) });
setTimeout(() => { deployWatch.tick().then(r => console.log('[배포감시] 첫 확인:', r)); }, 60000).unref();
setInterval(() => { deployWatch.tick(); }, 300000).unref();


const server = http.createServer((req, res) => {
  if (trade.handle(req, res)) return;
  if (handleAccessLog(req, res) || handleJournal(req, res) || handleWatchlist(req, res) || handleThemes(req, res) || handleLiveDefault(req, res) || handleSubStatus(req, res) || handleLivePower(req, res) || handleLiveTop(req, res) || handleLiveAll(req, res) || handleLiveFlow(req, res) || handleLiveCttr(req, res) || handleLiveMarket(req, res) || handleStockInfo(req, res) || handleHourlyDiag(req, res)) return;
  // /push-subscribe 는 GitHub Pages(다른 오리진)에서 fetch로 호출하므로 CORS 필요
  if (req.url === '/push-subscribe') {
    const origin = req.headers.origin;
    const corsOrigin = (origin&& ALLOWED_ORIGINS.includes(origin)) ? origin : ALLOWED_ORIGINS[0];
    res.setHeader('Access-Control-Allow-Origin', corsOrigin);
    res.setHeader('Access-Control-Allow-Methods', 'POST, OPTIONS');
    res.setHeader('Access-Control-Allow-Headers', 'content-type');
    if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return; }
    if (req.method !== 'POST') { res.writeHead(405); res.end(); return; }
    readBody(req).then(async (raw) => {
      let sub;
      try { sub = JSON.parse(raw); } catch (_) {
        res.writeHead(400, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ ok: false, error: 'invalid JSON' }));
        return;
      }
      if (!sub || !sub.endpoint || !sub.keys || !sub.keys.p256dh || !sub.keys.auth) {
        res.writeHead(400, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ ok: false, error: 'invalid subscription' }));
        return;
      }
      await savePushSubscription(sub);
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ ok: true }));
    }).catch(err => {
      res.writeHead(500, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ ok: false, error: err.message }));
    });
    return;
  }
  if (req.url && req.url.startsWith('/trigger-daily-summary')) {
    const u = new URL(req.url, 'http://internal');
    const token = u.searchParams.get('token');
    const force = u.searchParams.get('force') === '1';
    if (DAILY_SUMMARY_TOKEN && token !== DAILY_SUMMARY_TOKEN) {
      res.writeHead(403, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ ok: false, error: 'forbidden' }));
      return;
    }
    sendDailySummary(force)
      .then(() => {
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ ok: true }));
      })
      .catch(err => {
        console.error('[오늘의 종목 요약] 트리거 실패:', err.message);
        res.writeHead(500, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ ok: false, error: err.message }));
      });
    return;
  }
  if (req.url && req.url.startsWith('/trigger-auto')) {   // 자동매매 깨우기: 외부 크론이 10분마다 호출 → 서버를 깨우고 tick(시각 창 안이면 선정·알림, 아니면 대기)
    const u = new URL(req.url, 'http://internal');
    if (DAILY_SUMMARY_TOKEN && u.searchParams.get('token') !== DAILY_SUMMARY_TOKEN) { res.writeHead(403, { 'content-type': 'application/json' }); res.end(JSON.stringify({ ok: false, error: 'forbidden' })); return; }
    autoTrade.tick().then(r => { res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify(r)); })
      .catch(e => { res.writeHead(500, { 'content-type': 'application/json' }); res.end(JSON.stringify({ ok: false, error: e.message })); });
    return;
  }
  if (req.url && req.url.startsWith('/trigger-security-summary')) {   // 2026-11-15: 매일 아침 보안 요약(GitHub Actions 가 호출)
    const u = new URL(req.url, 'http://internal');
    if (DAILY_SUMMARY_TOKEN && u.searchParams.get('token') !== DAILY_SUMMARY_TOKEN) { res.writeHead(403, { 'content-type': 'application/json' }); res.end(JSON.stringify({ ok: false, error: 'forbidden' })); return; }
    trade.ready().then(() => trade.securitySummary(Math.min(72, +u.searchParams.get('hours') || 24)))
      .then(text => sendTelegram(text).then(() => sendTelegram('☀️ 오늘의 텔레그램 명령어\n\n' + telegramHelpText())).then(() => { res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify({ ok: true })); }))
      .catch(err => { console.error('[보안 요약] 실패:', err.message); res.writeHead(500, { 'content-type': 'application/json' }); res.end(JSON.stringify({ ok: false, error: err.message })); });
    return;
  }
  if (req.url === '/health/engine' || req.url.startsWith('/health/engine?')) {
    // 외부 크론(cron-job.org)이 1분마다 부르는 "손절 감시가 살아 있나" 확인. 정상 200 / 감시 중단 503(크론이 실패로 보고 → 알림).
    // 잠든 서버를 깨우는 역할도 겸한다(07:50 부터 부르면 08:00 전에 깨어 감시를 시작). 보유 종목 코드는 노출하지 않고 개수만 낸다.
    const day = kstDateStr(), dow = new Date(`${day}T00:00:00Z`).getUTCDay();
    let heldN = 0; try { heldN = trade.heldCodes().size; } catch (_) {}
    const h = require('./engine-guard').evalHealth({
      now: Date.now(), min: kstMinutesNow(), tradingDay: dow !== 0 && dow !== 6 && !KRX_HOLIDAYS.has(day), bootAt: BOOT_AT,
      engines: trade.engineHealth(), token: { ok: !!kisAccessToken && Date.now() < kisAccessTokenExpiresAt }, held: heldN, authority: orderLock.status(),
    });
    res.writeHead(h.ok ? 200 : 503, { 'content-type': 'application/json', 'cache-control': 'no-store' });
    res.end(JSON.stringify(h));
    return;
  }
  if (req.url === '/health') {
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({
      ok: true,
      kisWsReady,
      subscribedCodes: [...currentKisSubs],
      programTradeSubscribedCodes: [],
      heldCodes: [...heldCodes],
      targetPrices: Object.fromEntries([...targetPrices].map(([c, t]) => [c, t.price])),
      targetPricesPersisted: !!SUPABASE_SERVICE_KEY,
      telegramConfigured: !!(TELEGRAM_BOT_TOKEN && TELEGRAM_CHAT_ID),
      dailySummaryTokenSet: !!DAILY_SUMMARY_TOKEN,
      lastDailySummaryDate,
      pushConfigured: !!(VAPID_PUBLIC_KEY && VAPID_PRIVATE_KEY),
      pushSubscriptionCount: pushSubscriptions.size,
      alertsPaused,
      approvalKeyAgeMs: approvalKey ? Date.now() - approvalKeyIssuedAt : null,
      kisRest: {
        kisRestTokenAgeMs: kisAccessToken ? Date.now() - (kisAccessTokenExpiresAt - 86400 * 1000) : null,
      },
    }));
    return;
  }
  res.writeHead(404);
  res.end();
});

const wss = new WebSocket.Server({ server, path: '/ws' });

wss.on('connection', (client, req) => {
  const origin = req.headers.origin;
  if (origin && ALLOWED_ORIGINS.length && !ALLOWED_ORIGINS.includes(origin)) {
    console.warn('[client] 허용되지 않은 origin 접속 거부:', origin);
    client.close(4001, 'origin not allowed');
    return;
  }

  client.subscribedCodes = new Set();
  client.lastActive = Date.now();
  wsClients.add(client);

  client.on('message', (raw) => {
    let msg;
    try { msg = JSON.parse(raw.toString('utf-8')); } catch (_) { return; }
    client.lastActive = Date.now();
    // 2026-11-13: 구독 우선순위 — codes는 화면 순위대로, hi는 매매 화면처럼 꼭 실시간이어야 하는 종목
    if (msg.type === 'prio' && Array.isArray(msg.codes)) {
      client.subRank = new Map(msg.codes.filter(c => typeof c === 'string').slice(0, 200).map((c, i) => [c, i]));
      client.subHi = new Set((Array.isArray(msg.hi) ? msg.hi : []).filter(c => typeof c === 'string').slice(0, 5));
      reconcileKisSubscriptions();
      return;
    }

    if (msg.type === 'subscribe' && Array.isArray(msg.codes)) {
      for (const code of msg.codes) {
        if (typeof code !== 'string' || !/^[0-9A-Z]{6}$/.test(code)) continue;
        addSubscription(client, code);
        const cached = lastPrice.get(code);
        if (cached) client.send(JSON.stringify(cached));
      }
    } else if (msg.type === 'unsubscribe' && Array.isArray(msg.codes)) {
      for (const code of msg.codes) removeSubscription(client, code);
    }
  });

  client.on('close', () => {
    wsClients.delete(client);
    for (const code of [...client.subscribedCodes]) removeSubscription(client, code);
    reconcileKisSubscriptions();
  });
});

function addSubscription(client, code) {
  if (client.subscribedCodes.has(code)) return;
  client.subscribedCodes.add(code);
  let set = subscribers.get(code);
  if (!set) { set = new Set(); subscribers.set(code, set); }
  set.add(client);
  reconcileKisSubscriptions();
}

function removeSubscription(client, code) {
  client.subscribedCodes.delete(code);
  const set = subscribers.get(code);
  if (!set) return;
  set.delete(client);
  if (set.size === 0) subscribers.delete(code);
  reconcileKisSubscriptions();
}

// ----------------------------------------------------------------------------
// 시작
// ----------------------------------------------------------------------------
if (!SUPABASE_SERVICE_KEY) {
  console.warn('[목표가] SUPABASE_SERVICE_KEY 미설정 — 목표가가 메모리에만 저장되고 재배포 시 초기화됩니다.');
}

// ── 셀프 핑 (2026-09-15 신설) ────────────────────────────────────────────────
// Render 무료 플랜은 "외부 요청이 15분간 없으면" 인스턴스를 재웁니다. 그동안은
// keep_relay_awake.yml이 10분 간격으로 /health를 때리는 구조였는데, 실측해 보니
// GitHub Actions의 스케줄 실행이 대부분 버려져 **하루 4~5회밖에 발화하지 않았고**
// (2026-09-03~09-15 실행 이력 확인: */10 크론인데 하루 5회) 발화 시각도 제멋대로라
// 10분 간격은 사실상 지켜진 적이 없습니다. 그래서 깨어 있는 동안은 서버가 스스로
// 자기 공개 URL을 호출해 유휴 타이머를 리셋합니다.
//
// 한계 두 가지 — 정직하게 적어둡니다.
//   ① 이미 잠든 인스턴스는 스스로 깨어날 수 없습니다. 잠에서 깨우는 역할은
//      여전히 keep_relay_awake.yml(또는 사용자가 웹페이지를 여는 것)이 합니다.
//   ② 무료 플랜의 "인스턴스 순환(강제 재시작)"은 유휴와 무관하게 일어나므로
//      셀프 핑으로 막을 수 없습니다. 재시작 자체는 SIGTERM 핸들러 + 시작 시
//      상태 복원(primeSangttaOpenPositions 등)으로 감당합니다.
const SELF_PING_URL = (process.env.RENDER_EXTERNAL_URL || 'https://kis-relay-server.onrender.com')
  .replace(/\/+$/, '') + '/health';
const SELF_PING_INTERVAL_MS = 4 * 60 * 1000;   // 유휴 한도 15분의 1/3 — 한두 번 실패해도 여유
// 평일에는 하루 종일 깨워 둔다. 시간대를 장중으로 좁히면 매일 아침 "누가 깨워
// 주느냐"는 문제가 생기는데, 그 역할을 맡길 수 있는 GitHub Actions가 하루 4~5회만
// 발화하기 때문이다(위 주석). 평일 내내 깨어 있으면 깨우기가 필요한 시점이
// 주 1회(월요일 새벽)로 줄어든다.
// 비용: Render 무료는 **워크스페이스당 월 750 인스턴스-시간**이고, 평일 24시간이면
// 월 약 528시간이라 여유가 있다. 단 이 워크스페이스에 무료 서비스가 이것 하나일
// 때 얘기다 — 무료 서비스를 더 만들면 합산이 750을 넘어 전부 정지되므로,
// 그때는 SELF_PING_FROM_MIN/TO_MIN을 장중으로 다시 좁혀야 한다.
const SELF_PING_FROM_MIN = Number(process.env.SELF_PING_FROM_MIN ?? 0);          // 00:00 KST
const SELF_PING_TO_MIN   = Number(process.env.SELF_PING_TO_MIN ?? (23 * 60 + 59)); // 23:59 KST
let _selfPingFailStreak = 0;

function startSelfPing() {
  if (process.env.SELF_PING_DISABLED === '1') {
    console.log('[selfping] SELF_PING_DISABLED=1 — 셀프 핑 비활성화');
    return;
  }
  const hhmm = m => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
  console.log(`[selfping] ${SELF_PING_URL} · ${SELF_PING_INTERVAL_MS / 60000}분 간격 `
    + `(평일 KST ${hhmm(SELF_PING_FROM_MIN)}~${hhmm(SELF_PING_TO_MIN)})`);
  setInterval(async () => {
    const m = kstMinutesNow();
    if (m < SELF_PING_FROM_MIN || m > SELF_PING_TO_MIN) return;
    const day = new Date().toLocaleDateString('en-US', { timeZone: KST_TZ, weekday: 'short' });
    if (day === 'Sat' || day === 'Sun') return;
    try {
      const res = await fetch(SELF_PING_URL, { headers: { 'x-self-ping': '1' } });
      if (!res.ok) throw new Error(`status ${res.status}`);
      if (_selfPingFailStreak) {
        console.log(`[selfping] 복구 (직전 ${_selfPingFailStreak}회 실패)`);
        _selfPingFailStreak = 0;
      }
    } catch (err) {
      _selfPingFailStreak += 1;
      // 매번 찍으면 로그가 지저분해지므로 연속 실패 3회마다 한 번만 남긴다.
      if (_selfPingFailStreak % 3 === 1) {
        console.warn(`[selfping] 실패 ${_selfPingFailStreak}회째: ${err.message}`);
      }
    }
  }, SELF_PING_INTERVAL_MS);
}

issueApprovalKey()
  .then(() => {
    console.log(`[감시] 옛 전략성과1·2(스윙·상따) 감시 ${LEGACY_STRATEGY_MONITOR ? '켜짐' : '중지(LEGACY_STRATEGY_MONITOR=1 로 재개)'} · KIS 호출 우선순위: 매매 > 자동매매 > 화면`);
    connectKisWs();
    refreshHoldings();
    loadTargetPrices();
    loadPushSubscriptions();
    loadListedSharesCache(); // 상장주식수 캐시(순위·실시간 화면 계산용)
    server.listen(PORT, () => {
      console.log(`[server] 릴레이 서버 실행 중 (port ${PORT})`);
      orderLock.start();
      startSelfPing();
    });
  })
  .catch(err => {
    console.error('[FATAL] 시작 실패:', err.message);
    process.exit(1);
  });

// ── 종료 처리 (2026-09-15 신설) ──────────────────────────────────────────────
// 그동안 종료 핸들러가 없어서, Render가 재배포·인스턴스 교체로 프로세스를 죽일 때
// KIS 웹소켓 세션이 정리되지 않은 채 남았다. KIS의 실시간 등록 한도는 "승인키 기준"
// 이라, 구 인스턴스가 쥐고 있던 등록분이 아직 살아있는 상태에서 새 인스턴스가
// 구독을 시작하면 합산 한도를 넘어 MAX SUBSCRIBE OVER가 난다(오늘 배포 때 실제로
// 확인). SIGTERM을 받으면 등록을 명시적으로 해제하고 소켓을 닫은 뒤 종료한다.
let _shuttingDown = false;
function gracefulShutdown(signal) {
  if (_shuttingDown) return;
  _shuttingDown = true;
  console.log(`[server] ${signal} 수신 — KIS 실시간 등록 해제 후 종료합니다(구독 ${currentKisSubs.size})`);
  try {
    for (const code of [...currentKisSubs]) sendKisSubscribe(code, false);
    currentKisSubs.clear();
  } catch (err) {
    console.error('[server] 종료 중 구독 해제 실패(무시하고 계속):', err.message);
  }
  // 검토 #3: 보내는 중인 실전 주문이 응답을 받아 기록될 때까지(최대 12초) 기다린 뒤 주문 권한을 반납 → 새 인스턴스가 바로 이어받음.
  // (Render 는 SIGTERM 뒤 30초를 준다.) 해제 프레임이 KIS로 전송될 시간도 이 사이에 확보된다.
  (async () => {
    const t0 = Date.now();
    try { const d = trade.live && trade.live.drain ? await trade.live.drain(12000) : null; if (d) console.log(`[server] 실전 엔진 정리 ${d.ms}ms (보내는 중 주문 ${d.idle ? '없음' : '남음'})`); } catch (e) { console.error('[server] 실전 엔진 정리 실패:', e.message); }
    try { await orderLock.release(); } catch (_) {}
    setTimeout(() => {
      try { kisConn.close(); } catch (_) {}
      process.exit(0);
    }, Math.max(200, 1200 - (Date.now() - t0)));
  })();
}
// 2026-12-12: 예상 못 한 오류로 죽을 때 텔레그램으로 먼저 알린 뒤 지금처럼 종료한다(Render가 자동으로 다시 띄움).
//   12/9 07:56 다운은 로그에만 남고 알림이 없어 아침에야 알았다. 오류를 삼키고 계속 돌리면
//   상태가 꼬인 채 실전 주문이 나갈 수 있어, 계속 돌리지 않고 재시작하는 기존 동작은 그대로 둔다.
let _fatalOnce = false;
function onFatal(kind, err) {
  console.error(`[server] ${kind}:`, err && (err.stack || err));
  if (_fatalOnce) return;
  _fatalOnce = true;
  const text = `⚠️ STOCK RADAR 서버가 예상 못 한 오류로 재시작합니다 (${kind})\n${String((err && err.message) || err).slice(0, 300)}`;
  const t = setTimeout(() => process.exit(1), 3000);
  Promise.resolve().then(() => sendTelegram(text)).catch(() => {}).finally(() => { clearTimeout(t); process.exit(1); });
}
process.on('uncaughtException', (err) => onFatal('uncaughtException', err));
process.on('unhandledRejection', (err) => onFatal('unhandledRejection', err));
process.on('SIGTERM', () => gracefulShutdown('SIGTERM'));
process.on('SIGINT', () => gracefulShutdown('SIGINT'));
