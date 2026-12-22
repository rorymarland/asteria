// Close-up drawing of the Moon and planets: phases, Saturn's rings, Jupiter's belts and
// Galilean moons, and the Moon's seas, all placed from real geometry rather than as pictures.
import * as A from 'astronomy-engine';

type V3 = [number, number, number];
/** Projects a J2000 equatorial vector (any length) to screen pixels. */
export type Project = (v: V3) => { x: number; y: number };

export const AU_KM = 149597870.7;
const D = Math.PI / 180;

const norm = (v: V3): V3 => {
	const l = Math.hypot(...v);
	return [v[0] / l, v[1] / l, v[2] / l];
};
const cross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** Screen angle of a small step from `at` in direction `dir`. */
function screenAngle(project: Project, at: V3, dir: V3): number {
	const d = norm(dir);
	const l = Math.hypot(...at);
	const a = project(at);
	const x = a.x,
		y = a.y;
	const b = project([at[0] + d[0] * l * 1e-3, at[1] + d[1] * l * 1e-3, at[2] + d[2] * l * 1e-3]);
	return Math.atan2(b.y - y, b.x - x);
}

// Seas and rayed craters: selenographic latitude, east longitude, radius in km
const SEAS: [number, number, number][] = [
	[33, -16, 560], [28, 17.5, 340], [8.5, 31, 400], [17, 59, 250], [-7.8, 51, 400], [-15, 35, 170],
	[-24, -39, 210], [-21, -16.6, 350], [-10, -23, 190], [13, 3.6, 120], [7.5, -31, 300],
	[18, -57, 430], [35, -55, 330], [0, -47, 330], [-8, -45, 240], [56, 0, 180], [56, -18, 180], [56, 18, 160], [57, 34, 130],
	[2, -4, 150], [-1, 86, 170], [13, 86, 190]
];
const RAYS: [number, number, number, number][] = [
	[-43.3, -11.4, 90, 0.85], [9.6, -20, 80, 0.6], [8.1, -38, 50, 0.55], [23.7, -47.4, 45, 0.9], [16, 47, 30, 0.6], [-8.9, 61, 60, 0.4]
];

export interface DiscBody {
	name: string;
	body: A.Body;
	/** Topocentric J2000 vector in AU. */
	vec: V3;
	illum: number;
}

function phaseShade(ctx: CanvasRenderingContext2D, x: number, y: number, r: number, k: number, ang: number, style: string) {
	// Unlit side: the half facing away from the Sun, trimmed or extended by the terminator ellipse
	const tx = (2 * k - 1) * r;
	ctx.save();
	ctx.translate(x, y);
	ctx.rotate(ang);
	ctx.fillStyle = style;
	ctx.beginPath();
	ctx.arc(0, 0, r + 0.6, Math.PI / 2, (3 * Math.PI) / 2, false);
	ctx.ellipse(0, 0, Math.abs(tx), r + 0.6, 0, -Math.PI / 2, Math.PI / 2, tx > 0);
	ctx.fill();
	ctx.restore();
}

export function sunAngle(project: Project, b: DiscBody, sun: V3): number {
	return screenAngle(project, b.vec, [sun[0] - b.vec[0], sun[1] - b.vec[1], sun[2] - b.vec[2]]);
}

