<script lang="ts">
	import { onDestroy, onMount, untrack } from 'svelte';
	import { page } from '$app/state';
	import * as A from 'astronomy-engine';
	import { SkyRenderer, type Picked, type SatState, type Radiant } from '$lib/sky/engine';
	import { loadCatalog, loadFullCatalog, offCatalog, starLabel, DSO_TYPES, type Catalog } from '$lib/sky/catalog';
	import { prefs, savePrefs, clock, simNow, currentPlace, app, setSim, goLive, toggleNightVision } from '$lib/state.svelte';
	import { api } from '$lib/api';
	import { hm, dayLong, compass, raStr, decStr, km } from '$lib/format';
	import Eyepiece from '$lib/components/Eyepiece.svelte';
	import { loadComets, cometStore, type CometRow } from '$lib/sky/comets';
	import { buildTour, type Stop } from '$lib/sky/tour';
	import { SkyMusic } from '$lib/sky/music';
	import { Pointer } from '$lib/sky/orient';
	import Timeline from '$lib/components/Timeline.svelte';
	import { send } from '$lib/api';
	import { onList, toggleList, loadObserving, horizonAt, forgetHorizon, BODY } from '$lib/observing.svelte';

	let canvas: HTMLCanvasElement | undefined = $state();
	let wrap: HTMLDivElement | undefined = $state();
	let sky: SkyRenderer | null = null;
	let cat: Catalog | null = $state.raw(null);
	let catVersion = $state(0);
	let now = $state(Date.now());
	let selected: Picked | null = $state(null);
	let follow = $state(false);
	let panel: 'object' | 'layers' | 'find' = $state('layers');
	let panelOpen = $state(typeof window === 'undefined' || window.innerWidth > 900);
	let query = $state('');
	let satMeta: { name: string; norad: number; group: string }[] = [];
	let sats: SatState[] = $state([]);
	let satVersion = 0;
	let satStatus = $state('');
	let gyro = $state(false);
	let sunAlt = $state(0);
	let limMag = $state(0);
	let fovDeg = $state(100);
	let showers: { code: string; name: string; ra: number; dec: number; zhr: number; lambda: number; width: number }[] = [];
	let raf = 0;
	let dirty = true;
	let worker: Worker | null = null;
	let lastProp = 0;
	let pending = false;
	let pendingSat: number | null = null;
	let pendingFov: number | undefined;

	const LAYERS: [keyof typeof prefs.layers, string][] = [
		['atmosphere', 'Daylight and twilight'],
		['horizon', 'Ground and compass points'],
		['terrain', 'Real skyline (hills, 50 km)'],
		['landmarks', 'Landmarks on the skyline'],
		['bearings', 'Bearing ticks every 10°'],
		['seeThrough', 'See through the ground'],
		['paths', "Tonight's paths (Moon and planets)"],
		['constellations', 'Constellation lines'],
		['constellationNames', 'Constellation names'],
		['starNames', 'Star names'],
		['milkyWay', 'Milky Way'],
		['dso', 'Deep-sky objects'],
		['planets', 'Sun, Moon and planets'],
		['comets', 'Comets'],
		['satellites', 'Satellites'],
		['satLabels', 'Satellite names'],
		['radiants', 'Meteor radiants'],
		['ecliptic', 'Ecliptic'],
		['grid', 'Altitude/azimuth grid'],
		['equatorial', 'Equatorial grid']
	];

	function place() {
		return currentPlace();
	}

	function sync() {
		if (!sky) return;
		const p = place();
		sky.obs = { lat: p.lat, lon: p.lon, elevation: p.elevation ?? 0, bortle: p.bortle ?? 5 };
		sky.layers = prefs.layers;
		sky.refractionOn = prefs.refraction;
		sky.magBoost = prefs.magBoost;
		sky.nightVision = prefs.theme === 'red' ? prefs.nightBrightness : 0;
		pathsFor = 0; // the paths depend on where you are, not just the time
		dirty = true;
	}

	function activeRadiants(t: number): Radiant[] {
		if (!showers.length) return [];
		const lam = (A.EclipticLongitude(A.Body.Earth, new Date(t)) + 180) % 360;
		return showers
			.map((s) => ({ s, d: ((lam - s.lambda + 540) % 360) - 180 }))
			.filter(({ s, d }) => Math.abs(d) <= s.width)
			.map(({ s, d }) => ({ code: s.code, name: s.name, ra: s.ra, dec: s.dec, zhr: s.zhr, days_from_peak: d / 0.9856 }));
	}

	function propagate(t: number, force = false) {
		if (!worker || !satMeta.length || pending) return;
		const real = performance.now();
		if (!force && real - lastProp < (clock.live || clock.rate === 1 ? 900 : 80)) return;
		lastProp = real;
		pending = true;
		const p = place();
		const sv = A.GeoVector(A.Body.Sun, new Date(t), true);
		const len = Math.hypot(sv.x, sv.y, sv.z);
		worker.postMessage({
			type: 'propagate',
			time: t,
			lat: p.lat,
			lon: p.lon,
			elev: p.elevation ?? 0,
			sun: [sv.x / len, sv.y / len, sv.z / len],
			track: selected?.kind === 'sat' ? Number(selected.id) : undefined
		});
	}

	let skylineInfo = $state('');
	let obstructions: number[] | null = $state.raw(null);

	// ------------------------------------------------------------ obstruction editor
	let editing = $state(false);
	let brush: 'raise' | 'erase' = $state('raise');
	let editBuffer: number[] = [];
	let editMsg = $state('');

	function startEdit() {
		editing = true;
		editBuffer = obstructions ? [...obstructions] : new Array(720).fill(0);
		if (sky) {
			sky.obstructions = editBuffer;
			// look at the horizon so there is something to paint on
			if (sky.view.alt > 30) sky.view.alt = 8;
			sky.view.fov = Math.min(Math.max(sky.view.fov, 60), 110);
		}
		prefs.layers.horizon = true;
		select(null);
		panelOpen = false;
		dirty = true;
	}

	function paintAt(clientX: number, clientY: number) {
		if (!sky) return;
		const r = canvas!.getBoundingClientRect();
		const { alt, az } = sky.unproject(clientX - r.left, clientY - r.top);
		const width = Math.max(0.5, sky.view.fov / 70); // degrees either side
		const c = Math.round(az / 0.5);
		const span = Math.round(width / 0.5);
		for (let k = -span; k <= span; k++) {
			const i = (((c + k) % 720) + 720) % 720;
			editBuffer[i] = brush === 'raise' ? Math.max(0, Math.min(80, alt)) : 0;
		}
		sky.obstructions = editBuffer;
		dirty = true;
	}

	async function saveEdit() {
		const p = place();
		try {
			const r = await send(`/api/obstructions?lat=${p.lat}&lon=${p.lon}`, 'PUT', { alt: editBuffer });
			obstructions = r.alt;
			editMsg = '';
			forgetHorizon();
		} catch (e) {
			editMsg = `Couldn't save: ${e}`;
			return;
		}
		editing = false;
		if (sky) sky.obstructions = obstructions;
		dirty = true;
	}

	function cancelEdit() {
		editing = false;
		if (sky) sky.obstructions = obstructions;
		dirty = true;
	}

	function clearEdit() {
		editBuffer = new Array(720).fill(0);
		if (sky) sky.obstructions = editBuffer;
		dirty = true;
	}

	const profile = $derived.by(() => {
		const t = skylineAlt;
		const o = obstructions;
		if (!t && !o) return null;
		return Array.from({ length: 720 }, (_, i) => Math.max(t?.[i] ?? 0, o?.[i] ?? 0));
	});
	let skylineAlt: number[] | null = $state.raw(null);

	// ------------------------------------------------------------ tonight's paths
	const PATH_COLOURS: Record<string, string> = {
		Moon: '#e9e6dc',
		Venus: '#fff4d0',
		Mars: '#ff9a6a',
		Jupiter: '#f6e0bc',
		Saturn: '#f2da92',
		Mercury: '#cfc6b8'
	};
	let pathsFor = 0;
	let pathsSel = '';

	function hourLabel(t: number) {
		return hm(t).slice(0, 2) + 'h';
	}

	function trace(item: { id: string; ra?: number; dec?: number }, start: number, end: number) {
		const p = place();
		const o = new A.Observer(p.lat, p.lon, p.elevation ?? 0);
		const body = BODY[item.id];
		if (!body) A.DefineStar(A.Body.Star3, item.ra! / 15, item.dec!, 1000);
		const b = body ?? A.Body.Star3;
		const pts: { alt: number; az: number; label?: string }[] = [];
		for (let t = start; t <= end; t += 600_000) {
			const at = A.MakeTime(new Date(t));
			const e = A.Equator(b, at, o, true, true);
			const h = A.Horizon(at, o, e.ra, e.dec, undefined);
			const onHour = Math.abs((t % 3600_000) - 0) < 1 || t % 3600_000 === 0;
			pts.push({ alt: h.altitude, az: h.azimuth, label: onHour ? hourLabel(t) : undefined });
		}
		return pts;
	}

	function computePaths(t: number) {
		if (!sky) return;
		const selKey = selected ? `${selected.kind}:${selected.id}` : '';
		const bucket = Math.floor(t / 1800_000);
		if (bucket === pathsFor && selKey === pathsSel) return;
		pathsFor = bucket;
		pathsSel = selKey;
		// From 2 hours before to 10 hours after the current (simulated) time, on the hour grid
		const start = Math.floor((t - 2 * 3600_000) / 600_000) * 600_000;
		const end = start + 12 * 3600_000;
		const out: import('$lib/sky/engine').SkyPath[] = [];
		if (prefs.layers.paths) {
			for (const name of ['Moon', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Mercury']) {
				if (selected && selected.id === name.toLowerCase()) continue;
				const pts = trace({ id: name.toLowerCase() }, start, end);
				if (pts.some((x) => x.alt > 5)) out.push({ name, colour: PATH_COLOURS[name], pts });
			}
		}
		if (selected && ['star', 'dso', 'planet', 'moon', 'sun', 'comet'].includes(selected.kind) && (BODY[selected.id] || selected.ra !== undefined)) {
			out.push({ name: selected.name, colour: '#e3a43a', selected: true, pts: trace({ id: selected.id, ra: selected.ra, dec: selected.dec }, start, end) });
		}
		sky.paths = out;
	}

	// When does the selected object clear the local horizon next?
	function clearInfo(p: Picked): string | null {
		if (!profile || !['star', 'dso', 'planet', 'moon', 'sun', 'comet'].includes(p.kind)) return null;
		const pl = place();
		const o = new A.Observer(pl.lat, pl.lon, pl.elevation ?? 0);
		const body = BODY[p.id];
		if (!body) {
			if (p.ra === undefined || p.dec === undefined) return null;
			A.DefineStar(A.Body.Star4, p.ra / 15, p.dec, 1000);
		}
		const b = body ?? A.Body.Star4;
		const isClear = (t: number) => {
			const at = A.MakeTime(new Date(t));
			const e = A.Equator(b, at, o, true, true);
			const h = A.Horizon(at, o, e.ra, e.dec, 'normal');
			return h.altitude > horizonAt(profile, h.azimuth) + 0.5;
		};
		const clearNow = isClear(now);
		for (let k = 1; k <= 288; k++) {
			const t = now + k * 300_000;
			if (isClear(t) !== clearNow) return clearNow ? `Clear now, hidden from ${hm(t)}` : `Hidden now, clears at ${hm(t)}`;
		}
		return clearNow ? 'Clear of your horizon for the next 24 h' : 'Hidden by your horizon for the next 24 h';
	}
	let skylineKey = '';
	async function loadSkyline() {
		const p = place();
		const key = `${p.lat},${p.lon},${p.elevation}`;
		if (key === skylineKey) return;
		skylineKey = key;
		skylineInfo = 'Working out your skyline…';
		api('/api/obstructions', { lat: p.lat, lon: p.lon })
			.then((o) => {
				obstructions = o.alt;
				if (sky) sky.obstructions = o.alt;
				dirty = true;
			})
			.catch(() => {});
		try {
			const r = await api('/api/horizon', {}, true);
			if (r.data) {
				if (sky) sky.skyline = r.data;
				skylineAlt = r.data.alt;
				const top = r.data.max_alt;
				skylineInfo = `Skyline from elevation data within ${r.data.radius_km} km: highest point ${top.toFixed(1)}°, ${r.data.landmarks.length} landmarks.`;
			} else {
				if (sky) sky.skyline = null;
				skylineInfo = 'Skyline unavailable: elevation data could not be fetched.';
			}
		} catch {
			skylineInfo = 'Skyline unavailable.';
			skylineKey = '';
		}
		dirty = true;
	}

	async function loadSats() {
		if (!prefs.layers.satellites) return;
		try {
			const r = await api('/api/satellites/tle', { groups: prefs.satGroups.join(',') });
			satMeta = r.satellites.map((s: any) => ({ name: s.name, norad: s.norad, group: s.group }));
			worker?.postMessage({ type: 'load', sats: r.satellites, version: ++satVersion });
			pending = false;
			const errors = Object.values(r.groups as Record<string, any>).filter((g) => g.error && !g.count);
			satStatus = satMeta.length
				? `${satMeta.length.toLocaleString('en-GB')} satellites tracked`
				: errors.length
					? 'Satellite data unavailable: CelesTrak could not be reached'
					: '';
			propagate(simNow(), true);
		} catch {
			satStatus = 'Satellite data unavailable';
		}
	}

	function loop() {
		raf = requestAnimationFrame(loop);
		if (music) sweep();
		const t = simNow();
		const moving = !clock.live && clock.rate !== 0 && clock.rate !== undefined;
		const tick = Math.abs(t - now) >= (clock.live ? 1000 : 16);
		if (tick) {
			now = t;
			dirty = true;
			propagate(t);
		}
		if (follow && selected && sky) {
			const loc = sky.locate(selected);
			if (loc) {
				sky.view.az = loc.az;
				sky.view.alt = Math.max(-10, Math.min(90, loc.alt));
			}
		}
		if (dirty && sky) {
			sky.time = new Date(now);
			sky.selected = selected;
			sky.radiants = prefs.layers.radiants ? activeRadiants(now) : [];
			computePaths(now);
			sky.render();
			sunAlt = sky.sunAlt;
			limMag = sky.limitingMag();
			fovDeg = sky.view.fov;
			if (selected) refreshSelected();
			dirty = moving || !!music;
		}
	}

	function refreshSelected() {
		if (!sky || !selected) return;
		const loc = sky.locate(selected);
		const body = ['sun', 'moon', 'planet'].includes(selected.kind) ? sky.bodies.find((b) => b.name.toLowerCase() === selected!.id) : null;
		const stale = body && (selected.extra?.distance_au !== body.dist || selected.mag !== body.mag);
		if (loc && (stale || Math.abs(loc.alt - selected.alt) > 0.01 || Math.abs(loc.az - selected.az) > 0.01)) {
			selected = {
				...selected,
				alt: loc.alt,
				az: loc.az,
				...(body ? { mag: body.mag, ra: body.ra, dec: body.dec, extra: { ...selected.extra, illumination: body.illum, distance_au: body.dist } } : {})
			};
		}
	}

	// ------------------------------------------------------------ comets
	let comets: CometRow[] = $state.raw([]);
	let cometPlace = '';
	async function fetchComets() {
		const p = place();
		const key = `${p.lat},${p.lon}`;
		if (key === cometPlace) return;
		cometPlace = key;
		try {
			comets = await loadComets();
			if (sky) sky.comets = comets;
			if (pendingComet) focusId(pendingComet);
			dirty = true;
		} catch {
			cometPlace = '';
		}
	}
	let pendingComet = '';

	const cometPick = (c: CometRow): Picked => ({ kind: 'comet', id: c.id, name: c.name, alt: 0, az: 0, mag: c.mag, ra: c.ra, dec: c.dec, extra: { delta: c.delta, r: c.r } });

	// ------------------------------------------------------------ eyepiece
	let eyepiece = $state(false);
	const canEyepiece = $derived(['star', 'dso', 'planet', 'moon', 'comet'].includes((selected as Picked | null)?.kind ?? ''));

	// ------------------------------------------------------------ guided tour
	let tour: Stop[] | null = $state.raw(null);
	let tourAt = $state(0);
	let tourMsg = $state('');

	async function startTour() {
		tourMsg = 'Planning tonight…';
		try {
			await loadFullCatalog();
			const { stops } = await buildTour();
			if (!stops.length) {
				tourMsg = 'Nothing suitable clears your horizon in darkness tonight.';
				setTimeout(() => (tourMsg = ''), 5000);
				return;
			}
			tourMsg = '';
			tour = stops;
			goStop(0);
		} catch {
			tourMsg = "Couldn't plan the tour. Check the connection and try again.";
			setTimeout(() => (tourMsg = ''), 5000);
		}
	}

	function goStop(i: number) {
		if (!tour) return;
		tourAt = Math.max(0, Math.min(tour.length - 1, i));
		const st = tour[tourAt];
		// at the real time if the stop is about now, otherwise travel there and let the sky run on
		if (Math.abs(st.time - Date.now()) < 15 * 60_000) goLive();
		else setSim(st.time, 1);
		now = simNow();
		focusId(st.id, st.fov);
		panelOpen = false;
	}

	function endTour() {
		tour = null;
		eyepiece = false;
		select(null);
		goLive();
	}

	// ------------------------------------------------------------ listen
	let music: SkyMusic | null = $state.raw(null);
	let sweepLast = 0;

	function listen() {
		if (music) {
			const m = music;
			music = null;
			m.fade(0, 1.2);
			setTimeout(() => (m.ctx as AudioContext).close(), 1500);
			if (sky) sky.sweepAz = null;
			dirty = true;
			return;
		}
		const ctx = new AudioContext();
		ctx.resume();
		music = new SkyMusic(ctx);
		music.fade(0.9, 4);
		sweepLast = performance.now();
		if (sky) sky.sweepAz = (sky.view.az - sky.view.fov / 2 + 360) % 360;
		api('/api/spaceweather')
			.then((w) => music?.weather(w.solar_wind?.speed ?? null, w.kp?.now ?? null))
			.catch(() => {});
	}

	function sweep() {
		if (!sky?.cat || !music || sky.sweepAz === null) return;
		const real = performance.now();
		const step = Math.min(0.25, (real - sweepLast) / 1000) * 6; // once round the horizon in a minute
		sweepLast = real;
		const from = sky.sweepAz;
		const c = sky.cat;
		const crossed = (az: number) => (az - from + 360) % 360 < step;
		const pan = (az: number) => Math.sin(((az - sky!.view.az) * Math.PI) / 180);
		for (let i = 0; i < c.starMag.length && c.starMag[i] < 3.7; i++) {
			const e = sky.eqjToENU(c.starVec[i * 3], c.starVec[i * 3 + 1], c.starVec[i * 3 + 2]);
			if (e[2] < 0.03) continue;
			const az = ((Math.atan2(e[0], e[1]) * 180) / Math.PI + 360) % 360;
			if (!crossed(az)) continue;
			music.star((Math.asin(e[2]) * 180) / Math.PI, c.starMag[i], c.starBV[i], pan(az));
			sky.pings.push({ ra: c.starRa[i], dec: c.starDec[i], colour: c.starBV[i] > 0.9 ? '#ffc98f' : c.starBV[i] < 0.1 ? '#b9ceff' : '#fff6df', t: real });
		}
		for (const b of sky.bodies) {
			if (b.name === 'Sun' || b.alt < 2 || !crossed(b.az)) continue;
			music.planet(b.name, pan(b.az));
			sky.pings.push({ ra: b.ra, dec: b.dec, colour: '#ffd36b', t: real });
		}
		sky.sweepAz = (from + step) % 360;
		dirty = true;
	}

	// ------------------------------------------------------------ interaction
	const pointers = new Map<number, { x: number; y: number }>();
	let downAt = { x: 0, y: 0, t: 0 };
	let pinchDist = 0;

	function pdown(e: PointerEvent) {
		moveId++;
		canvas!.setPointerCapture(e.pointerId);
		pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
		if (editing && pointers.size === 1) paintAt(e.clientX, e.clientY);
		downAt = { x: e.clientX, y: e.clientY, t: performance.now() };
		if (pointers.size === 2) {
			const [a, b] = [...pointers.values()];
			pinchDist = Math.hypot(a.x - b.x, a.y - b.y);
		}
	}
	function pmove(e: PointerEvent) {
		if (!sky || !pointers.has(e.pointerId)) return;
		const prev = pointers.get(e.pointerId)!;
		pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
		if (pointers.size === 2) {
			const [a, b] = [...pointers.values()];
			const d = Math.hypot(a.x - b.x, a.y - b.y);
			if (pinchDist > 0) zoom(pinchDist / d);
			pinchDist = d;
			return;
		}
		const dx = e.clientX - prev.x;
		const dy = e.clientY - prev.y;
		if (!dx && !dy) return;
		if (editing && !e.shiftKey) {
			paintAt(e.clientX, e.clientY);
			return;
		}
		gyro = false;
		follow = false;
		const k = sky.view.fov / Math.min(sky.w, sky.h);
		sky.view.az = (sky.view.az - dx * k * 1.1 + 360) % 360;
		sky.view.alt = Math.max(-90, Math.min(90, sky.view.alt + dy * k * 1.1));
		dirty = true;
	}
	function pup(e: PointerEvent) {
		pointers.delete(e.pointerId);
		if (pointers.size < 2) pinchDist = 0;
		const moved = Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y);
		if (!editing && moved < 6 && performance.now() - downAt.t < 500 && sky) {
			const r = canvas!.getBoundingClientRect();
			const hit = sky.pick(e.clientX - r.left, e.clientY - r.top);
			select(hit);
		}
	}
	function zoom(f: number) {
		if (!sky) return;
		sky.view.fov = Math.max(0.15, Math.min(200, sky.view.fov * f));
		dirty = true;
	}
	function wheel(e: WheelEvent) {
		e.preventDefault();
		zoom(Math.exp(e.deltaY * 0.0012));
	}
	function keys(e: KeyboardEvent) {
		if (!sky || (e.target as HTMLElement).closest('input, select, textarea')) return;
		const s = sky.view.fov / 20;
		if (e.key === 'ArrowLeft') sky.view.az = (sky.view.az - s + 360) % 360;
		else if (e.key === 'ArrowRight') sky.view.az = (sky.view.az + s) % 360;
		else if (e.key === 'ArrowUp') sky.view.alt = Math.min(90, sky.view.alt + s);
		else if (e.key === 'ArrowDown') sky.view.alt = Math.max(-90, sky.view.alt - s);
		else if (e.key === '+' || e.key === '=') zoom(0.85);
		else if (e.key === '-') zoom(1.18);
		else if (e.key === 'Escape') {
			if (eyepiece) eyepiece = false;
			else select(null);
		}
		else return;
		dirty = true;
	}

	let moveId = 0;

	function select(p: Picked | null) {
		if (!p) eyepiece = false;
		selected = p;
		follow = false;
		if (p) {
			panel = 'object';
			panelOpen = true;
		}
		dirty = true;
		if (p?.kind === 'sat') propagate(simNow(), true);
	}

	function centreOn(p: Picked, fov?: number) {
		if (!sky) return;
		const loc = sky.locate(p);
		if (!loc) return;
		const from = { ...sky.view };
		const to = { az: loc.az, alt: loc.alt, fov: fov ?? Math.min(from.fov, p.kind === 'constellation' ? 50 : 40) };
		// On a phone the tour card covers the lower half, so aim below the target to lift it clear
		if (tour && sky.w < 700) to.alt -= to.fov * 0.36;
		to.alt = Math.max(prefs.layers.seeThrough ? -88 : -14, Math.min(88, to.alt));
		let dAz = ((to.az - from.az + 540) % 360) - 180;
		const t0 = performance.now();
		const turn = ++moveId;
		const ms = fov ? 1300 : 600;
		const anim = () => {
			if (turn !== moveId || !sky) return; // a newer move or a drag has taken over
			const k = Math.min(1, (performance.now() - t0) / ms);
			const e = 1 - Math.pow(1 - k, 3);
			sky!.view.az = (from.az + dAz * e + 360) % 360;
			sky!.view.alt = from.alt + (to.alt - from.alt) * e;
			sky!.view.fov = from.fov + (to.fov - from.fov) * e;
			dirty = true;
			if (k < 1) requestAnimationFrame(anim);
		};
		anim();
	}

	// ------------------------------------------------------------ search
	interface Entry {
		label: string;
		sub: string;
		pick: () => Picked | null;
	}

	const results: Entry[] = $derived.by(() => {
		const q = query.trim().toLowerCase();
		catVersion;
		if (q.length < 2 || !cat || !sky) return [];
		const out: Entry[] = [];
		const s = sky;
		for (const b of ['Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune']) {
			if (b.toLowerCase().includes(q))
				out.push({
					label: b,
					sub: b === 'Sun' ? 'Star' : b === 'Moon' ? 'Moon' : 'Planet',
					pick: () => {
						const body = s.bodies.find((x) => x.name === b)!;
						return { kind: b === 'Sun' ? 'sun' : b === 'Moon' ? 'moon' : 'planet', id: b.toLowerCase(), name: b, alt: body.alt, az: body.az, mag: body.mag, ra: body.ra, dec: body.dec };
					}
				});
		}
		for (const c of comets)
			if (c.name.toLowerCase().includes(q) || (q === 'comet' && out.length < 20))
				out.push({ label: c.name, sub: `Comet, predicted mag ${c.mag.toFixed(1)}`, pick: () => cometPick(c) });
		for (const c of cat.constellations)
			if (c.name.toLowerCase().includes(q) && out.length < 30)
				out.push({ label: c.name, sub: 'Constellation', pick: () => ({ kind: 'constellation', id: c.id, name: c.name, alt: 0, az: 0, ra: c.ra, dec: c.dec }) });
		for (const [hip, n] of Object.entries(cat.names)) {
			if (out.length >= 30) break;
			if (n.n && n.n.toLowerCase().includes(q)) {
				const i = cat.starHip.indexOf(Number(hip));
				if (i < 0) continue;
				out.push({
					label: n.n,
					sub: `Star in ${n.c}, mag ${cat.starMag[i].toFixed(1)}`,
					pick: () => ({ kind: 'star', id: `HIP${hip}`, name: n.n, alt: 0, az: 0, mag: cat!.starMag[i], ra: cat!.starRa[i], dec: cat!.starDec[i], extra: { hip: Number(hip), constellation: n.c, bv: cat!.starBV[i] } })
				});
			}
		}
		for (const d of cat.dsos) {
			if (out.length >= 40) break;
			if (d.id.toLowerCase().replace(' ', '') === q.replace(' ', '') || d.name.toLowerCase().includes(q) || d.id.toLowerCase().startsWith(q))
				out.push({
					label: d.name ? `${d.id} · ${d.name}` : d.id,
					sub: DSO_TYPES[d.type] || 'Deep-sky object',
					pick: () => ({ kind: 'dso', id: d.id, name: d.name ? `${d.id} · ${d.name}` : d.id, alt: 0, az: 0, mag: typeof d.mag === 'number' ? d.mag : null, ra: d.ra, dec: d.dec, extra: { dso: d } })
				});
		}
		for (const m of satMeta) {
			if (out.length >= 50) break;
			if (m.name.toLowerCase().includes(q) || String(m.norad) === q || (q === 'iss' && m.norad === 25544))
				out.push({
					label: m.name,
					sub: `Satellite · NORAD ${m.norad}`,
					pick: () => {
						const st = sats.find((x) => x.norad === m.norad);
						return st ? { kind: 'sat', id: String(m.norad), name: m.name, alt: st.alt, az: st.az, extra: { range: st.range, lit: st.lit, lat: st.lat, lon: st.lon, height: st.height, group: st.group } } : null;
					}
				});
		}
		// Rank: exact name, then prefix, then word start, then anywhere; satellites win ties for short queries
		const rank = (e: Entry) => {
			const l = e.label.toLowerCase();
			const words = l.split(/[^a-z0-9]+/);
			const iss = q === 'iss' && e.sub.includes('25544');
			return iss ? -1 : l === q || words.includes(q) ? 0 : l.startsWith(q) ? 1 : words.some((w) => w.startsWith(q)) ? 2 : 3;
		};
		return out.map((e, i) => ({ e, r: rank(e), i })).sort((a, b) => a.r - b.r || a.i - b.i).map((x) => x.e);
	});

	function choose(e: Entry) {
		const p = e.pick();
		if (!p || !sky) return;
		const loc = sky.locate(p);
		if (loc) {
			p.alt = loc.alt;
			p.az = loc.az;
		}
		select(p);
		centreOn(p);
		query = '';
	}

	// ------------------------------------------------------------ device orientation
	async function toggleGyro() {
		if (gyro) {
			gyro = false;
			return;
		}
		const D = DeviceOrientationEvent as any;
		if (typeof D?.requestPermission === 'function') {
			try {
				if ((await D.requestPermission()) !== 'granted') return;
			} catch {
				return;
			}
		}
		pointer = new Pointer();
		gyro = true;
	}
	let pointer = new Pointer();
	let sawAbsolute = false;
	function orient(e: DeviceOrientationEvent) {
		if (!gyro || !sky) return;
		// Android sends both events: only the "absolute" one knows where north is
		const absolute = e.type === 'deviceorientationabsolute' || (e.absolute && e.alpha !== null);
		if (absolute) sawAbsolute = true;
		else if (sawAbsolute) return;
		const v = pointer.update({ alpha: e.alpha, beta: e.beta, gamma: e.gamma, heading: (e as any).webkitCompassHeading ?? null, absolute });
		if (!v) return;
		sky.view.az = v.az;
		sky.view.alt = v.alt;
		dirty = true;
	}

	// ------------------------------------------------------------ lifecycle
	let ro: ResizeObserver;
	onMount(() => {
		sky = new SkyRenderer(canvas!);
		(window as any).__asteria = { sky };
		sky.layers = prefs.layers;
		sky.comets = cometStore.rows;
		sync();
		ro = new ResizeObserver(() => {
			const r = wrap!.getBoundingClientRect();
			sky!.resize(r.width, r.height);
			if (r.width < 700) sky!.view.fov = Math.min(sky!.view.fov, 90);
			dirty = true;
		});
		ro.observe(wrap!);
		loadCatalog(onCatalog).then((c) => {
			cat = c;
			sky!.cat = c;
			dirty = true;
			const focus = page.url.searchParams.get('focus');
			if (focus) {
				// deep-sky and faint-star targets need the full catalogue
				const needsFull = /^(m\d|ngc|ic|hip)/i.test(focus);
				if (needsFull) loadFullCatalog().then(() => focusId(focus));
				else focusId(focus);
			}
		});
		const sp = page.url.searchParams;
		for (const k of ['az', 'alt', 'fov'] as const) {
			const v = parseFloat(sp.get(k) ?? '');
			if (!isNaN(v)) sky.view[k] = v;
		}
		const tparam = page.url.searchParams.get('t');
		if (tparam && !isNaN(Date.parse(tparam))) setSim(Date.parse(tparam), 0);
		worker = new Worker(new URL('$lib/sky/satworker.ts', import.meta.url), { type: 'module' });
		worker.onmessage = (ev) => {
			pending = false;
			if (ev.data.version !== satVersion) return; // worked out for the previous list
			const d: Float32Array = ev.data.data;
			const list: SatState[] = [];
			for (let i = 0; i < satMeta.length; i++) {
				const o = i * 7;
				if (d[o + 1] < -90) continue;
				list.push({ ...satMeta[i], az: d[o], alt: d[o + 1], range: d[o + 2], lit: d[o + 3] > 0.5, lat: d[o + 4], lon: d[o + 5], height: d[o + 6] });
			}
			sats = list;
			if (pendingSat !== null) {
				const st = list.find((x) => x.norad === pendingSat);
				if (st) {
					pendingSat = null;
					const p: Picked = { kind: 'sat', id: String(st.norad), name: st.name, alt: st.alt, az: st.az, extra: { range: st.range, lit: st.lit, lat: st.lat, lon: st.lon, height: st.height, group: st.group } };
					if (sky) sky.sats = list;
					select(p);
					if (tour) panelOpen = false;
					centreOn(p, pendingFov);
				}
			}
			if (sky) {
				sky.sats = list;
				sky.satTrack = ev.data.track;
			}
			dirty = true;
		};
		loadSats();
		loadObserving();
		api('/api/showers')
			.then((r) => (showers = r.showers))
			.catch(() => {});
		const satTimer = setInterval(loadSats, 3 * 3600_000);
		window.addEventListener('deviceorientation', orient);
		window.addEventListener('deviceorientationabsolute' as 'deviceorientation', orient);
		raf = requestAnimationFrame(loop);
		return () => {
			clearInterval(satTimer);
			window.removeEventListener('deviceorientation', orient);
			window.removeEventListener('deviceorientationabsolute' as 'deviceorientation', orient);
		};
	});

	function onCatalog() {
		catVersion++;
		dirty = true;
	}

	function focusId(id: string, fov?: number) {
		if (!cat || !sky) return;
		if (id.startsWith('comet-')) {
			const c = comets.find((x) => x.id === id);
			if (!c) {
				pendingComet = id;
				return;
			}
			pendingComet = '';
			sky.time = new Date(simNow());
			sky.render();
			const p = cometPick(c);
			select(p);
			centreOn(p, fov);
			if (page.url.searchParams.has('eyepiece')) eyepiece = true;
			return;
		}
		if (id.toLowerCase().startsWith('sat:')) {
			pendingSat = Number(id.slice(4));
			prefs.layers.satellites = true;
			pendingFov = fov;
			propagate(simNow(), true);
			return;
		}
		sky.time = new Date(simNow());
		sky.render();
		const lower = id.toLowerCase();
		const body = sky.bodies.find((b) => b.name.toLowerCase() === lower);
		let p: Picked | null = null;
		if (body) p = { kind: lower === 'sun' ? 'sun' : lower === 'moon' ? 'moon' : 'planet', id: lower, name: body.name, alt: body.alt, az: body.az, mag: body.mag, ra: body.ra, dec: body.dec };
		const d = cat.dsos.find((x) => x.id.toLowerCase() === lower);
		if (d) p = { kind: 'dso', id: d.id, name: d.name ? `${d.id} · ${d.name}` : d.id, alt: 0, az: 0, mag: typeof d.mag === 'number' ? d.mag : null, ra: d.ra, dec: d.dec, extra: { dso: d } };
		const c = cat.constellations.find((x) => x.id.toLowerCase() === lower);
		if (c) p = { kind: 'constellation', id: c.id, name: c.name, alt: 0, az: 0, ra: c.ra, dec: c.dec };
		if (lower.startsWith('hip')) {
			const hip = Number(lower.slice(3));
			const i = cat.starHip.indexOf(hip);
			if (i >= 0) p = { kind: 'star', id: `HIP${hip}`, name: starLabel(cat.names[String(hip)], hip), alt: 0, az: 0, mag: cat.starMag[i], ra: cat.starRa[i], dec: cat.starDec[i], extra: { hip, bv: cat.starBV[i], constellation: cat.names[String(hip)]?.c } };
		}
		if (p) {
			select(p);
			centreOn(p, fov);
			if (page.url.searchParams.has('eyepiece') && !tour) eyepiece = true;
		}
	}

	onDestroy(() => {
		offCatalog(onCatalog);
		cancelAnimationFrame(raf);
		ro?.disconnect();
		worker?.terminate();
		if (music) (music.ctx as AudioContext).close();
		if (tour) goLive();
	});

	$effect(() => {
		// re-sync when preferences or place change
		JSON.stringify(prefs.layers);
		prefs.refraction;
		prefs.magBoost;
		prefs.theme;
		prefs.nightBrightness;
		prefs.placeId;
		app.places.length;
		sync();
		loadSkyline();
		fetchComets();
	});

	let groupsKey = $derived(prefs.satGroups.join(',') + prefs.layers.satellites);
	let lastGroups = '';
	$effect(() => {
		if (groupsKey !== lastGroups) {
			lastGroups = groupsKey;
			loadSats();
		}
	});

	function toggleLayer(k: keyof typeof prefs.layers) {
		prefs.layers[k] = !prefs.layers[k];
		pathsFor = 0;
		savePrefs();
	}

	function toggleGroup(g: string) {
		prefs.satGroups = prefs.satGroups.includes(g) ? prefs.satGroups.filter((x) => x !== g) : [...prefs.satGroups, g];
		savePrefs();
	}

	const skyLabel = $derived(
		sunAlt > -0.833 ? 'Daylight' : sunAlt > -6 ? 'Civil twilight' : sunAlt > -12 ? 'Nautical twilight' : sunAlt > -18 ? 'Astronomical twilight' : 'Full darkness'
	);

	const visibleSats = $derived(sats.filter((s) => s.alt > 0).length);
	const litSats = $derived(sunAlt < -6 ? sats.filter((s) => s.alt > 10 && s.lit).length : 0);

	function rtsFor(p: Picked): { rise: string; set: string; transit: string } | null {
		const bodyMap: Record<string, A.Body> = { sun: A.Body.Sun, moon: A.Body.Moon, mercury: A.Body.Mercury, venus: A.Body.Venus, mars: A.Body.Mars, jupiter: A.Body.Jupiter, saturn: A.Body.Saturn, uranus: A.Body.Uranus, neptune: A.Body.Neptune };
		const pl = place();
		const o = new A.Observer(pl.lat, pl.lon, pl.elevation ?? 0);
		const t = A.MakeTime(new Date(now));
		try {
			if (bodyMap[p.id]) {
				const b = bodyMap[p.id];
				const r = A.SearchRiseSet(b, o, +1, t, 1.2);
				const s = A.SearchRiseSet(b, o, -1, t, 1.2);
				const tr = A.SearchHourAngle(b, o, 0, t);
				return { rise: r ? hm(r.date) : 'Does not rise', set: s ? hm(s.date) : 'Does not set', transit: `${hm(tr.time.date)} at ${tr.hor.altitude.toFixed(0)}°` };
			}
			if (p.ra !== undefined && p.dec !== undefined) {
				const maxAlt = 90 - Math.abs(pl.lat - p.dec);
				const circum = p.dec > 90 - pl.lat;
				const never = p.dec < pl.lat - 90;
				if (circum || never)
					return { rise: circum ? 'Always above the horizon' : 'Never rises here', set: '', transit: `${maxAlt.toFixed(0)}° due ${pl.lat > p.dec ? 'south' : 'north'}` };
				A.DefineStar(A.Body.Star1, p.ra / 15, p.dec, 1000);
				const r = A.SearchRiseSet(A.Body.Star1, o, +1, t, 1.2);
				const s = A.SearchRiseSet(A.Body.Star1, o, -1, t, 1.2);
				const tr = A.SearchHourAngle(A.Body.Star1, o, 0, t);
				return { rise: r ? hm(r.date) : '—', set: s ? hm(s.date) : '—', transit: `${hm(tr.time.date)} at ${tr.hor.altitude.toFixed(0)}°` };
			}
		} catch {
			return null;
		}
		return null;
	}

	function listToggle() {
		const s = selected as Picked | null;
		if (!s) return;
		toggleList({ id: s.id, name: s.name, kind: s.kind, ra: s.ra ?? null, dec: s.dec ?? null });
	}
	// Rise, set and clearance searches are heavy: redo them once a (simulated) minute, not every
	// time the selected object's altitude ticks over
	const infoKey = $derived(selected ? `${(selected as Picked).kind}:${(selected as Picked).id}:${Math.floor(now / 60_000)}:${prefs.placeId}` : '');
	const info = $derived.by(() => (infoKey ? untrack(() => rtsFor(selected!)) : null));
	const clearText = $derived.by(() => {
		profile;
		return infoKey ? untrack(() => clearInfo(selected!)) : null;
	});
	const canList = $derived(['star', 'dso', 'planet', 'moon', 'constellation', 'comet'].includes((selected as Picked | null)?.kind ?? ''));
	const objectHref = $derived.by(() => {
		if (!selected) return null;
		if (['sun', 'moon', 'planet', 'dso', 'star', 'constellation'].includes(selected.kind)) return `/objects/${encodeURIComponent(selected.id)}`;
		if (selected.kind === 'comet') return `/comets#${selected.id}`;
		if (selected.kind === 'sat') return `/satellites?norad=${selected.id}`;
		return null;
	});
