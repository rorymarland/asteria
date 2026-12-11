import { currentPlace } from './state.svelte';

export interface Envelope<T> {
	data: T | null;
	fetched: number | null;
	stale: boolean;
	error?: string;
}

export async function api<T = any>(path: string, params: Record<string, any> = {}, withPlace = false): Promise<T> {
	const q = new URLSearchParams();
	if (withPlace) {
		const p = currentPlace();
		q.set('lat', String(p.lat));
		q.set('lon', String(p.lon));
		if (!path.startsWith('/api/aurora') && !path.startsWith('/api/conditions')) q.set('elev', String(p.elevation ?? 0));
	}
	for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null) q.set(k, String(v));
	const qs = q.toString();
	const url = `${path}${qs ? '?' + qs : ''}`;
	// Short client cache plus in-flight de-duplication: going back to a page is instant,
	// and the server's own cache keeps the data fresh.
	const hit = cache.get(url);
	if (hit && Date.now() - hit.t < TTL) return hit.v as T;
	let p = inflight.get(url);
	if (!p) {
		p = fetch(url)
			.then((r) => {
				if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
				return r.json();
			})
			.then((v) => {
				cache.set(url, { t: Date.now(), v });
				return v;
			})
			.finally(() => inflight.delete(url));
		inflight.set(url, p);
	}
	return p as Promise<T>;
}

const TTL = 60_000;
const cache = new Map<string, { t: number; v: unknown }>();
const inflight = new Map<string, Promise<unknown>>();

export function clearApiCache() {
	cache.clear();
}

export async function send<T = any>(path: string, method: string, body?: unknown): Promise<T> {
	cache.clear();
	const r = await fetch(path, {
		method,
		headers: body ? { 'Content-Type': 'application/json' } : undefined,
		body: body ? JSON.stringify(body) : undefined
	});
	if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
	return r.json();
}

export function proxied(url: string | null | undefined): string | null {
	if (!url) return null;
	return `/api/proxy?url=${encodeURIComponent(url)}`;
}
