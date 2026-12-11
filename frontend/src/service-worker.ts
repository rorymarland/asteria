/// <reference types="@sveltejs/kit" />
/// <reference no-default-lib="true"/>
/// <reference lib="esnext" />
/// <reference lib="webworker" />
// Offline-first shell: the app, fonts and sky catalogues are cached on install, so the sky
// opens instantly (even with no signal) and only live data goes over the network.
import { build, files, version } from '$service-worker';

const sw = self as unknown as ServiceWorkerGlobalScope;
const CACHE = `asteria-${version}`;
const SHELL = [...build, ...files.filter((f) => !f.startsWith('/data/stars-deep'))];
const LAZY = files.filter((f) => f.startsWith('/data/stars-deep'));

sw.addEventListener('install', (event) => {
	event.waitUntil(
		caches
			.open(CACHE)
			.then((c) => c.addAll(SHELL))
			.then(() => sw.skipWaiting())
	);
});

sw.addEventListener('activate', (event) => {
	event.waitUntil(
		caches
			.keys()
			.then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
			.then(() => sw.clients.claim())
			// the large faint-star file is fetched once the app is installed, off the critical path
			.then(() => caches.open(CACHE).then((c) => c.addAll(LAZY).catch(() => {})))
	);
});

sw.addEventListener('fetch', (event) => {
	const req = event.request;
	if (req.method !== 'GET') return;
	const url = new URL(req.url);
	if (url.origin !== sw.location.origin) return;

	// Live data always goes to the server
	if (url.pathname.startsWith('/api/')) return;

	// App navigation: network first so updates arrive, cached shell when offline
	if (req.mode === 'navigate') {
		event.respondWith(
			fetch(req)
				.then((res) => {
					const copy = res.clone();
					caches.open(CACHE).then((c) => c.put('/index.html', copy));
					return res;
				})
				.catch(async () => (await caches.match('/index.html')) || Response.error())
		);
		return;
	}

	// Hashed assets and catalogues: cache first
	event.respondWith(
		caches.match(req).then(
			(hit) =>
				hit ||
				fetch(req).then((res) => {
					if (res.ok && (url.pathname.startsWith('/_app/') || url.pathname.startsWith('/data/'))) {
						const copy = res.clone();
						caches.open(CACHE).then((c) => c.put(req, copy));
					}
					return res;
				})
		)
	);
});
