// Asteria sky renderer: stereographic projection of the topocentric sky onto a 2D canvas.
//
// Coordinate flow: J2000 equatorial (EQJ) unit vector -> Astronomy Engine's EQJ->HOR rotation
// (precession, nutation, Earth rotation) -> local east/north/up -> optional refraction ->
// view frame -> stereographic plane -> screen.
import * as A from 'astronomy-engine';
import { D2R, radecToVec, starLabel, type Catalog, type Dso } from './catalog';
import type { Layers } from '$lib/state.svelte';

export interface View {
	az: number;
	alt: number;
	fov: number;
}

export interface Observer {
	lat: number;
	lon: number;
	elevation: number;
	bortle?: number | null;
}

export type Kind = 'star' | 'planet' | 'sun' | 'moon' | 'dso' | 'sat' | 'radiant' | 'constellation';

export interface Picked {
	kind: Kind;
	id: string;
	name: string;
	alt: number;
	az: number;
	mag?: number | null;
	ra?: number;
	dec?: number;
	extra?: Record<string, unknown>;
}

export interface SatState {
	name: string;
	norad: number;
	group: string;
	az: number;
	alt: number;
	range: number;
	lit: boolean;
	lat: number;
	lon: number;
	height: number;
}

export interface Radiant {
	code: string;
	name: string;
	ra: number;
	dec: number;
	zhr: number;
	days_from_peak: number;
}

interface Hit {
	x: number;
	y: number;
	r: number;
	pri: number;
	obj: Picked;
}

const R2D = 180 / Math.PI;
const PLANET_BODIES = [
	A.Body.Mercury,
	A.Body.Venus,
	A.Body.Mars,
	A.Body.Jupiter,
	A.Body.Saturn,
	A.Body.Uranus,
	A.Body.Neptune
];
const PLANET_COLOURS: Record<string, string> = {
	Mercury: '#cfc6b8',
	Venus: '#fff4d0',
	Mars: '#ff9a6a',
	Jupiter: '#f6e0bc',
	Saturn: '#f2da92',
	Uranus: '#b5ecf5',
	Neptune: '#93b4ff'
};
const RADII_KM: Record<string, number> = {
	Sun: 695700,
	Moon: 1737.4,
	Mercury: 2439.7,
	Venus: 6051.8,
	Mars: 3389.5,
	Jupiter: 69911,
	Saturn: 58232,
	Uranus: 25362,
	Neptune: 24622
};
const AU = 149597870.7;
const OBLIQ = 23.4392911 * D2R;

function clamp(v: number, a: number, b: number) {
	return v < a ? a : v > b ? b : v;
}
function lerp(a: number, b: number, t: number) {
	return a + (b - a) * t;
}
function smooth(e0: number, e1: number, x: number) {
	const t = clamp((x - e0) / (e1 - e0), 0, 1);
	return t * t * (3 - 2 * t);
}

// B–V colour index to a star tint
function bvColour(bv: number): [number, number, number] {
	const t = clamp((bv + 0.4) / 2.4, 0, 1);
	const stops: [number, [number, number, number]][] = [
		[0, [155, 176, 255]],
		[0.18, [202, 215, 255]],
		[0.3, [248, 247, 255]],
		[0.42, [255, 244, 234]],
		[0.55, [255, 210, 161]],
		[0.75, [255, 180, 120]],
		[1, [255, 150, 90]]
	];
	for (let i = 1; i < stops.length; i++) {
		if (t <= stops[i][0]) {
			const [t0, c0] = stops[i - 1];
			const [t1, c1] = stops[i];
			const u = (t - t0) / (t1 - t0);
			return [lerp(c0[0], c1[0], u), lerp(c0[1], c1[1], u), lerp(c0[2], c1[2], u)];
		}
	}
	return stops[stops.length - 1][1];
}

// Sæmundsson refraction (degrees) for a true altitude in degrees
function refraction(alt: number): number {
	if (alt < -1.5) return 0;
	const h = Math.max(alt, -1.5);
	return 1.02 / Math.tan((h + 10.3 / (h + 5.11)) * D2R) / 60;
}

export function dimMax(dim: string): number {
	if (!dim) return 0;
	const parts = String(dim)
		.split('x')
		.map((x) => parseFloat(x))
		.filter((x) => !isNaN(x));
	return parts.length ? Math.max(...parts) : 0;
}

export class SkyRenderer {
	canvas: HTMLCanvasElement;
	ctx: CanvasRenderingContext2D;
	cat: Catalog | null = null;
	view: View = { az: 180, alt: 35, fov: 100 };
	obs: Observer = { lat: 55.95, lon: -3.19, elevation: 50 };
	layers!: Layers;
	refractionOn = true;
	magBoost = 0;
	/** Night-vision brightness (0 = off). Output becomes red-only, scaled by this factor. */
	nightVision = 0;
	theme: 'light' | 'dark' | 'red' = 'light';
	time = new Date();
	sats: SatState[] = [];
	satTrack: number[] | null = null;
	radiants: Radiant[] = [];
	selected: Picked | null = null;
	hits: Hit[] = [];
	w = 0;
	h = 0;
	dpr = 1;
	scale = 1;

	// per-frame state
	private m = new Float64Array(9); // EQJ -> ENU
	private r = [0, 0, 0];
	private u = [0, 0, 0];
	private f = [0, 0, 0];
	private skyCanvas: HTMLCanvasElement;
	private labelGrid = new Set<number>();
	sunAlt = -30;
	sunAz = 0;
	private sunENU: [number, number, number] = [0, 0, -1];
	bodies: { name: string; body: A.Body; enu: [number, number, number]; alt: number; az: number; mag: number; ra: number; dec: number; dist: number; illum: number }[] = [];