export function drawMoonDisc(ctx: CanvasRenderingContext2D, project: Project, b: DiscBody, sun: V3, t: A.AstroTime, r: number, night: boolean) {
	const c = project(b.vec);
	const x = c.x,
		y = c.y;
	ctx.save();
	ctx.beginPath();
	ctx.arc(x, y, r, 0, Math.PI * 2);
	ctx.clip();
	const g = ctx.createRadialGradient(x, y, r * 0.2, x, y, r);
	g.addColorStop(0, '#f0ede2');
	g.addColorStop(1, '#d6d1c3');
	ctx.fillStyle = g;
	ctx.fillRect(x - r, y - r, r * 2, r * 2);

	// Moon-fixed axes: pole from the rotation model, prime meridian from its spin angle.
	const ax = A.RotationAxis(A.Body.Moon, t);
	const pole: V3 = [ax.north.x, ax.north.y, ax.north.z];
	const node = norm(cross([0, 0, 1], pole)); // ascending node of the lunar equator on the J2000 equator
	const perp = cross(pole, node);
	const W = ax.spin * D;
	const px: V3 = [0, 1, 2].map((i) => node[i] * Math.cos(W) + perp[i] * Math.sin(W)) as V3;
	const py = cross(pole, px);
	const los = norm(b.vec);
	const RM = 1737.4 / AU_KM;
	const spot = (lat: number, lon: number, km: number, style: string) => {
		const cl = Math.cos(lat * D);
		const n: V3 = [0, 1, 2].map((i) => cl * Math.cos(lon * D) * px[i] + cl * Math.sin(lon * D) * py[i] + Math.sin(lat * D) * pole[i]) as V3;
		const facing = -dot(n, los);
		if (facing <= 0.02) return;
		const p = project([b.vec[0] + n[0] * RM, b.vec[1] + n[1] * RM, b.vec[2] + n[2] * RM]);
		const s = (km / 1737.4) * r;
		const out = Math.atan2(p.y - y, p.x - x);
		ctx.save();
		ctx.translate(p.x, p.y);
		ctx.rotate(out);
		ctx.scale(Math.max(0.08, facing), 1);
		const gr = ctx.createRadialGradient(0, 0, s * 0.55, 0, 0, s);
		gr.addColorStop(0, style);
		gr.addColorStop(1, style.replace(/[\d.]+\)$/, '0)'));
		ctx.fillStyle = gr;
		ctx.beginPath();
		ctx.arc(0, 0, s, 0, Math.PI * 2);
		ctx.fill();
		ctx.restore();
	};
	for (const [la, lo, km] of SEAS) spot(la, lo, km * 1.08, 'rgba(118,116,116,0.62)');
	for (const [la, lo, km, a] of RAYS) {
		spot(la, lo, km * 3.2, `rgba(255,253,244,${a * 0.35})`);
		spot(la, lo, km * 0.8, `rgba(255,255,250,${a})`);
	}
	ctx.restore();
	phaseShade(ctx, x, y, r, b.illum, sunAngle(project, b, sun), night ? 'rgba(9,12,22,0.965)' : 'rgba(120,160,210,0.8)');
}

const BELTS: [number, number, string][] = [
	// from, to (fraction of polar radius, north negative), colour
	[-1, -0.62, 'rgba(150,130,110,0.45)'], [-0.42, -0.34, 'rgba(170,125,90,0.4)'], [-0.28, -0.1, 'rgba(158,96,62,0.72)'],
	[0.1, 0.3, 'rgba(165,102,70,0.68)'], [0.46, 0.53, 'rgba(160,125,98,0.4)'], [0.66, 1, 'rgba(145,130,115,0.45)']
];

