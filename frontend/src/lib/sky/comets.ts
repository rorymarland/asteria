// Comet positions from Minor Planet Center elements, for any simulated time.
// Mirrors backend/app/comets.py: one universal-variable solver covers every kind of orbit.
import * as A from 'astronomy-engine';
import { api } from '$lib/api';

export interface CometEl {
	id: string;
	name: string;
	tp: number; // perihelion, TT days from J2000
	q: number;
	e: number;
	w: number;
	node: number;
	i: number;
	g: number;
	k: number;
}

export interface CometRow extends CometEl {
	ra: number;
	dec: number;
	mag: number;
	r: number;
	delta: number;
	elongation: number;
	constellation: string;
	best_alt: number | null;
	best_az: number | null;
	best_time: string | null;
	peak_mag: number;
	peak_time: string;
	trend: 'brightening' | 'fading' | 'steady';
	mag_curve: { time: string; mag: number }[];
}

const K = 0.01720209895;
const D = Math.PI / 180;
const OB = 23.4392911 * D;
const C_AUDAY = 173.1446326846693;

function stumpff(z: number): [number, number] {
	if (z > 1e-3) {
		const s = Math.sqrt(z);
		return [(1 - Math.cos(s)) / z, (s - Math.sin(s)) / (z * s)];
	}
	if (z < -1e-3) {
		const s = Math.sqrt(-z);
		return [(Math.cosh(s) - 1) / -z, (Math.sinh(s) - s) / (-z * s)];
	}
	return [0.5 - z / 24 + (z * z) / 720, 1 / 6 - z / 120 + (z * z) / 5040];
}

function perifocal(q: number, e: number, dt: number): [number, number] {
	const al = (1 - e) / q;
	if (al > 1e-9) {
		const period = (2 * Math.PI) / (K * al ** 1.5);
		dt -= period * Math.round(dt / period);
	}
	const target = K * Math.abs(dt);
	let lo = 0;
	let hi = target / q;
	if (al > 1e-9) hi = Math.min(hi, (1.0001 * Math.PI) / Math.sqrt(al));
	let chi = Math.min(hi, Math.cbrt(6 * target));
	for (let n = 0; n < 80; n++) {
		const z = al * chi * chi;
		if (z < -2.5e5) {
			hi = chi;
			chi = (lo + hi) / 2;
			continue;
		}
		const [c, s] = stumpff(z);
		const f = e * chi ** 3 * s + q * chi - target;
		if (f > 0) hi = chi;
		else lo = chi;
		let next = chi - f / (e * chi * chi * c + q);
		if (!(next >= lo && next <= hi)) next = (lo + hi) / 2;
		const done = Math.abs(next - chi) < 1e-12 * (1 + chi);
		chi = next;
		if (done) break;
	}
	const [c, s] = stumpff(al * chi * chi);
	const y = (target - chi ** 3 * s) * Math.sqrt((1 + e) / q);
	return [q - chi * chi * c, dt >= 0 ? y : -y];
}

function helio(el: CometEl, tt: number): [number, number, number] {
	const [x, y] = perifocal(el.q, el.e, tt - el.tp);
	const cw = Math.cos(el.w * D),
		sw = Math.sin(el.w * D),
		cn = Math.cos(el.node * D),
		sn = Math.sin(el.node * D),
		ci = Math.cos(el.i * D),
		si = Math.sin(el.i * D);
	const ex = (cw * cn - sw * sn * ci) * x + (-sw * cn - cw * sn * ci) * y;
	const ey = (cw * sn + sw * cn * ci) * x + (-sw * sn + cw * cn * ci) * y;
	const ez = sw * si * x + cw * si * y;
	return [ex, ey * Math.cos(OB) - ez * Math.sin(OB), ey * Math.sin(OB) + ez * Math.cos(OB)];
}

export interface CometState {
	ra: number;
	dec: number;
	/** Geocentric J2000 unit vector. */
	vec: [number, number, number];
	/** Unit vector away from the Sun, the way the gas tail points. */
	tail: [number, number, number];
	delta: number;
	r: number;
	mag: number;
}

export function cometState(el: CometEl, t: A.AstroTime, earth = A.HelioVector(A.Body.Earth, t)): CometState {
	let lt = 0;
	let h: [number, number, number] = [0, 0, 0];
	let g: [number, number, number] = [0, 0, 0];
	let delta = 1;
	for (let n = 0; n < 2; n++) {
		h = helio(el, t.tt - lt);
		g = [h[0] - earth.x, h[1] - earth.y, h[2] - earth.z];
		delta = Math.hypot(...g);
		lt = delta / C_AUDAY;
	}
	const r = Math.hypot(...h);
	return {
		ra: ((Math.atan2(g[1], g[0]) / D) + 360) % 360,
		dec: Math.asin(g[2] / delta) / D,
		vec: [g[0] / delta, g[1] / delta, g[2] / delta],
		tail: [h[0] / r, h[1] / r, h[2] / r],
		delta,
		r,
		mag: el.g + 5 * Math.log10(delta) + 2.5 * el.k * Math.log10(r)
	};
}

export const cometStore: { rows: CometRow[]; fetched: number | null } = { rows: [], fetched: null };

export async function loadComets(): Promise<CometRow[]> {
	const r = await api('/api/comets', {}, true);
	cometStore.rows = r.comets ?? [];
	cometStore.fetched = r.fetched;
	return cometStore.rows;
}

/** 'C/2025 Y1 (ATLAS)' stays whole; long discoverer names are cut for map labels. */
export function shortName(name: string): string {
	return name.replace(/\s*\(.*\)$/, '');
}