	constructor(canvas: HTMLCanvasElement) {
		this.canvas = canvas;
		this.ctx = canvas.getContext('2d', { alpha: false })!;
		this.skyCanvas = document.createElement('canvas');
	}

	resize(w: number, h: number) {
		this.dpr = Math.min(window.devicePixelRatio || 1, 2.5);
		this.w = w;
		this.h = h;
		this.canvas.width = Math.round(w * this.dpr);
		this.canvas.height = Math.round(h * this.dpr);
		this.canvas.style.width = `${w}px`;
		this.canvas.style.height = `${h}px`;
	}

	// ---------------------------------------------------------------- transforms

	private setup() {
		const t = A.MakeTime(this.time);
		const o = new A.Observer(this.obs.lat, this.obs.lon, this.obs.elevation);
		const rot = A.Rotation_EQJ_HOR(t, o).rot;
		// HOR: x north, y west, z up  ->  ENU: e = -y, n = x, u = z
		// RotateVector: out_i = sum_j rot[j][i] * v_j
		const m = this.m;
		for (let j = 0; j < 3; j++) {
			m[0 + j] = -rot[j][1]; // east row
			m[3 + j] = rot[j][0]; // north row
			m[6 + j] = rot[j][2]; // up row
		}
		// view basis in ENU
		const az = this.view.az * D2R;
		const alt = this.view.alt * D2R;
		this.f = [Math.cos(alt) * Math.sin(az), Math.cos(alt) * Math.cos(az), Math.sin(alt)];
		this.r = [Math.cos(az), -Math.sin(az), 0];
		const [rx, ry, rz] = this.r;
		const [fx, fy, fz] = this.f;
		this.u = [ry * fz - rz * fy, rz * fx - rx * fz, rx * fy - ry * fx];
		this.scale = Math.min(this.w, this.h) / 2 / (2 * Math.tan((this.view.fov * D2R) / 4));

		// Sun, Moon and planets
		this.bodies = [];
		const all = [A.Body.Sun, A.Body.Moon, ...PLANET_BODIES];
		for (const b of all) {
			const eq = A.Equator(b, t, o, false, true);
			const v = radecToVec(eq.ra * 15, eq.dec);
			const enu = this.eqjToENU(v[0], v[1], v[2]);
			const altd = Math.asin(clamp(enu[2], -1, 1)) * R2D;
			const azd = (Math.atan2(enu[0], enu[1]) * R2D + 360) % 360;
			let mag = -26.7;
			let illum = 1;
			if (b !== A.Body.Sun) {
				const ill = A.Illumination(b, t);
				mag = ill.mag;
				illum = ill.phase_fraction;
			}
			this.bodies.push({ name: b, body: b, enu, alt: altd, az: azd, mag, ra: eq.ra * 15, dec: eq.dec, dist: eq.dist, illum });
		}
		const sun = this.bodies[0];
		this.sunAlt = sun.alt;
		this.sunAz = sun.az;
		this.sunENU = sun.enu;
	}

	eqjToENU(x: number, y: number, z: number): [number, number, number] {
		const m = this.m;
		return [m[0] * x + m[1] * y + m[2] * z, m[3] * x + m[4] * y + m[5] * z, m[6] * x + m[7] * y + m[8] * z];
	}

	// Project an ENU unit vector. Returns screen x, y (CSS px) and depth (cos angle from centre).
	private out = [0, 0, 0];
	projENU(e: number, n: number, up: number): number[] {
		if (this.refractionOn && up < 0.35 && up > -0.03) {
			const alt = Math.asin(up) * R2D;
			const na = (alt + refraction(alt)) * D2R;
			const hc = Math.cos(na) / Math.sqrt(e * e + n * n || 1);
			e *= hc;
			n *= hc;
			up = Math.sin(na);
		}
		const r = this.r,
			u = this.u,
			f = this.f;
		const dx = e * r[0] + n * r[1] + up * r[2];
		const dy = e * u[0] + n * u[1] + up * u[2];
		const dz = e * f[0] + n * f[1] + up * f[2];
		const k = 2 / (1 + Math.max(dz, -0.98));
		const o = this.out;
		o[0] = this.w / 2 + dx * k * this.scale;
		o[1] = this.h / 2 - dy * k * this.scale;
		o[2] = dz;
		return o;
	}

	projAltAz(alt: number, az: number): number[] {
		const a = alt * D2R,
			z = az * D2R;
		return this.projENU(Math.cos(a) * Math.sin(z), Math.cos(a) * Math.cos(z), Math.sin(a));
	}

	// Screen point -> alt/az (no refraction inverse; fine for interaction)
	unproject(x: number, y: number): { alt: number; az: number } {
		const X = (x - this.w / 2) / this.scale;
		const Y = -(y - this.h / 2) / this.scale;
		const p2 = X * X + Y * Y;
		const dz = (4 - p2) / (4 + p2);
		const dx = (X * (1 + dz)) / 2;
		const dy = (Y * (1 + dz)) / 2;
		const r = this.r,
			u = this.u,
			f = this.f;
		const e = dx * r[0] + dy * u[0] + dz * f[0];
		const n = dx * r[1] + dy * u[1] + dz * f[1];
		const up = dx * r[2] + dy * u[2] + dz * f[2];
		return { alt: Math.asin(clamp(up, -1, 1)) * R2D, az: (Math.atan2(e, n) * R2D + 360) % 360 };
	}

	visible(p: number[], pad = 20) {
		return p[2] > -0.6 && p[0] > -pad && p[0] < this.w + pad && p[1] > -pad && p[1] < this.h + pad;
	}

	// ---------------------------------------------------------------- sky brightness model