export function drawPlanetDisc(ctx: CanvasRenderingContext2D, project: Project, b: DiscBody, sun: V3, t: A.AstroTime, r: number, colour: string) {
	const c = project(b.vec);
	const x = c.x,
		y = c.y;
	const los = norm(b.vec);
	const lightTime = Math.hypot(...b.vec) / A.C_AUDAY;
	const ax = A.RotationAxis(b.body, t.AddDays(-lightTime));
	const pole: V3 = [ax.north.x, ax.north.y, ax.north.z];
	// canvas "up" turned to the planet's north pole
	const rot = screenAngle(project, b.vec, pole) + Math.PI / 2;
	const tilt = -dot(pole, los); // sine of the sub-Earth latitude: > 0 when the north side faces us
	const flat = b.name === 'Jupiter' ? 0.935 : b.name === 'Saturn' ? 0.902 : 1;

	const ring = (front: boolean) => {
		const s = Math.max(0.008, Math.abs(tilt));
		const near = tilt > 0 ? 1 : -1; // the near half lies on the side away from the pole that faces us
		ctx.save();
		ctx.beginPath();
		const half = front ? near : -near;
		ctx.rect(-r * 3, half > 0 ? 0 : -r * 3, r * 6, r * 3);
		ctx.clip();
		for (const [inner, outer, style] of [
			[1.24, 1.52, 'rgba(150,135,110,0.35)'],
			[1.53, 1.95, 'rgba(236,216,170,0.95)'],
			[2.03, 2.27, 'rgba(205,186,146,0.85)']
		] as const) {
			ctx.fillStyle = style;
			ctx.beginPath();
			ctx.ellipse(0, 0, r * outer, Math.max(0.5, r * outer * s), 0, 0, Math.PI * 2);
			ctx.ellipse(0, 0, r * inner, r * inner * s, 0, 0, Math.PI * 2, true);
			ctx.fill('evenodd');
		}
		ctx.restore();
	};

	ctx.save();
	ctx.translate(x, y);
	ctx.rotate(rot);
	if (b.name === 'Saturn') ring(false);
	ctx.save();
	ctx.beginPath();
	ctx.ellipse(0, 0, r, r * flat, 0, 0, Math.PI * 2);
	ctx.clip();
	ctx.fillStyle = colour;
	ctx.fillRect(-r, -r, r * 2, r * 2);
	if (b.name === 'Jupiter')
		for (const [a, z, style] of BELTS) {
			ctx.fillStyle = style;
			ctx.fillRect(-r, a * r * flat, r * 2, (z - a) * r * flat);
		}
	if (b.name === 'Saturn') {
		ctx.fillStyle = 'rgba(190,150,90,0.35)';
		ctx.fillRect(-r, (tilt > 0 ? -0.5 : 0.25) * r, r * 2, r * 0.25);
	}
	if (b.name === 'Mars') {
		ctx.fillStyle = 'rgba(255,250,245,0.8)';
		ctx.beginPath();
		ctx.ellipse(0, (tilt > 0 ? -1 : 1) * r * 0.95, r * 0.38, r * 0.14, 0, 0, Math.PI * 2);
		ctx.fill();
	}
	// limb darkening
	const g = ctx.createRadialGradient(0, 0, r * 0.5, 0, 0, r);
	g.addColorStop(0, 'rgba(0,0,0,0)');
	g.addColorStop(1, 'rgba(0,0,0,0.42)');
	ctx.fillStyle = g;
	ctx.fillRect(-r, -r, r * 2, r * 2);
	ctx.restore();
	if (b.name === 'Saturn') ring(true);
	ctx.restore();
	if (b.illum < 0.985) phaseShade(ctx, x, y, r, b.illum, sunAngle(project, b, sun), 'rgba(5,8,18,0.94)');
}

export interface MoonSpot {
	name: string;
	x: number;
	y: number;
	r: number;
	/** 'front' of the disc (in transit) or clear of it; moons behind the planet are left out. */
	transit: boolean;
	/** Separation from the planet's centre in planet radii, + to celestial east. */
	east: number;
}

/** Io, Europa, Ganymede and Callisto as seen now, allowing for light travel time. */
export function galilean(project: Project, b: DiscBody, t: A.AstroTime, discR: number): MoonSpot[] {
	const jm = A.JupiterMoons(t.AddDays(-Math.hypot(...b.vec) / A.C_AUDAY));
	const c = project(b.vec);
	const cx = c.x,
		cy = c.y;
	const los = norm(b.vec);
	const east = norm(cross([0, 0, 1], los));
	const out: MoonSpot[] = [];
	for (const [name, s, km] of [
		['Io', jm.io, 1821.6],
		['Europa', jm.europa, 1560.8],
		['Ganymede', jm.ganymede, 2631.2],
		['Callisto', jm.callisto, 2410.3]
	] as const) {
		const off: V3 = [s.x, s.y, s.z];
		const p = project([b.vec[0] + off[0], b.vec[1] + off[1], b.vec[2] + off[2]]);
		const inside = Math.hypot(p.x - cx, p.y - cy) < discR;
		const behind = dot(off, los) > 0;
		if (inside && behind) continue;
		out.push({ name, x: p.x, y: p.y, r: (km / 69911) * discR, transit: inside, east: (dot(off, east) * AU_KM) / 71492 });
	}
	return out;
}