</script>

<svelte:window onkeydown={keys} />

<div class="sky" bind:this={wrap}>
	<canvas
		bind:this={canvas}
		onpointerdown={pdown}
		onpointermove={pmove}
		onpointerup={pup}
		onpointercancel={(e) => pointers.delete(e.pointerId)}
		onwheel={wheel}
		ondblclick={() => selected && centreOn(selected)}
		aria-label="Interactive sky view. Drag to look around, scroll or pinch to zoom, tap an object for details."
	></canvas>

	<div class="readout">
		<div class="time">{hm(now)}</div>
		<div class="date">{dayLong(now)}</div>
		<div class="meta">
			<span class="chip" class:star={sunAlt < -18}>{skyLabel}</span>
			<span class="chip">Stars to mag {limMag.toFixed(1)}</span>
			{#if prefs.layers.satellites && sats.length}
				<span class="chip">{visibleSats} satellites above horizon{litSats ? `, ${litSats} sunlit` : ''}</span>
			{/if}
		</div>
		{#if satStatus && !sats.length}<p class="warn">{satStatus}</p>{/if}
		{#if !tour && !editing}
			<div class="play">
				<button onclick={startTour} disabled={tourMsg === 'Planning tonight…'}>{tourMsg || "Tour tonight's sky"}</button>
				<button onclick={listen} class:on={!!music} aria-pressed={!!music} title="Every bright star rings as the line sweeps past it. Use headphones.">{music ? 'Stop listening' : 'Listen to the sky'}</button>
			</div>
		{/if}
	</div>

	<div class="fov">
		<button onclick={() => zoom(0.7)} aria-label="Zoom in">+</button>
		<span>{fovDeg < 10 ? fovDeg.toFixed(1) : Math.round(fovDeg)}</span>
		<button onclick={() => zoom(1.4)} aria-label="Zoom out">−</button>
		<button class="nv" class:on={prefs.theme === 'red'} onclick={toggleNightVision} title="Night vision: red light only (N)" aria-label="Toggle night vision red mode" aria-pressed={prefs.theme === 'red'}>
			<svg viewBox="0 0 24 24" width="16" height="16"><path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12z" fill="none" stroke="currentColor" stroke-width="1.8" /><circle cx="12" cy="12" r="3" fill="var(--nv-dot, #e0412f)" /></svg>
		</button>
		<button class="g" class:on={gyro} onclick={toggleGyro} title="Point your phone at the sky" aria-label="Use device orientation">
			<svg viewBox="0 0 24 24" width="16" height="16"><path d="M12 2l3 7-3-1.5L9 9z" fill="currentColor" /><circle cx="12" cy="14" r="7" fill="none" stroke="currentColor" stroke-width="1.8" /></svg>
		</button>
	</div>

	<aside class="panel-float" class:closed={!panelOpen}>
		<div class="ptabs" role="tablist">
			<button role="tab" aria-selected={panel === 'object'} onclick={() => ((panel = 'object'), (panelOpen = true))}>Object</button>
			<button role="tab" aria-selected={panel === 'find'} onclick={() => ((panel = 'find'), (panelOpen = true))}>Find</button>
			<button role="tab" aria-selected={panel === 'layers'} onclick={() => ((panel = 'layers'), (panelOpen = true))}>Layers</button>
			<button class="collapse" onclick={() => (panelOpen = !panelOpen)} aria-label={panelOpen ? 'Hide panel' : 'Show panel'}>
				{panelOpen ? '›' : '‹'}
			</button>
		</div>
		{#if panelOpen}
			<div class="pbody">
				{#if panel === 'object'}
					{#if selected}
						<div class="obj">
							<p class="kind">
								{selected.kind === 'dso'
									? DSO_TYPES[(selected.extra?.dso as any)?.type] || 'Deep-sky object'
									: selected.kind === 'sat'
										? 'Satellite'
										: selected.kind === 'planet'
											? 'Planet'
											: selected.kind === 'constellation'
												? 'Constellation'
												: selected.kind === 'radiant'
													? 'Meteor shower radiant'
													: selected.kind === 'landmark'
														? `Landmark (${(selected.extra as any)?.kind ?? ''})`
													: selected.kind === 'comet'
														? 'Comet'
													: selected.kind === 'sun'
														? 'Our star'
														: selected.kind === 'moon'
															? 'Natural satellite'
															: 'Star'}
							</p>
							<h2>{selected.name}</h2>
							<dl>
								<dt>Altitude</dt>
								<dd class:below={selected.alt < 0}>{selected.alt.toFixed(1)}°{selected.alt < 0 ? ' (below horizon)' : ''}</dd>
								{#if selected.kind !== 'constellation'}
									<dt>Azimuth</dt>
									<dd>{selected.az.toFixed(1)}° {compass(selected.az)}</dd>
								{/if}
								{#if selected.mag !== undefined && selected.mag !== null}
									<dt>{selected.kind === 'comet' ? 'Predicted magnitude' : 'Magnitude'}</dt>
									<dd>{selected.mag.toFixed(1)}</dd>
								{/if}
								{#if selected.ra !== undefined && selected.dec !== undefined}
									<dt>RA (J2000)</dt>
									<dd>{raStr(selected.ra)}</dd>
									<dt>Dec (J2000)</dt>
									<dd>{decStr(selected.dec)}</dd>
								{/if}
								{#if selected.kind === 'moon' || selected.kind === 'planet'}
									<dt>Illuminated</dt>
									<dd>{(((selected.extra?.illumination as number) ?? 0) * 100).toFixed(0)}%</dd>
									<dt>Distance</dt>
									<dd>{km(((selected.extra?.distance_au as number) ?? 0) * 149597870.7)}</dd>
								{/if}
								{#if selected.kind === 'comet'}
									<dt>From Earth</dt>
									<dd>{(selected.extra?.delta as number)?.toFixed(2)} AU</dd>
									<dt>From the Sun</dt>
									<dd>{(selected.extra?.r as number)?.toFixed(2)} AU</dd>
								{/if}
								{#if selected.kind === 'sat'}
									<dt>Height</dt>
									<dd>{km(selected.extra?.height as number)}</dd>
									<dt>Range</dt>
									<dd>{km(selected.extra?.range as number)}</dd>
									<dt>Lighting</dt>
									<dd>{selected.extra?.lit ? (sunAlt < -6 ? 'Sunlit, visible to the eye if bright enough' : 'Sunlit, but the sky is too bright') : "In Earth's shadow"}</dd>
									<dt>Over</dt>
									<dd>{(selected.extra?.lat as number)?.toFixed(1)}°, {(selected.extra?.lon as number)?.toFixed(1)}°</dd>
								{/if}
								{#if selected.kind === 'landmark'}
									<dt>Distance</dt>
									<dd>{(selected.extra as any)?.dist_km} km</dd>
									<dt>Height</dt>
									<dd>{(selected.extra as any)?.ele} m</dd>
									<dt>On the skyline</dt>
									<dd>{(selected.extra as any)?.on_skyline ? 'Yes, silhouetted' : 'Below the skyline behind it'}</dd>
								{/if}
								{#if selected.kind === 'radiant'}
									<dt>Peak rate</dt>
									<dd>ZHR ~{selected.extra?.zhr}</dd>
									<dt>Peak</dt>
									<dd>{Math.abs(selected.extra?.days_from_peak as number).toFixed(1)} days {(selected.extra?.days_from_peak as number) > 0 ? 'ago' : 'away'}</dd>
								{/if}
								{#if info}
									{#if info.rise}<dt>Next rise</dt>
										<dd>{info.rise}</dd>{/if}
									{#if info.set}<dt>Next set</dt>
										<dd>{info.set}</dd>{/if}
									<dt>Highest</dt>
									<dd>{info.transit}</dd>
								{/if}
							</dl>
							{#if clearText}<p class="clear">{clearText}</p>{/if}
							<div class="actions">
								{#if canList}
									<button class="btn" class:primary={onList(selected.id)} onclick={listToggle} aria-pressed={onList(selected.id)} title="Observing list">
										{onList(selected.id) ? '★ Listed' : '☆ Add to list'}
									</button>
								{/if}
								{#if canEyepiece}<button class="btn" onclick={() => (eyepiece = true)}>Eyepiece</button>{/if}
								<button class="btn" onclick={() => selected && centreOn(selected)}>Centre</button>
								<button class="btn" class:primary={follow} onclick={() => (follow = !follow)}>{follow ? 'Following' : 'Follow'}</button>
								{#if objectHref}<a class="btn" href={objectHref}>Details</a>{/if}
							</div>
						</div>
					{:else}
						<p class="muted hint">Tap anything in the sky to see where it is, when it rises and sets, and more about it.</p>
					{/if}
				{:else if panel === 'find'}
					<input class="search" placeholder="Planet, star, M42, ISS…" bind:value={query} aria-label="Search the sky" />
					<ul class="results">
						{#each results as r}
							<li><button onclick={() => choose(r)}><span>{r.label}</span><small>{r.sub}</small></button></li>
						{:else}
							{#if query.length >= 2}<li class="muted">Nothing matches “{query}”.</li>{/if}
						{/each}
					</ul>
					{#if query.length < 2}
						<div class="quick">
							{#each ['Moon', 'Jupiter', 'Saturn', 'Mars', 'Venus', 'M31', 'M42', 'M45', 'Polaris', 'ISS', 'Comet'] as q}
								<button class="chip" onclick={() => (query = q)}>{q}</button>
							{/each}
						</div>
					{/if}
				{:else}
					<ul class="layers">
						{#each LAYERS as [k, label]}
							<li>
								<label><input type="checkbox" checked={prefs.layers[k]} onchange={() => toggleLayer(k)} /> {label}</label>
							</li>
						{/each}
					</ul>
					{#if skylineInfo}<p class="muted note">{skylineInfo}</p>{/if}
					<button class="btn edit" onclick={startEdit}>{obstructions ? 'Edit trees and buildings' : 'Mark trees and buildings'}</button>
					<h3>Satellite groups</h3>
					<div class="groups">
						{#each Object.entries(app.config?.all_satellite_groups ?? { stations: 'Space stations', visual: 'Brightest 100+' }) as [g, label]}
							<button class="chip" class:on={prefs.satGroups.includes(g)} onclick={() => toggleGroup(g)}>{label}</button>
						{/each}
					</div>
					<h3>Star depth</h3>
					<label class="range">
						<input type="range" min="-2" max="2" step="0.25" bind:value={prefs.magBoost} onchange={savePrefs} />
						<span>{prefs.magBoost > 0 ? '+' : ''}{prefs.magBoost} mag</span>
					</label>
					<label><input type="checkbox" bind:checked={prefs.refraction} onchange={savePrefs} /> Atmospheric refraction</label>
					<h3>Night vision</h3>
					<label><input type="checkbox" checked={prefs.theme === 'red'} onchange={toggleNightVision} /> Red light only (press N)</label>
					<label class="range">
						<input type="range" min="0.25" max="1" step="0.05" bind:value={prefs.nightBrightness} oninput={savePrefs} aria-label="Night vision brightness" />
						<span>{Math.round(prefs.nightBrightness * 100)}%</span>
					</label>
				{/if}
			</div>
		{/if}
	</aside>

	{#if editing}
		<div class="editbar" role="toolbar" aria-label="Horizon editor">
			<p>Drag along the horizon to draw trees and buildings. Hold Shift (or use two fingers to zoom) to move the view.</p>
			<div class="seg">
				<button class:on={brush === 'raise'} onclick={() => (brush = 'raise')}>Draw</button>
				<button class:on={brush === 'erase'} onclick={() => (brush = 'erase')}>Erase</button>
			</div>
			<button class="btn" onclick={clearEdit}>Clear all</button>
			<button class="btn" onclick={cancelEdit}>Cancel</button>
			<button class="btn primary" onclick={saveEdit}>Save</button>
			{#if editMsg}<span class="muted">{editMsg}</span>{/if}
		</div>
	{/if}

	{#if eyepiece && selected}
		{#key selected.id}<Eyepiece target={selected} onclose={() => (eyepiece = false)} />{/key}
	{/if}

	{#if tour && !eyepiece}
		{@const st = tour[tourAt]}
		<section class="tour" aria-label="Guided tour" aria-live="polite">
			<div class="thead">
				<h2>{st.name}</h2>
				<button class="tx" onclick={endTour} aria-label="End the tour">×</button>
			</div>
			<p class="twhere">{hm(st.time)}, {st.where}</p>
			<p>{st.text}</p>
			<div class="tnav">
				<button class="btn" onclick={() => goStop(tourAt - 1)} disabled={tourAt === 0}>Back</button>
				<span class="muted">{tourAt + 1} of {tour.length}</span>
				{#if st.optics}<button class="btn" onclick={() => (eyepiece = true)}>Eyepiece</button>{/if}
				<button class="btn primary" onclick={() => (tour && tourAt < tour.length - 1 ? goStop(tourAt + 1) : endTour())}>{tourAt < tour.length - 1 ? 'Next' : 'Finish'}</button>
			</div>
		</section>
	{/if}

	<div class="timeline">
		<Timeline {now} />
	</div>
</div>

<style>
	.sky {
		position: fixed;
		inset: 0;
		background: #050914;
		overflow: hidden;
	}
	canvas {
		display: block;
		touch-action: none;
		cursor: grab;
	}
	canvas:active {
		cursor: grabbing;
	}
	.readout {
		position: absolute;
		top: calc(84px + env(safe-area-inset-top));
		left: 24px;
		color: #eef2ff;
		text-shadow: 0 1px 12px rgba(0, 0, 0, 0.45);
		pointer-events: none;
		max-width: 46ch;
	}
	.time {
		font-stretch: 125%;
		font-weight: 300;
		font-size: clamp(3rem, 7vw, 5.4rem);
		line-height: 0.95;
		letter-spacing: -0.02em;
	}
	.date {
		font-stretch: 112%;
		font-size: 1.02rem;
		font-weight: 500;
		margin-top: 4px;
		opacity: 0.9;
	}
	.meta {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		margin-top: 12px;
	}
	.meta .chip {
		background: rgba(10, 16, 36, 0.5);
		border-color: rgba(255, 255, 255, 0.16);
		color: #e8edff;
		text-shadow: none;
		backdrop-filter: blur(6px);
	}
	.meta .chip.star {
		background: var(--star);
		color: #1b2340;
		border-color: var(--star);
	}
	:global([data-theme='red']) .readout {
		color: var(--ink);
		text-shadow: none;
	}
	:global([data-theme='red']) .meta .chip {
		background: var(--surface);
		border-color: var(--rule);
		color: var(--ink-2);
	}
	:global([data-theme='red']) .meta .chip.star,
	:global([data-theme='red']) .fov button.on,
	:global([data-theme='red']) .ptabs button[aria-selected='true'] {
		background: var(--accent-soft);
		border-color: var(--ink-2);
		color: var(--ink);
	}
	:global([data-theme='red']) .warn {
		color: var(--ink-2);
	}
	.warn {
		margin: 10px 0 0;
		font-size: 0.85rem;
		color: #ffd9a0;
	}
	.play {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		margin-top: 14px;
		pointer-events: auto;
	}
	.play button {
		border: 1px solid rgba(255, 255, 255, 0.28);
		background: rgba(10, 16, 36, 0.62);
		color: #f3f5ff;
		border-radius: 999px;
		padding: 8px 15px;
		font-weight: 600;
		font-size: 0.9rem;
		backdrop-filter: blur(6px);
		-webkit-backdrop-filter: blur(6px);
	}
	.play button:hover {
		border-color: var(--star);
	}
	.play button.on {
		background: var(--star);
		color: #1b2340;
		border-color: var(--star);
	}
	:global([data-theme='red']) .play button {
		background: var(--surface);
		border-color: var(--rule);
		color: var(--ink);
	}
	.tour {
		position: absolute;
		left: 90px;
		bottom: 158px;
		width: min(400px, calc(100% - 110px));
		padding: 16px 18px;
		background: var(--glass);
		backdrop-filter: blur(16px);
		-webkit-backdrop-filter: blur(16px);
		border: 1px solid var(--rule);
		border-radius: var(--r-l);
		box-shadow: var(--shadow);
		color: var(--glass-ink);
		z-index: 4;
	}
	.tour h2 {
		margin: 0;
		font-size: 1.3rem;
		flex: 1;
	}
	.tour p {
		margin: 6px 0 0;
		line-height: 1.5;
		font-size: 0.95rem;
	}
	.tour .twhere {
		font-weight: 600;
		margin-top: 2px;
	}
	.thead,
	.tnav {
		display: flex;
		align-items: center;
		gap: 10px;
	}
	.tnav {
		margin-top: 14px;
	}
	.tnav .muted {
		flex: 1;
		font-size: 0.86rem;
	}
	.tx {
		border: 0;
		background: var(--surface);
		border-radius: 50%;
		width: 32px;
		height: 32px;
		font-size: 1.25rem;
		line-height: 1;
	}
	.fov {
		position: absolute;
		left: 24px;
		bottom: 150px;
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 6px;
		background: var(--glass);
		border: 1px solid var(--rule);
		border-radius: 999px;
		padding: 6px;
		box-shadow: var(--shadow);
		color: var(--glass-ink);
	}
	.fov button {
		width: 32px;
		height: 32px;
		border-radius: 50%;
		border: 0;
		background: var(--surface);
		font-size: 1.2rem;
		font-weight: 600;
		display: grid;
		place-items: center;
	}
	.fov button.on {
		background: var(--star);
		color: #1b2340;
	}
	.fov span {
		font-size: 0.7rem;
		color: var(--muted);
	}
	.fov span::after {
		content: '°';
	}
	.panel-float {
		position: absolute;
		top: calc(84px + env(safe-area-inset-top));
		right: 16px;
		width: 330px;
		max-height: calc(100% - 84px - 160px);
		display: flex;
		flex-direction: column;
		background: var(--glass);
		backdrop-filter: blur(16px) saturate(1.3);
		-webkit-backdrop-filter: blur(16px) saturate(1.3);
		border: 1px solid var(--rule);
		border-radius: var(--r-l);
		box-shadow: var(--shadow);
		color: var(--glass-ink);
		overflow: hidden;
	}
	.panel-float.closed {
		width: auto;
	}
	.ptabs {
		display: flex;
		gap: 2px;
		padding: 6px;
		border-bottom: 1px solid var(--rule);
	}
	.panel-float.closed .ptabs {
		border-bottom: 0;
	}
	.ptabs button {
		border: 0;
		background: none;
		padding: 6px 12px;
		border-radius: 999px;
		font-weight: 560;
		font-size: 0.88rem;
		color: var(--ink-2);
	}
	.ptabs button[aria-selected='true'] {
		background: var(--ink);
		color: var(--paper);
	}
	.panel-float.closed .ptabs button[aria-selected] {
		display: none;
	}
	.ptabs .collapse {
		margin-left: auto;
		font-size: 1.1rem;
		padding: 2px 10px;
	}
	.pbody {
		padding: 14px 16px 16px;
		overflow-y: auto;
	}
	.kind {
		margin: 0;
		font-size: 0.82rem;
		color: var(--muted);
	}
	.obj h2 {
		font-size: 1.4rem;
		margin: 2px 0 12px;
	}
	dl {
		display: grid;
		grid-template-columns: auto 1fr;
		gap: 6px 14px;
		margin: 0;
		font-size: 0.92rem;
	}
	dt {
		color: var(--muted);
	}
	dd {
		margin: 0;
		text-align: right;
	}
	dd.below {
		color: var(--warn);
	}
	.actions {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		margin-top: 16px;
	}
	.actions .btn {
		text-decoration: none;
		color: var(--ink);
		flex: 1 1 auto;
		text-align: center;
		white-space: nowrap;
	}
	.actions .btn.primary {
		color: var(--paper);
	}
	.hint {
		margin: 0;
	}
	.search {
		width: 100%;
		border: 1px solid var(--rule);
		background: var(--surface);
		border-radius: var(--r-s);
		padding: 9px 12px;
	}
	.results {
		list-style: none;
		padding: 0;
		margin: 8px 0 0;
	}
	.results button {
		width: 100%;
		text-align: left;
		border: 0;
		background: none;
		padding: 8px 6px;
		border-radius: var(--r-s);
		display: flex;
		flex-direction: column;
	}
	.results button:hover {
		background: var(--accent-soft);
	}
	.results small {
		color: var(--muted);
	}
	.quick,
	.groups {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		margin-top: 12px;
	}
	.layers {
		list-style: none;
		padding: 0;
		margin: 0;
		display: grid;
		gap: 6px;
		font-size: 0.92rem;
	}
	.note {
		font-size: 0.82rem;
		margin: 10px 0 0;
	}
	.pbody h3 {
		margin: 18px 0 4px;
		font-size: 0.95rem;
	}
	.range {
		display: flex;
		gap: 10px;
		align-items: center;
		margin: 8px 0;
		font-size: 0.88rem;
	}
	.range input {
		flex: 1;
	}
	.clear {
		margin: 12px 0 0;
		font-size: 0.88rem;
		padding: 6px 10px;
		border-radius: var(--r-s);
		background: var(--surface-2);
	}
	.btn.edit {
		margin-top: 10px;
		width: 100%;
	}
	.editbar {
		position: absolute;
		left: 50%;
		transform: translateX(-50%);
		top: calc(84px + env(safe-area-inset-top));
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		align-items: center;
		justify-content: center;
		max-width: min(720px, calc(100% - 24px));
		padding: 12px 14px;
		background: var(--glass);
		backdrop-filter: blur(14px);
		-webkit-backdrop-filter: blur(14px);
		border: 1px solid var(--star);
		border-radius: var(--r-l);
		box-shadow: var(--shadow);
		color: var(--glass-ink);
		z-index: 5;
	}
	.editbar p {
		margin: 0;
		flex-basis: 100%;
		text-align: center;
		font-size: 0.88rem;
	}
	.editbar .seg {
		display: flex;
		border: 1px solid var(--rule);
		border-radius: 999px;
		overflow: hidden;
		background: var(--surface);
	}
	.editbar .seg button {
		border: 0;
		background: none;
		padding: 6px 14px;
		font-weight: 560;
	}
	.editbar .seg button.on {
		background: var(--ink);
		color: var(--paper);
	}
	.timeline {
		position: absolute;
		left: 16px;
		right: 16px;
		bottom: 16px;
	}
	@media (max-width: 900px) {
		.readout {
			top: calc(70px + env(safe-area-inset-top));
			left: 16px;
		}
		.panel-float {
			top: auto;
			bottom: 196px;
			left: 8px;
			right: 8px;
			width: auto;
			max-height: 42vh;
		}
		.panel-float.closed {
			left: auto;
		}
		.timeline {
			left: 8px;
			right: 8px;
			bottom: 64px;
		}
		.tour {
			left: 8px;
			right: 8px;
			width: auto;
			bottom: 196px;
		}
		.play {
			margin-top: 10px;
		}
		.play button {
			padding: 7px 12px;
			font-size: 0.84rem;
		}
		.fov {
			left: auto;
			right: 8px;
			top: calc(70px + env(safe-area-inset-top));
			bottom: auto;
			padding: 4px;
		}
		.fov > :not(.nv) {
			display: none;
		}
		.meta .chip:nth-child(n + 3),
		.warn {
			display: none;
		}
	}
</style>