	limitingMag(): number {
		const base = 6.2 - Math.max(0, ((this.obs.bortle ?? 4) - 3) * 0.35) + this.magBoost;
		let lim: number;
		if (!this.layers.atmosphere) lim = base;
		else {
			const s = this.sunAlt;
			if (s > 0) lim = -1.5;
			else if (s > -6) lim = lerp(-1.5, 2.2, -s / 6);
			else if (s > -12) lim = lerp(2.2, 4.6, (-s - 6) / 6);
			else if (s > -18) lim = lerp(4.6, base, (-s - 12) / 6);
			else lim = base;
			// moonlight
			const moon = this.bodies[1];
			if (moon && moon.alt > 0 && s < -6) lim -= moon.illum * 1.1 * Math.min(1, moon.alt / 20);
		}
		// zooming in reveals fainter stars, like a pair of binoculars
		const zoom = Math.max(0, Math.log10(90 / this.view.fov)) * 2.2;
		return Math.min(lim + zoom, 8.5);
	}

	private skyColour(alt: number, cosSun: number): [number, number, number] {
		const s = this.sunAlt;
		if (alt < 0) {
			// ground: picks up a little of the sky brightness
			const day = smooth(-12, 4, s);
			const g = lerp(10, 58, day);
			const shade = 1 - Math.min(1, -alt / 30) * 0.35;
			return [g * 0.82 * shade, g * 0.9 * shade, g * 0.78 * shade];
		}
		const night: [number, number, number] = [5, 9, 20];
		const day = smooth(-4, 8, s);
		const tw = smooth(-18, -2, s) * (1 - day);
		const hz = Math.exp(-alt / 14);
		const toward = Math.pow((1 + cosSun) / 2, 3);
		// zenith colours
		let r = lerp(night[0], 52, day) + tw * 22;
		let g = lerp(night[1], 112, day) + tw * 38;
		let b = lerp(night[2], 196, day) + tw * 70;
		// horizon glow: pale blue by day, amber near the Sun in twilight
		r += hz * (day * 110 + tw * (60 + 170 * toward));
		g += hz * (day * 88 + tw * (40 + 80 * toward));
		b += hz * (day * 45 + tw * (45 - 10 * toward));
		// sky glow from artificial light
		const lp = Math.max(0, (this.obs.bortle ?? 4) - 2) * 4 * (1 - day);
		r += hz * lp * 1.6;
		g += hz * lp * 1.2;
		b += hz * lp * 0.8;
		// halo around the Sun by day
		if (day > 0) {
			const halo = Math.pow(Math.max(0, cosSun), 40) * day;
			r += halo * 120;
			g += halo * 110;
			b += halo * 70;
		}
		return [Math.min(r, 255), Math.min(g, 255), Math.min(b, 255)];
	}

	private drawSky() {
		const ctx = this.ctx;
		if (!this.layers.atmosphere) {
			ctx.fillStyle = '#050914';
			ctx.fillRect(0, 0, this.w, this.h);
			if (this.layers.horizon) this.drawGroundFlat();
			return;
		}
		const cw = 160,
			ch = Math.max(8, Math.round((160 * this.h) / this.w));
		const sc = this.skyCanvas;
		if (sc.width !== cw || sc.height !== ch) {
			sc.width = cw;
			sc.height = ch;
		}
		const sctx = sc.getContext('2d')!;
		const img = sctx.createImageData(cw, ch);
		const [se, sn, su] = this.sunENU;
		for (let j = 0; j < ch; j++) {
			for (let i = 0; i < cw; i++) {
				const x = ((i + 0.5) / cw) * this.w;
				const y = ((j + 0.5) / ch) * this.h;
				const X = (x - this.w / 2) / this.scale;
				const Y = -(y - this.h / 2) / this.scale;
				const p2 = X * X + Y * Y;
				const dz = (4 - p2) / (4 + p2);
				const dx = (X * (1 + dz)) / 2;
				const dy = (Y * (1 + dz)) / 2;
				const e = dx * this.r[0] + dy * this.u[0] + dz * this.f[0];
				const n = dx * this.r[1] + dy * this.u[1] + dz * this.f[1];
				const up = dx * this.r[2] + dy * this.u[2] + dz * this.f[2];
				const alt = Math.asin(clamp(up, -1, 1)) * R2D;
				const cosSun = e * se + n * sn + up * su;
				const c = this.skyColour(this.layers.horizon ? alt : Math.abs(alt), cosSun);
				const o = (j * cw + i) * 4;
				img.data[o] = c[0];
				img.data[o + 1] = c[1];
				img.data[o + 2] = c[2];
				img.data[o + 3] = 255;
			}
		}
		sctx.putImageData(img, 0, 0);
		this.ctx.imageSmoothingEnabled = true;
		this.ctx.imageSmoothingQuality = 'high';
		this.ctx.drawImage(sc, 0, 0, this.w, this.h);
	}

	private drawGroundFlat() {
		const ctx = this.ctx;
		ctx.beginPath();
		let first = true;
		for (let az = 0; az <= 360; az += 2) {
			const p = this.projAltAz(0, az);
			if (p[2] < -0.9) continue;
			if (first) ctx.moveTo(p[0], p[1]);
			else ctx.lineTo(p[0], p[1]);
			first = false;
		}
		ctx.strokeStyle = 'rgba(120,140,120,0.6)';
		ctx.lineWidth = 1;
		ctx.stroke();
	}

	// ---------------------------------------------------------------- layers

