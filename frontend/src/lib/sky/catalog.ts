// Loads the star, constellation, deep-sky and Milky Way catalogues served from /data.

export interface StarName {
	n: string;
	b: string;
	f: string;
	c: string;
}
export interface Constellation {
	id: string;
	name: string;
	gen: string;
	rank: number;
	ra: number;
	dec: number;
	lines: [number, number][][];
}
export interface Dso {
	id: string;
	name: string;
	desig: string;
	type: string;
	mag: number | string | null;
	dim: string;
	ra: number;
	dec: number;
}

export interface Catalog {
	// Packed star data: unit vectors (EQJ) and properties, sorted by magnitude
	starVec: Float32Array;
	starMag: Float32Array;
	starBV: Float32Array;
	starHip: Int32Array;
	starRa: Float32Array;
	starDec: Float32Array;
	names: Record<string, StarName>;
	constellations: Constellation[];
	dsos: Dso[];
	milkyWay: [number, number][][][];
}

let promise: Promise<Catalog> | null = null;
let deepPromise: Promise<Catalog> | null = null;
const listeners = new Set<() => void>();

export const D2R = Math.PI / 180;

export function radecToVec(raDeg: number, decDeg: number): [number, number, number] {
	const ra = raDeg * D2R;
	const dec = decDeg * D2R;
	const c = Math.cos(dec);
	return [c * Math.cos(ra), c * Math.sin(ra), Math.sin(dec)];
}

const get = (f: string) => fetch(`/data/${f}`).then((r) => r.json());

function packStars(cat: Catalog | null, stars: [number, number, number, number, number][]) {
	const old = cat ? cat.starMag.length : 0;
	const n = old + stars.length;
	const starVec = new Float32Array(n * 3);
	const starMag = new Float32Array(n);
	const starBV = new Float32Array(n);
	const starHip = new Int32Array(n);
	const starRa = new Float32Array(n);
	const starDec = new Float32Array(n);
	if (cat) {
		starVec.set(cat.starVec);
		starMag.set(cat.starMag);
		starBV.set(cat.starBV);
		starHip.set(cat.starHip);
		starRa.set(cat.starRa);
		starDec.set(cat.starDec);
	}
	for (let k = 0; k < stars.length; k++) {
		const i = old + k;
		const [ra, dec, mag, bv, hip] = stars[k];
		const v = radecToVec(ra, dec);
		starVec[i * 3] = v[0];
		starVec[i * 3 + 1] = v[1];
		starVec[i * 3 + 2] = v[2];
		starMag[i] = mag;
		starBV[i] = bv;
		starHip[i] = hip;
		starRa[i] = ra;
		starDec[i] = dec;
	}
	return { starVec, starMag, starBV, starHip, starRa, starDec };
}

/**
 * Resolves as soon as the naked-eye sky is ready (~400 KB). Deep-sky objects and the
 * 36,000 fainter stars stream in afterwards; `onUpdate` fires when they land.
 */
export function loadCatalog(onUpdate?: () => void): Promise<Catalog> {
	if (onUpdate) listeners.add(onUpdate);
	if (promise) return promise;
	promise = (async () => {
		const [stars, names, constellations, milkyWay] = await Promise.all([
			get('stars-bright.json'),
			get('starnames.json'),
			get('constellations.json'),
			get('milkyway.json')
		]);
		const cat: Catalog = { ...packStars(null, stars), names, constellations, milkyWay, dsos: [] };
		deepPromise = (async () => {
			const [dsos, deep] = await Promise.all([get('dsos.json'), get('stars-deep.json')]);
			cat.dsos = dsos;
			listeners.forEach((f) => f());
			// let the first frames breathe before packing 36k stars
			await new Promise((r) => setTimeout(r, 50));
			Object.assign(cat, packStars(cat, deep));
			listeners.forEach((f) => f());
			return cat;
		})();
		return cat;
	})();
	return promise;
}

/** Resolves when every catalogue, including faint stars and deep-sky objects, is loaded. */
export async function loadFullCatalog(): Promise<Catalog> {
	await loadCatalog();
	return deepPromise!;
}

export function offCatalog(f: () => void) {
	listeners.delete(f);
}

export function starLabel(n: StarName | undefined, hip: number): string {
	if (!n) return `HIP ${hip}`;
	if (n.n) return n.n;
	if (n.b) return `${n.b} ${n.c}`;
	if (n.f) return `${n.f} ${n.c}`;
	return `HIP ${hip}`;
}

export const DSO_TYPES: Record<string, string> = {
	gg: 'Galaxy group',
	g: 'Galaxy',
	s: 'Spiral galaxy',
	s0: 'Lenticular galaxy',
	sd: 'Dwarf spheroidal galaxy',
	e: 'Elliptical galaxy',
	i: 'Irregular galaxy',
	oc: 'Open cluster',
	gc: 'Globular cluster',
	en: 'Emission nebula',
	bn: 'Bright nebula',
	sfr: 'Star-forming region',
	rn: 'Reflection nebula',
	pn: 'Planetary nebula',
	snr: 'Supernova remnant',
	dn: 'Dark nebula',
	pos: 'Asterism',
	ds: 'Double star',
	ast: 'Asterism'
};
