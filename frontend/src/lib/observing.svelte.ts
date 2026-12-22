// Observing list and log, shared by the sky view, object pages, Tonight and the Observing page.
import * as A from 'astronomy-engine';
import { api, send } from './api';
import { currentPlace } from './state.svelte';
import { cometStore } from './sky/comets';

export interface ListItem {
	id: string;
	name: string;
	kind: string;
	ra?: number | null;
	dec?: number | null;
	note?: string | null;
	added?: number;
}

export interface LogEntry {
	id: string;
	object_id?: string | null;
	name: string;
	time: number;
	place?: string | null;
	rating?: number | null;
	seeing?: number | null;
	equipment?: string | null;
	notes?: string | null;
	score?: number | null;
	cloud?: number | null;
}

export const observing = $state({ list: [] as ListItem[], log: [] as LogEntry[], loaded: false });

export async function loadObserving(force = false) {
	if (observing.loaded && !force) return;
	try {
		const r = await api('/api/observing');
		observing.list = r.list;
		observing.log = r.log;
		observing.loaded = true;
	} catch {
		/* offline */
	}
}

export function onList(id: string): boolean {
	return observing.list.some((x) => x.id === id);
}

export async function toggleList(item: ListItem) {
	const r = onList(item.id)
		? await send(`/api/observing/list/${encodeURIComponent(item.id)}`, 'DELETE')
		: await send('/api/observing/list', 'POST', item);
	observing.list = r.list;
	observing.log = r.log;
}

export async function addLog(entry: Omit<LogEntry, 'id' | 'time'> & { time?: number }) {
	const r = await send('/api/observing/log', 'POST', entry);
	observing.list = r.list;
	observing.log = r.log;
}

export async function removeLog(id: string) {
	const r = await send(`/api/observing/log/${id}`, 'DELETE');
	observing.list = r.list;
	observing.log = r.log;
}

export const BODY: Record<string, A.Body> = {
	sun: A.Body.Sun,
	moon: A.Body.Moon,
	mercury: A.Body.Mercury,
	venus: A.Body.Venus,
	mars: A.Body.Mars,
	jupiter: A.Body.Jupiter,
	saturn: A.Body.Saturn,
	uranus: A.Body.Uranus,
	neptune: A.Body.Neptune
};

/** Local horizon altitude (terrain + obstructions) at an azimuth. */
export function horizonAt(profile: number[] | null | undefined, az: number): number {
	if (!profile || !profile.length) return 0;
	const n = profile.length;
	return profile[Math.round(az / (360 / n)) % n] ?? 0;
}

export interface Placement {
	bestTime: number | null;
	bestAlt: number;
	bestAz: number;
	hours: number; // dark hours above the local horizon and 15° up
	clearFrom: number | null;
	clearUntil: number | null;
}

/**
 * Where an object sits during the coming night: best altitude in darkness, and the span it is
 * clear of the local horizon. Works for planets (by id) and fixed objects (J2000 RA/Dec).
 */
export function placementTonight(item: { id: string; ra?: number | null; dec?: number | null }, profile?: number[] | null, from = Date.now()): Placement | null {
	const p = currentPlace();
	const o = new A.Observer(p.lat, p.lon, p.elevation ?? 0);
	const comet = item.id.startsWith('comet-') ? cometStore.rows.find((c) => c.id === item.id) : null;
	if (comet) item = { id: item.id, ra: comet.ra, dec: comet.dec }; // comets move: use today's place, not where it was when listed
	const body = BODY[item.id.toLowerCase()];
	if (!body && (item.ra === null || item.ra === undefined || item.dec === null || item.dec === undefined)) return null;
	if (!body) A.DefineStar(A.Body.Star2, item.ra! / 15, item.dec!, 1000);
	const b = body ?? A.Body.Star2;
	// From now (or the coming evening) through the next 18 hours, every 10 minutes
	let best: Placement = { bestTime: null, bestAlt: -90, bestAz: 0, hours: 0, clearFrom: null, clearUntil: null };
	for (let k = 0; k <= 108; k++) {
		const t = from + k * 600_000;
		const at = A.MakeTime(new Date(t));
		const s = A.Equator(A.Body.Sun, at, o, true, true);
		const sunAlt = A.Horizon(at, o, s.ra, s.dec, 'normal').altitude;
		if (sunAlt > -12) continue;
		const e = A.Equator(b, at, o, true, true);
		const h = A.Horizon(at, o, e.ra, e.dec, 'normal');
		const clear = h.altitude > horizonAt(profile, h.azimuth) + 1;
		if (clear) {
			best.clearFrom ??= t;
			best.clearUntil = t;
			if (h.altitude >= 15) best.hours += 1 / 6;
		}
		if (clear && h.altitude > best.bestAlt) {
			best.bestAlt = h.altitude;
			best.bestAz = h.azimuth;
			best.bestTime = t;
		}
	}
	return best;
}

// Combined local horizon (terrain skyline + painted obstructions) for the current place
const horizonCache = new Map<string, Promise<{ terrain: number[] | null; obstructions: number[] | null }>>();

export function loadHorizon(force = false): Promise<{ terrain: number[] | null; obstructions: number[] | null }> {
	const p = currentPlace();
	const key = `${p.lat},${p.lon},${p.elevation}`;
	if (!force && horizonCache.has(key)) return horizonCache.get(key)!;
	const pr = Promise.all([
		api('/api/horizon', {}, true).catch(() => null),
		api('/api/obstructions', { lat: p.lat, lon: p.lon }).catch(() => null)
	]).then(([h, o]) => ({ terrain: h?.data?.alt ?? null, obstructions: o?.alt ?? null }));
	horizonCache.set(key, pr);
	return pr;
}

export function combined(h: { terrain: number[] | null; obstructions: number[] | null } | null): number[] | null {
	if (!h || (!h.terrain && !h.obstructions)) return null;
	const n = 720;
	const out = new Array(n);
	for (let i = 0; i < n; i++) out[i] = Math.max(h.terrain?.[i] ?? 0, h.obstructions?.[i] ?? 0);
	return out;
}

export function forgetHorizon() {
	horizonCache.clear();
}