	private polyline(points: [number, number, number][], maxJump = 0.6) {
		// points as ENU vectors; breaks the path behind the viewer and on huge jumps
		const ctx = this.ctx;
		let pen = false;
		let lx = 0,
			ly = 0;
		for (const v of points) {
			const p = this.projENU(v[0], v[1], v[2]);
			if (p[2] < -0.5) {
				pen = false;
				continue;
			}
			if (pen && Math.hypot(p[0] - lx, p[1] - ly) > Math.max(this.w, this.h) * maxJump) pen = false;
			if (!pen) ctx.moveTo(p[0], p[1]);
			else ctx.lineTo(p[0], p[1]);
			lx = p[0];
			ly = p[1];
			pen = true;
		}
	}

	private altAzVec(alt: number, az: number): [number, number, number] {
		const a = alt * D2R,
			z = az * D2R;
		return [Math.cos(a) * Math.sin(z), Math.cos(a) * Math.cos(z), Math.sin(a)];
	}

	private drawAltAzGrid() {
		const ctx = this.ctx;
		ctx.beginPath();
		for (let alt = 15; alt < 90; alt += 15) {
			const pts: [number, number, number][] = [];
			for (let az = 0; az <= 360; az += 2) pts.push(this.altAzVec(alt, az));
			this.polyline(pts);
		}
		for (let az = 0; az < 360; az += 15) {
			const pts: [number, number, number][] = [];
			for (let alt = 0; alt <= 90; alt += 2) pts.push(this.altAzVec(alt, az));
			this.polyline(pts);
		}
		ctx.strokeStyle = 'rgba(120,170,255,0.18)';
		ctx.lineWidth = 1;
		ctx.stroke();
		ctx.fillStyle = 'rgba(150,190,255,0.55)';
		ctx.font = '500 10px "Archivo Variable", sans-serif';
		for (let alt = 15; alt < 90; alt += 15) {
			const p = this.projAltAz(alt, this.view.az + 2);
			if (this.visible(p)) ctx.fillText(`${alt}°`, p[0] + 3, p[1] - 3);
		}
	}

	private drawEquatorialGrid() {
		const ctx = this.ctx;
		ctx.beginPath();
		for (let dec = -60; dec <= 80; dec += 20) {
			const pts: [number, number, number][] = [];
			for (let ra = 0; ra <= 360; ra += 3) {
				const v = radecToVec(ra, dec);
				pts.push(this.eqjToENU(v[0], v[1], v[2]));
			}
			this.polyline(pts);
		}
		for (let ra = 0; ra < 360; ra += 30) {
			const pts: [number, number, number][] = [];
			for (let dec = -88; dec <= 88; dec += 3) {
				const v = radecToVec(ra, dec);
				pts.push(this.eqjToENU(v[0], v[1], v[2]));
			}
			this.polyline(pts);
		}
		ctx.strokeStyle = 'rgba(110,200,200,0.16)';
		ctx.lineWidth = 1;
		ctx.stroke();
		// celestial equator a little stronger
		ctx.beginPath();
		const eqPts: [number, number, number][] = [];
		for (let ra = 0; ra <= 360; ra += 2) {
			const v = radecToVec(ra, 0);
			eqPts.push(this.eqjToENU(v[0], v[1], v[2]));
		}
		this.polyline(eqPts);
		ctx.strokeStyle = 'rgba(110,200,200,0.35)';
		ctx.stroke();
	}

	private drawEcliptic() {
		const ctx = this.ctx;
		const pts: [number, number, number][] = [];
		for (let l = 0; l <= 360; l += 2) {
			const lr = l * D2R;
			const x = Math.cos(lr),
				y = Math.sin(lr) * Math.cos(OBLIQ),
				z = Math.sin(lr) * Math.sin(OBLIQ);
			pts.push(this.eqjToENU(x, y, z));
		}
		ctx.beginPath();
		this.polyline(pts);
		ctx.setLineDash([6, 6]);
		ctx.strokeStyle = 'rgba(240,190,90,0.45)';
		ctx.lineWidth = 1;
		ctx.stroke();
		ctx.setLineDash([]);
	}

	private drawMilkyWay(night: number) {
		if (!this.cat || night <= 0.05) return;
		const ctx = this.ctx;
		this.cat.milkyWay.forEach((level, li) => {
			ctx.beginPath();
			for (const poly of level) {
				let first = true;
				let ok = true;
				const pts: number[][] = [];
				for (const [ra, dec] of poly) {
					const v = radecToVec(ra, dec);
					const e = this.eqjToENU(v[0], v[1], v[2]);
					const p = this.projENU(e[0], e[1], e[2]);
					if (p[2] < -0.55) {
						ok = false;
						break;
					}
					pts.push([p[0], p[1]]);
				}
				if (!ok) continue;
				for (const p of pts) {
					if (first) ctx.moveTo(p[0], p[1]);
					else ctx.lineTo(p[0], p[1]);
					first = false;
				}
				ctx.closePath();
			}
			ctx.fillStyle = `rgba(185,200,255,${(0.045 + li * 0.02) * night})`;
			ctx.fill('nonzero');
		});
	}

	private drawConstellations(alpha: number) {
		if (!this.cat) return;
		const ctx = this.ctx;
		ctx.beginPath();
		for (const c of this.cat.constellations) {
			for (const seg of c.lines) {
				const pts = seg.map(([ra, dec]) => {
					const v = radecToVec(ra, dec);
					return this.eqjToENU(v[0], v[1], v[2]);
				});
				this.polyline(pts, 0.35);
			}
		}
		ctx.strokeStyle = `rgba(140,175,255,${0.42 * alpha})`;
		ctx.lineWidth = 1;
		ctx.stroke();
	}

