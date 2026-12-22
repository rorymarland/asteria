// Shared app state: preferences, locations and the simulated clock.

export type Theme = 'light' | 'dark' | 'red';

export interface Place {
	id: string;
	name: string;
	lat: number;
	lon: number;
	elevation: number;
	bortle?: number | null;
	notes?: string | null;
	home?: boolean;
}

export interface Layers {
	constellations: boolean;
	constellationNames: boolean;
	starNames: boolean;
	milkyWay: boolean;
	dso: boolean;
	planets: boolean;
	satellites: boolean;
	satLabels: boolean;
	grid: boolean;
	equatorial: boolean;
	ecliptic: boolean;
	horizon: boolean;
	atmosphere: boolean;
	radiants: boolean;
	terrain: boolean;
	landmarks: boolean;
	bearings: boolean;
	seeThrough: boolean;
	paths: boolean;
	comets: boolean;
}

export interface Scope {
	kind: 'binoculars' | 'telescope';
	/** Binocular power, or the telescope's focal length in mm. */
	power: number;
	aperture: number;
	eyepiece: number;
	/** Apparent field of the eyepiece, degrees. */
	afov: number;
	flip: 'none' | 'mirror' | 'rotate';
}

export interface Prefs {
	theme: Theme;
	placeId: string;
	layers: Layers;
	satGroups: string[];
	magBoost: number;
	refraction: boolean;
	nightBrightness: number;
	lastDayTheme: 'light' | 'dark';
	scope: Scope;
}

const DEFAULT: Prefs = {
	theme: 'light',
	placeId: 'home',
	layers: {
		constellations: true,
		constellationNames: true,
		starNames: true,
		milkyWay: true,
		dso: true,
		planets: true,
		satellites: true,
		satLabels: true,
		grid: false,
		equatorial: false,
		ecliptic: true,
		horizon: true,
		atmosphere: true,
		radiants: true,
		terrain: true,
		landmarks: true,
		bearings: true,
		seeThrough: false,
		paths: true,
		comets: true
	},
	satGroups: ['stations', 'visual'],
	magBoost: 0,
	refraction: true,
	nightBrightness: 0.7,
	lastDayTheme: 'light',
	scope: { kind: 'binoculars', power: 10, aperture: 50, eyepiece: 25, afov: 65, flip: 'none' }
};

function load(): Prefs {
	try {
		const raw = JSON.parse(localStorage.getItem('asteria:prefs') || '{}');
		return { ...DEFAULT, ...raw, layers: { ...DEFAULT.layers, ...(raw.layers || {}) }, scope: { ...DEFAULT.scope, ...(raw.scope || {}) } };
	} catch {
		return structuredClone(DEFAULT);
	}
}

export const prefs: Prefs = $state(load());

export function savePrefs() {
	try {
		localStorage.setItem('asteria:prefs', JSON.stringify($state.snapshot(prefs)));
	} catch {
		/* storage unavailable: preferences live for this visit only */
	}
	applyTheme();
}

export function applyTheme() {
	const root = document.documentElement;
	root.dataset.theme = prefs.theme;
	root.style.setProperty('--nvk', String(prefs.nightBrightness));
	const meta = document.querySelector('meta[name="theme-color"]');
	meta?.setAttribute('content', prefs.theme === 'light' ? '#EEF1F6' : prefs.theme === 'red' ? '#000000' : '#070B18');
}

export function toggleNightVision() {
	if (prefs.theme === 'red') prefs.theme = prefs.lastDayTheme || 'light';
	else {
		prefs.lastDayTheme = prefs.theme;
		prefs.theme = 'red';
	}
	savePrefs();
}

export interface AppConfig {
	version: string;
	home: Place;
	timezone: string;
	nasa_key: boolean;
	open_meteo: boolean;
	satellite_groups: { id: string; label: string }[];
	all_satellite_groups: Record<string, string>;
}

export const app = $state({
	config: null as AppConfig | null,
	places: [] as Place[]
});

export function currentPlace(): Place {
	return (
		app.places.find((p) => p.id === prefs.placeId) ||
		app.places[0] ||
		app.config?.home || { id: 'home', name: 'Home', lat: 55.9533, lon: -3.1883, elevation: 50 }
	);
}

export function tz(): string {
	return app.config?.timezone || 'Europe/London';
}

// Simulated time. `offset` is ms ahead of the real clock; `rate` multiplies elapsed real time.
export const clock = $state({
	live: true,
	anchorReal: Date.now(),
	anchorSim: Date.now(),
	rate: 1,
	now: Date.now()
});

export function simNow(): number {
	if (clock.live) return Date.now();
	return clock.anchorSim + (Date.now() - clock.anchorReal) * clock.rate;
}

export function setSim(t: number, rate = clock.rate) {
	clock.live = false;
	clock.anchorReal = Date.now();
	clock.anchorSim = t;
	clock.rate = rate;
	clock.now = t;
}

export function goLive() {
	clock.live = true;
	clock.rate = 1;
	clock.now = Date.now();
}

export function setRate(rate: number) {
	setSim(simNow(), rate);
}
