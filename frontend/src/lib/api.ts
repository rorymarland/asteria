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
	const r = await fetch(`${path}${qs ? '?' + qs : ''}`);
	if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
	return r.json();
}

export async function send<T = any>(path: string, method: string, body?: unknown): Promise<T> {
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