	private drawConstellationNames(alpha: number) {
		if (!this.cat) return;
		const ctx = this.ctx;
		ctx.font = `500 ${this.view.fov > 120 ? 10 : 11}px "Archivo Variable", sans-serif`;
		ctx.textAlign = 'center';
		ctx.fillStyle = `rgba(150,180,240,${0.75 * alpha})`;
		for (const c of this.cat.constellations) {
			if (this.view.fov > 140 && c.rank > 1) continue;
			const v = radecToVec(c.ra, c.dec);
			const e = this.eqjToENU(v[0], v[1], v[2]);
			if (this.layers.horizon && e[2] < -0.02) continue;
			const p = this.projENU(e[0], e[1], e[2]);
			if (!this.visible(p, 0)) continue;
			ctx.fillText(c.name.toUpperCase() === c.name ? c.name : c.name, p[0], p[1]);
			this.hits.push({
				x: p[0],
				y: p[1],
				r: 18,
				pri: 0,
				obj: { kind: 'constellation', id: c.id, name: c.name, alt: Math.asin(e[2]) * R2D, az: 0, ra: c.ra, dec: c.dec }
			});
		}
		ctx.textAlign = 'left';
	}

	private label(text: string, x: number, y: number, colour: string, font = '500 11px "Archivo Variable", sans-serif', force = false) {
		const cell = (Math.round(x / 70) << 16) ^ Math.round(y / 16);
		if (!force && this.labelGrid.has(cell)) return;
		this.labelGrid.add(cell);
		const ctx = this.ctx;
		ctx.font = font;
		ctx.fillStyle = colour;
		ctx.fillText(text, x, y);
	}

	private drawStars(lim: number) {
		const cat = this.cat;
		if (!cat) return;
		const ctx = this.ctx;
		const n = cat.starMag.length;
		const sizeK = clamp(1.1 + Math.log10(60 / this.view.fov) * 0.5, 0.75, 1.9);
		const bright: [number, number, number, number, number][] = [];
		for (let i = 0; i < n; i++) {
			const mag = cat.starMag[i];
			if (mag > lim) break; // sorted by magnitude
			const x = cat.starVec[i * 3],
				y = cat.starVec[i * 3 + 1],
				z = cat.starVec[i * 3 + 2];
			const m = this.m;
			const e = m[0] * x + m[1] * y + m[2] * z;
			const no = m[3] * x + m[4] * y + m[5] * z;
			const up = m[6] * x + m[7] * y + m[8] * z;
			if (this.layers.horizon && up < -0.01) continue;
			const p = this.projENU(e, no, up);
			if (!this.visible(p, 4)) continue;
			const d = lim - mag;
			const r = clamp((0.55 + d * 0.42) * sizeK, 0.5, 5.5);
			const a = clamp(d / 1.4 + 0.15, 0.15, 1);
			const [cr, cg, cb] = bvColour(cat.starBV[i]);
			if (r > 1.6) {
				bright.push([p[0], p[1], r, i, a]);
				ctx.fillStyle = `rgba(${cr | 0},${cg | 0},${cb | 0},${a})`;
				ctx.beginPath();
				ctx.arc(p[0], p[1], r, 0, Math.PI * 2);
				ctx.fill();
				// soft glow for the brightest
				if (mag < 1.5) {
					const g = ctx.createRadialGradient(p[0], p[1], r, p[0], p[1], r * 3.2);
					g.addColorStop(0, `rgba(${cr | 0},${cg | 0},${cb | 0},${0.28 * a})`);
					g.addColorStop(1, 'rgba(0,0,0,0)');
					ctx.fillStyle = g;
					ctx.beginPath();
					ctx.arc(p[0], p[1], r * 3.2, 0, Math.PI * 2);
					ctx.fill();
				}
			} else {
				ctx.fillStyle = `rgba(${cr | 0},${cg | 0},${cb | 0},${a})`;
				ctx.fillRect(p[0] - r, p[1] - r, r * 2, r * 2);
			}
			if (mag < lim - 1.2 || this.view.fov < 40) {
				this.hits.push({
					x: p[0],
					y: p[1],
					r: Math.max(6, r + 4),
					pri: 1 + (6 - mag) * 0.1,
					obj: {
						kind: 'star',
						id: `HIP${cat.starHip[i]}`,
						name: starLabel(cat.names[String(cat.starHip[i])], cat.starHip[i]),
						alt: Math.asin(up) * R2D,
						az: (Math.atan2(e, no) * R2D + 360) % 360,
						mag,
						ra: cat.starRa[i],
						dec: cat.starDec[i],
						extra: { bv: cat.starBV[i], hip: cat.starHip[i], constellation: cat.names[String(cat.starHip[i])]?.c }
					}
				});
			}
		}
		if (this.layers.starNames) {
			const maxLabels = this.view.fov > 120 ? 14 : this.view.fov > 60 ? 30 : 70;
			let count = 0;
			for (const [x, y, r, i, a] of bright) {
				if (count >= maxLabels) break;
				const nm = cat.names[String(cat.starHip[i])];
				if (!nm?.n) continue;
				this.label(nm.n, x + r + 3, y + 4, `rgba(225,232,250,${0.75 * a})`);
				count++;
			}
		}
	}

