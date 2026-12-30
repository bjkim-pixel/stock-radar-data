// STOCK RADAR — PWA 서비스워커
// 역할: (1) 앱 셸(정적 파일)만 가볍게 캐싱해서 홈화면 아이콘 실행 시 빠르게 뜨게 함
//       (2) 웹 푸시(Web Push) 알림 수신·표시
// 실데이터(Supabase REST 호출)는 캐싱하지 않음 — 항상 네트워크에서 최신값을 받아옴.

const CACHE_NAME = 'stock-radar-shell-v2';
const SHELL_FILES = ['./', './index.html', './manifest.json', './icon-192.png', './icon-512.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_FILES)).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

// 앱 셸 파일만 "네트워크 우선, 실패 시 캐시" — Supabase/relay-server API 요청(다른 오리진)은 손대지 않음
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return; // 다른 오리진(Supabase, Render 등)은 그대로 통과
  if (event.request.method !== 'GET') return;
  // 글꼴 파일은 바뀌지 않으므로 한 번 받은 것을 그대로 사용(열 때마다 다시 확인하지 않음)
  if (url.pathname.includes('/fonts/')) {
    event.respondWith(caches.match(event.request).then((hit) => hit || fetch(event.request).then((res) => {
      if (res.ok) { const c = res.clone(); caches.open(CACHE_NAME).then((cache) => cache.put(event.request, c)).catch(() => {}); }
      return res;
    })));
    return;
  }

  // app.js?v=… · app.css?v=… · chunks/*.js?v=… (tools/build_web.mjs): 내용이 바뀌면 주소(v)가 바뀌므로 저장본을 바로 씀. 새 버전을 저장할 때 옛 버전은 지움
  if (url.searchParams.has('v') && /\/(app\.(js|css)|chunks\/[\w-]+\.js)$/.test(url.pathname)) {
    event.respondWith(caches.open(CACHE_NAME).then((cache) => cache.match(event.request).then((hit) => hit || fetch(event.request).then((res) => {
      if (res.ok) {
        const c = res.clone();
        cache.keys().then((ks) => Promise.all(ks.filter((k) => new URL(k.url).pathname === url.pathname && k.url !== event.request.url).map((k) => cache.delete(k)))).then(() => cache.put(event.request, c)).catch(() => {});
      }
      return res;
    }))));
    return;
  }

  // 2026-11-13: GitHub Pages 는 파일을 최대 10분 캐시(max-age=600)해서 배포 직후에도 옛 화면이 보일 수 있었음 →
  // 'no-cache' 로 매번 서버에 변경 여부만 확인(변경 없으면 304 로 가볍게, 있으면 즉시 새 파일)
  // 2026-12-23: 통신이 느려 3초 안에 답이 없으면 저장해 둔 화면을 먼저 보여줌(새 파일은 뒤에서 저장 → 다음에 열 때 적용)
  const net = fetch(event.request.url, { cache: 'no-cache', credentials: 'same-origin' }).then((res) => {
    if (res.ok) { const c = res.clone(); caches.open(CACHE_NAME).then((cache) => cache.put(event.request, c)).catch(() => {}); }
    return res;
  });
  const saved = () => caches.match(event.request, { ignoreSearch: event.request.mode === 'navigate' });
  event.respondWith(new Promise((resolve, reject) => {
    const t = setTimeout(() => saved().then((hit) => { if (hit) resolve(hit); }).catch(() => {}), 3000);
    net.then((res) => { clearTimeout(t); resolve(res); }, (e) => { clearTimeout(t); saved().then((hit) => (hit ? resolve(hit) : reject(e)), () => reject(e)); });
  }));
  event.waitUntil(net.catch(() => {}));
});

// ── 웹 푸시 알림 수신 ──────────────────────────────────────────────────────
// relay-server가 web-push로 보내는 페이로드: { title, body, url, tag }
self.addEventListener('push', (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (_) {
    data = { title: 'STOCK RADAR', body: event.data ? event.data.text() : '' };
  }
  const title = data.title || 'STOCK RADAR';
  const options = {
    body: data.body || '',
    icon: 'icon-192.png',
    badge: 'icon-192.png',
    tag: data.tag || undefined,
    data: { url: data.url || './' },
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const targetUrl = (event.notification.data && event.notification.data.url) || './';
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clientsArr) => {
      for (const client of clientsArr) {
        if ('focus' in client) return client.focus();
      }
      if (self.clients.openWindow) return self.clients.openWindow(targetUrl);
    })
  );
});