	private drawDsos(lim: number) {
		if (!this.cat) return;
		const ctx = this.ctx;
		const showAll = this.view.fov < 30;
		for (const d of this.cat.dsos) {
			const isM = /^M\d+$/.test(d.id);
			if (!isM && !showAll) continue;
			const mag = typeof d.mag === 'number' ? d.mag : parseFloat(String(d.mag)) || 9;
			if (!isM && (mag > lim + 1.5 || (!d.name && mag > 7.5))) continue;
			const v = radecToVec(d.ra, d.dec);
			const e = this.eqjToENU(v[0], v[1], v[2]);
			if (this.layers.horizon && e[2] < -0.01) continue;
			const p = this.projENU(e[0], e[1], e[2]);
			if (!this.visible(p)) continue;
			const sizePx = Math.max(4, ((dimMax(d.dim) / 60) * D2R * this.scale) / 2);
			const s = Math.min(sizePx, 60);
			const fade = clamp((lim + 3.5 - mag) / 3, 0.35, 1);
			ctx.strokeStyle = `rgba(150,220,190,${0.7 * fade})`;
			ctx.lineWidth = 1;
			ctx.beginPath();
			const t = d.type;
			if (['g', 's', 's0', 'e', 'i', 'sd', 'gg'].includes(t)) ctx.ellipse(p[0], p[1], s, s * 0.55, -0.5, 0, Math.PI * 2);
			else if (t === 'oc') {
				ctx.setLineDash([2, 2]);
				ctx.arc(p[0], p[1], s, 0, Math.PI * 2);
			} else if (t === 'gc') {
				ctx.arc(p[0], p[1], s, 0, Math.PI * 2);
				ctx.moveTo(p[0] - s, p[1]);
				ctx.lineTo(p[0] + s, p[1]);
				ctx.moveTo(p[0], p[1] - s);
				ctx.lineTo(p[0], p[1] + s);
			} else if (t === 'pn') {
				ctx.arc(p[0], p[1], s * 0.6, 0, Math.PI * 2);
				ctx.moveTo(p[0] + s, p[1]);
				ctx.arc(p[0], p[1], s, 0, Math.PI * 2);
			} else ctx.rect(p[0] - s, p[1] - s, s * 2, s * 2);
			ctx.stroke();
			ctx.setLineDash([]);
			if (isM && (this.view.fov < 100 || mag < 5)) {
				this.label(d.id, p[0] + s + 2, p[1] - s, `rgba(150,220,190,${0.85 * fade})`, '500 10px "Archivo Variable", sans-serif');
			}
			this.hits.push({
				x: p[0],
				y: p[1],
				r: Math.max(8, s),
				pri: 2,
				obj: {
					kind: 'dso',
					id: d.id,
					name: d.name ? `${d.id} · ${d.name}` : d.id,
					alt: Math.asin(e[2]) * R2D,
					az: (Math.atan2(e[0], e[1]) * R2D + 360) % 360,
					mag,
					ra: d.ra,
					dec: d.dec,
					extra: { dso: d }
				}
			});
		}
	}

	private drawBodies() {
		const ctx = this.ctx;
		for (const b of this.bodies) {
			if (this.layers.horizon && b.alt < -1) continue;
			const p = this.projENU(b.enu[0], b.enu[1], b.enu[2]);
			if (!this.visible(p, 60)) continue;
			const angR = Math.atan(RADII_KM[b.name] / (b.dist * AU));
			const discPx = angR * this.scale;
			let r: number;
			if (b.name === 'Sun') {
				r = Math.max(discPx, 7);
				const g = ctx.createRadialGradient(p[0], p[1], r * 0.6, p[0], p[1], r * 5);
				g.addColorStop(0, 'rgba(255,240,200,0.9)');
				g.addColorStop(1, 'rgba(255,220,150,0)');
				ctx.fillStyle = g;
				ctx.beginPath();
				ctx.arc(p[0], p[1], r * 5, 0, Math.PI * 2);
				ctx.fill();
				ctx.fillStyle = '#fff6dc';
				ctx.beginPath();
				ctx.arc(p[0], p[1], r, 0, Math.PI * 2);
				ctx.fill();
			} else if (b.name === 'Moon') {
				r = Math.max(discPx, 7);
				this.drawMoon(p[0], p[1], r, b.illum);
			} else {
				r = clamp(Math.max(discPx, 2.2 + (2.5 - b.mag) * 0.55), 2, 40);
				const col = PLANET_COLOURS[b.name];
				const g = ctx.createRadialGradient(p[0], p[1], r * 0.5, p[0], p[1], r * 3);
				g.addColorStop(0, col + '66');
				g.addColorStop(1, col + '00');
				ctx.fillStyle = g;
				ctx.beginPath();
				ctx.arc(p[0], p[1], r * 3, 0, Math.PI * 2);
				ctx.fill();
				ctx.fillStyle = col;
				ctx.beginPath();
				ctx.arc(p[0], p[1], r, 0, Math.PI * 2);
				ctx.fill();
				if (b.name === 'Saturn' && r > 3) {
					ctx.strokeStyle = col;
					ctx.lineWidth = Math.max(1, r * 0.18);
					ctx.beginPath();
					ctx.ellipse(p[0], p[1], r * 2.1, r * 0.75, -0.35, 0, Math.PI * 2);
					ctx.stroke();
				}
			}
			const colour = b.name === 'Sun' ? '#ffe7a8' : b.name === 'Moon' ? '#e9e6dc' : PLANET_COLOURS[b.name];
			this.label(b.name, p[0] + r + 5, p[1] + 4, colour, '600 12px "Archivo Variable", sans-serif', true);
			this.hits.push({
				x: p[0],
				y: p[1],
				r: Math.max(r + 6, 12),
				pri: 5,
				obj: {
					kind: b.name === 'Sun' ? 'sun' : b.name === 'Moon' ? 'moon' : 'planet',
					id: b.name.toLowerCase(),
					name: b.name,
					alt: b.alt,
					az: b.az,
					mag: b.mag,
					ra: b.ra,
					dec: b.dec,
					extra: { illumination: b.illum, distance_au: b.dist }
				}
			});
		}
	}

	private drawMoon(x: number, y: number, r: number, k: number) {
		const ctx = this.ctx;
		// direction to the Sun on screen sets the bright limb
		const sp = this.projENU(this.sunENU[0], this.sunENU[1], this.sunENU[2]);
		const sx = sp[0],
			sy = sp[1];
		const ang = Math.atan2(sy - y, sx - x);
		ctx.save();
		ctx.translate(x, y);
		ctx.rotate(ang);
		const halo = ctx.createRadialGradient(0, 0, r, 0, 0, r * 4);
		halo.addColorStop(0, `rgba(230,230,215,${0.25 * k})`);
		halo.addColorStop(1, 'rgba(230,230,215,0)');
		ctx.fillStyle = halo;
		ctx.beginPath();
		ctx.arc(0, 0, r * 4, 0, Math.PI * 2);
		ctx.fill();
		ctx.fillStyle = `rgba(30,34,44,${this.sunAlt > -6 ? 0.12 : 0.55})`;
		ctx.beginPath();
		ctx.arc(0, 0, r, 0, Math.PI * 2);
		ctx.fill();
		// lit half faces +x (towards the Sun); terminator ellipse with semi-axis |2k-1| r
		ctx.fillStyle = '#ece8da';
		ctx.beginPath();
		ctx.arc(0, 0, r, -Math.PI / 2, Math.PI / 2, false);
		const tx = (2 * k - 1) * r;
		ctx.ellipse(0, 0, Math.abs(tx), r, 0, Math.PI / 2, -Math.PI / 2, tx < 0);
		ctx.fill();
		ctx.restore();
	}

	private drawSatellites() {
		const ctx = this.ctx;
		const night = this.sunAlt < -4;
		for (const s of this.sats) {
			if (s.alt < -1) continue;
			const p = this.projAltAz(s.alt, s.az);
			if (!this.visible(p)) continue;
			const station = s.group === 'stations' || s.norad === 25544 || s.norad === 48274;
			const sel = this.selected?.kind === 'sat' && this.selected.id === String(s.norad);
			const visibleNow = s.lit && night;
			const r = station ? 3.4 : 2;
			ctx.beginPath();
			ctx.arc(p[0], p[1], r, 0, Math.PI * 2);
			if (visibleNow) {
				ctx.fillStyle = station ? '#ffd36b' : '#f3f6ff';
				ctx.fill();
			} else {
				ctx.strokeStyle = s.lit ? 'rgba(200,215,255,0.7)' : 'rgba(150,160,190,0.45)';
				ctx.lineWidth = 1;
				ctx.stroke();
			}
			if (sel) {
				ctx.strokeStyle = '#ffd36b';
				ctx.lineWidth = 1.5;
				ctx.beginPath();
				ctx.arc(p[0], p[1], 9, 0, Math.PI * 2);
				ctx.stroke();
			}
			if (this.layers.satLabels && (station || sel || (this.view.fov < 50 && visibleNow))) {
				const name = s.norad === 25544 ? 'ISS' : s.name.replace(/\s*\(.*\)$/, '');
				this.label(name, p[0] + 6, p[1] - 5, station ? '#ffd36b' : 'rgba(220,228,255,0.85)', '600 11px "Archivo Variable", sans-serif', sel || station);
			}
			this.hits.push({
				x: p[0],
				y: p[1],
				r: 9,
				pri: 4,
				obj: {
					kind: 'sat',
					id: String(s.norad),
					name: s.name,
					alt: s.alt,
					az: s.az,
					extra: { range: s.range, lit: s.lit, lat: s.lat, lon: s.lon, height: s.height, group: s.group }
				}
			});
		}
		// predicted path for the selected satellite
		if (this.satTrack && this.selected?.kind === 'sat') {
			ctx.beginPath();
			let pen = false;
			for (let i = 0; i < this.satTrack.length; i += 5) {
				const alt = this.satTrack[i + 1];
				if (alt < -2) {
					pen = false;
					continue;
				}
				const p = this.projAltAz(alt, this.satTrack[i]);
				if (p[2] < -0.5) {
					pen = false;
					continue;
				}
				if (!pen) ctx.moveTo(p[0], p[1]);
				else ctx.lineTo(p[0], p[1]);
				pen = true;
			}
			ctx.strokeStyle = 'rgba(255,211,107,0.6)';
			ctx.setLineDash([3, 4]);
			ctx.lineWidth = 1.5;
			ctx.stroke();
			ctx.setLineDash([]);
		}
	}

	private drawRadiants() {
		const ctx = this.ctx;
		for (const r of this.radiants) {
			const v = radecToVec(r.ra, r.dec);
			const e = this.eqjToENU(v[0], v[1], v[2]);
			if (this.layers.horizon && e[2] < 0) continue;
			const p = this.projENU(e[0], e[1], e[2]);
			if (!this.visible(p)) continue;
			ctx.strokeStyle = 'rgba(255,140,170,0.85)';
			ctx.lineWidth = 1.2;
			ctx.beginPath();
			for (let k = 0; k < 8; k++) {
				const a = (k / 8) * Math.PI * 2;
				ctx.moveTo(p[0] + Math.cos(a) * 5, p[1] + Math.sin(a) * 5);
				ctx.lineTo(p[0] + Math.cos(a) * 12, p[1] + Math.sin(a) * 12);
			}
			ctx.stroke();
			this.label(`${r.name} radiant`, p[0] + 14, p[1] + 4, 'rgba(255,160,185,0.95)', '600 11px "Archivo Variable", sans-serif', true);
			this.hits.push({
				x: p[0],
				y: p[1],
				r: 14,
				pri: 3,
				obj: { kind: 'radiant', id: r.code, name: `${r.name} radiant`, alt: Math.asin(e[2]) * R2D, az: (Math.atan2(e[0], e[1]) * R2D + 360) % 360, ra: r.ra, dec: r.dec, extra: { ...r } }
			});
		}
	}

	private drawHorizonLabels() {
		const ctx = this.ctx;
		const pts = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
		ctx.textAlign = 'center';
		for (let i = 0; i < 8; i++) {
			const p = this.projAltAz(-1.2, i * 45);
			if (!this.visible(p, 0)) continue;
			ctx.font = `${i % 2 === 0 ? 700 : 500} ${i % 2 === 0 ? 15 : 12}px "Archivo Variable", sans-serif`;
			ctx.fillStyle = i === 0 ? '#ff9a8a' : 'rgba(230,236,250,0.85)';
			ctx.fillText(pts[i], p[0], p[1] + 14);
		}
		ctx.textAlign = 'left';
		// horizon line
		ctx.beginPath();
		const hz: [number, number, number][] = [];
		for (let az = 0; az <= 360; az += 1) hz.push(this.altAzVec(0, az));
		this.polyline(hz);
		ctx.strokeStyle = 'rgba(200,215,200,0.35)';
		ctx.lineWidth = 1;
		ctx.stroke();
	}

	private drawSelection() {
		const s = this.selected;
		if (!s) return;
		let p: number[] | null = null;
		if (s.kind === 'sat') {
			const sat = this.sats.find((x) => String(x.norad) === s.id);
			if (sat) p = this.projAltAz(sat.alt, sat.az);
		} else if (s.kind === 'sun' || s.kind === 'moon' || s.kind === 'planet') {
			const b = this.bodies.find((x) => x.name.toLowerCase() === s.id);
			if (b) p = this.projENU(b.enu[0], b.enu[1], b.enu[2]);
		} else if (s.ra !== undefined && s.dec !== undefined) {
			const v = radecToVec(s.ra, s.dec);
			const e = this.eqjToENU(v[0], v[1], v[2]);
			p = this.projENU(e[0], e[1], e[2]);
		}
		if (!p || !this.visible(p)) return;
		const ctx = this.ctx;
		ctx.strokeStyle = '#e3a43a';
		ctx.lineWidth = 2;
		const r = 16;
		for (let k = 0; k < 4; k++) {
			const a = (k * Math.PI) / 2 + Math.PI / 4;
			ctx.beginPath();
			ctx.arc(p[0], p[1], r, a - 0.35, a + 0.35);
			ctx.stroke();
		}
	}

	// ---------------------------------------------------------------- main draw

	render() {
		if (!this.w || !this.h) return;
		const ctx = this.ctx;
		ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
		this.hits = [];
		this.labelGrid.clear();
		this.setup();
		this.drawSky();

		const night = this.layers.atmosphere ? smooth(-6, -16, this.sunAlt) : 1;
		const lineAlpha = this.layers.atmosphere ? 0.35 + 0.65 * smooth(2, -10, this.sunAlt) : 1;
		const lim = this.limitingMag();

		if (this.layers.milkyWay) this.drawMilkyWay(night);
		if (this.layers.grid) this.drawAltAzGrid();
		if (this.layers.equatorial) this.drawEquatorialGrid();
		if (this.layers.ecliptic) this.drawEcliptic();
		if (this.layers.constellations) this.drawConstellations(lineAlpha);
		if (this.layers.constellationNames) this.drawConstellationNames(lineAlpha);
		if (this.layers.dso) this.drawDsos(lim);
		this.drawStars(lim);
		if (this.layers.radiants) this.drawRadiants();
		if (this.layers.planets) this.drawBodies();
		if (this.layers.satellites) this.drawSatellites();
		this.drawSelection();
		if (this.layers.horizon) this.drawHorizonLabels();
		if (this.nightVision > 0) this.toRed(this.nightVision);
	}

	// Map the frame to red only: 'color' keeps luminance with a red hue, then 'multiply' strips
	// green and blue and applies the brightness. Both blend modes are supported by Safari's canvas.
	private toRed(k: number) {
		const ctx = this.ctx;
		ctx.save();
		ctx.setTransform(1, 0, 0, 1, 0, 0);
		ctx.globalCompositeOperation = 'color';
		ctx.fillStyle = '#ff0000';
		ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
		ctx.globalCompositeOperation = 'multiply';
		ctx.fillStyle = `rgb(${Math.round(255 * k)},0,0)`;
		ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
		ctx.restore();
	}

	pick(x: number, y: number): Picked | null {
		let best: Hit | null = null;
		let bestScore = Infinity;
		for (const h of this.hits) {
			const d = Math.hypot(h.x - x, h.y - y);
			if (d > h.r + 6) continue;
			const score = d - h.pri * 4;
			if (score < bestScore) {
				bestScore = score;
				best = h;
			}
		}
		return best?.obj ?? null;
	}

	// Position of a picked object right now (for follow mode / centring)
	locate(p: Picked): { alt: number; az: number } | null {
		if (p.kind === 'sat') {
			const s = this.sats.find((x) => String(x.norad) === p.id);
			return s ? { alt: s.alt, az: s.az } : null;
		}
		if (p.kind === 'sun' || p.kind === 'moon' || p.kind === 'planet') {
			const b = this.bodies.find((x) => x.name.toLowerCase() === p.id);
			return b ? { alt: b.alt, az: b.az } : null;
		}
		if (p.ra !== undefined && p.dec !== undefined) {
			const v = radecToVec(p.ra, p.dec);
			const e = this.eqjToENU(v[0], v[1], v[2]);
			return { alt: Math.asin(clamp(e[2], -1, 1)) * R2D, az: (Math.atan2(e[0], e[1]) * R2D + 360) % 360 };
		}
		return null;
	}
}

export function findDso(cat: Catalog, id: string): Dso | undefined {
	return cat.dsos.find((d) => d.id.toLowerCase() === id.toLowerCase());
}
