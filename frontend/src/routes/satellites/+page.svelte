<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { page } from '$app/state';
	import * as A from 'astronomy-engine';
	import { feature } from 'topojson-client';
	import land110 from 'world-atlas/land-110m.json';
	import { api, proxied } from '$lib/api';
	import { app, prefs, savePrefs, currentPlace } from '$lib/state.svelte';
	import { hm, day, compass, km } from '$lib/format';

	const W = 1000,
		H = 500;
	const px = (lon: number) => ((lon + 180) / 360) * W;
	const py = (lat: number) => ((90 - lat) / 180) * H;

	const landPath = (() => {
		const geo: any = feature(land110 as any, (land110 as any).objects.land);
		let d = '';
		for (const f of geo.features ?? [geo]) {
			const g = f.geometry;
			const polys = g.type === 'Polygon' ? [g.coordinates] : g.coordinates;
			for (const poly of polys)
				for (const ring of poly) {
					let prev: number | null = null;
					ring.forEach(([lo, la]: number[], i: number) => {
						const jump = prev !== null && Math.abs(lo - prev) > 180;
						d += `${i === 0 || jump ? 'M' : 'L'}${px(lo).toFixed(1)},${py(la).toFixed(1)}`;
						prev = lo;
					});
					d += 'Z';
				}
		}
		return d;
	})();

	let tles: any[] = [];
	let version = 0;
	let sats: { name: string; norad: number; group: string; lat: number; lon: number; height: number; alt: number; lit: boolean }[] = $state([]);
	let selected: number | null = $state(null);
	let track: number[][] = $state([]);
	let passes: any = $state(null);
	let showAll = $state(false);
	let people: any = $state(null);
	let groups: any = $state({});
	let now = $state(Date.now());
	let worker: Worker | null = null;
	let timer: ReturnType<typeof setInterval>;

	async function loadTles() {
		const r = await api('/api/satellites/tle', { groups: prefs.satGroups.join(',') || 'stations' });
		tles = r.satellites;
		groups = r.groups;
		worker?.postMessage({ type: 'load', sats: tles, version: ++version });
		tick();
	}

	function tick() {
		now = Date.now();
		if (!worker || !tles.length) return;
		const p = currentPlace();
		const sv = A.GeoVector(A.Body.Sun, new Date(now), true);
		const l = Math.hypot(sv.x, sv.y, sv.z);
		worker.postMessage({ type: 'propagate', time: now, lat: p.lat, lon: p.lon, elev: p.elevation ?? 0, sun: [sv.x / l, sv.y / l, sv.z / l] });
	}

	async function loadPasses() {
		passes = null;
		passes = await api('/api/satellites/passes', { days: 5, all: showAll, groups: 'stations,visual' }, true).catch((e) => ({ passes: [], error: String(e) }));
	}

	async function pick(norad: number) {
		selected = norad;
		try {
			const r = await api(`/api/satellites/track/${norad}`, { groups: prefs.satGroups.join(',') || 'stations' });
			track = r.track;
		} catch {
			track = [];
		}
	}

	onMount(() => {
		worker = new Worker(new URL('$lib/sky/satworker.ts', import.meta.url), { type: 'module' });
		worker.onmessage = (ev) => {
			if (ev.data.version !== version) return;
			const d: Float32Array = ev.data.data;
			const out = [];
			for (let i = 0; i < tles.length; i++) {
				const o = i * 7;
				if (d[o + 1] < -90) continue;
				out.push({ name: tles[i].name, norad: tles[i].norad, group: tles[i].group, alt: d[o + 1], lit: d[o + 3] > 0.5, lat: d[o + 4], lon: d[o + 5], height: d[o + 6] });
			}
			sats = out;
		};
		loadTles().catch(() => {});
		loadPasses();
		api('/api/people').then((r) => (people = r)).catch(() => {});
		const q = page.url.searchParams.get('norad');
		pick(q ? Number(q) : 25544);
		timer = setInterval(tick, 2000);
	});
	onDestroy(() => {
		clearInterval(timer);
		worker?.terminate();
	});

	// Night side of the Earth (equirectangular), from the subsolar point
	const night = $derived.by(() => {
		const t = A.MakeTime(new Date(now));
		const eq = A.Equator(A.Body.Sun, t, new A.Observer(0, 0, 0), true, false);
		const gst = A.SiderealTime(t);
		const sunLon = ((eq.ra - gst) * 15 + 540) % 360 - 180;
		const dec = (eq.dec * Math.PI) / 180;
		let d = '';
		const pts: [number, number][] = [];
		for (let lon = -180; lon <= 180; lon += 2) {
			const h = ((lon - sunLon) * Math.PI) / 180;
			const lat = (Math.atan(-Math.cos(h) / Math.tan(dec)) * 180) / Math.PI;
			pts.push([lon, lat]);
		}
		const pole = dec > 0 ? -90 : 90;
		d = `M${px(-180)},${py(pole)}` + pts.map(([lo, la]) => `L${px(lo)},${py(la)}`).join('') + `L${px(180)},${py(pole)}Z`;
		return { d, sunLon, sunLat: eq.dec };
	});

	const trackPath = $derived.by(() => {
		let d = '';
		let prev: number | null = null;
		for (const [lo, la] of track) {
			const jump = prev !== null && Math.abs(lo - prev) > 180;
			d += `${d === '' || jump ? 'M' : 'L'}${px(lo).toFixed(1)},${py(la).toFixed(1)}`;
			prev = lo;
		}
		return d;
	});

	const sel = $derived(sats.find((s) => s.norad === selected));

	// visibility footprint radius (degrees of arc) for a satellite at height h
	const footprint = $derived(sel ? (Math.acos(6371 / (6371 + sel.height)) * 180) / Math.PI : 0);
	const place = $derived(app.places.length ? currentPlace() : null);

	function toggleGroup(g: string) {
		prefs.satGroups = prefs.satGroups.includes(g) ? prefs.satGroups.filter((x) => x !== g) : [...prefs.satGroups, g];
		savePrefs();
		loadTles().catch(() => {});
	}
	// With 150+ bright satellites there are hundreds of passes a night, which buried the ISS
	let which: 'stations' | 'high' | 'all' = $state('stations');
	const nowPasses = $derived(
		(passes?.passes ?? [])
			.filter((p: any) => which === 'all' || p.norad === 25544 || p.norad === 48274 || (which === 'high' && (p.seen?.top ?? p.max).alt >= 60))
			.slice(0, 40)
	);
</script>

<main class="page">
	<div class="page-head">
		<div>
			<h1>Satellites</h1>
			<p>Live positions from CelesTrak orbital elements, propagated in your browser. Bright dots are sunlit; faint ones are in Earth's shadow.</p>
		</div>
		{#if sel}
			<div class="selcard">
				<strong>{sel.name}</strong>
				<span>{km(sel.height)} up, over {sel.lat.toFixed(1)}°, {sel.lon.toFixed(1)}°</span>
				<span>{sel.alt > 0 ? `${sel.alt.toFixed(0)}° above your horizon` : 'Below your horizon'} · {sel.lit ? 'sunlit' : 'in shadow'}</span>
				<a href="/?focus=sat:{sel.norad}">Find it in the sky view</a>
			</div>
		{/if}
	</div>

	<div class="filters">
		{#each Object.entries(app.config?.all_satellite_groups ?? { stations: 'Space stations', visual: 'Brightest 100+' }) as [g, label]}
			<button class="chip" class:on={prefs.satGroups.includes(g)} onclick={() => toggleGroup(g)}>
				{label}{groups[g]?.count ? ` (${groups[g].count})` : ''}
			</button>
		{/each}
	</div>

	<div class="map panel">
		<svg viewBox="0 0 {W} {H}" role="img" aria-label="World map with live satellite positions">
			<rect width={W} height={H} class="sea" />
			<path d={landPath} class="land" />
			<path d={night.d} class="night" />
			{#each [-60, -30, 0, 30, 60] as la}<line x1="0" x2={W} y1={py(la)} y2={py(la)} class="grat" />{/each}
			{#each [-120, -60, 0, 60, 120] as lo}<line y1="0" y2={H} x1={px(lo)} x2={px(lo)} class="grat" />{/each}
			{#if trackPath}<path d={trackPath} class="track" />{/if}
			{#if sel}
				<ellipse cx={px(sel.lon)} cy={py(sel.lat)} rx={(footprint / 360) * W / Math.max(0.2, Math.cos((sel.lat * Math.PI) / 180))} ry={(footprint / 180) * H} class="foot" />
			{/if}
			{#each sats as s (s.norad)}
				<circle
					cx={px(s.lon)}
					cy={py(s.lat)}
					r={s.norad === selected ? 6 : s.group === 'stations' ? 3.5 : 2}
					class:lit={s.lit}
					class:sel={s.norad === selected}
					class="sat"
					role="button"
					tabindex="-1"
					aria-label={s.name}
					onclick={() => pick(s.norad)}
					onkeydown={() => {}}
				><title>{s.name}</title></circle>
			{/each}
			{#if place}
				<circle cx={px(place.lon)} cy={py(place.lat)} r="5" class="home" />
				<text x={px(place.lon) + 8} y={py(place.lat) - 6} class="lbl">{place.name}</text>
			{/if}
			<circle cx={px(night.sunLon)} cy={py(night.sunLat)} r="9" class="sun" />
			{#if sel}<text x={px(sel.lon) + 9} y={py(sel.lat) + 4} class="lbl sel">{sel.norad === 25544 ? 'ISS' : sel.name}</text>{/if}
		</svg>
		{#if !sats.length}<p class="muted maptip">Satellite orbits appear once CelesTrak has been reached.</p>{/if}
	</div>

	<section class="section">
		<div class="row">
			<h2>Passes over {place?.name ?? 'you'}, next five days</h2>
			<div class="filters tight">
				{#each [['stations', 'ISS and Tiangong'], ['high', 'Plus high passes'], ['all', 'Everything']] as [k, label]}
					<button class="chip" class:on={which === k} onclick={() => (which = k as typeof which)}>{label}</button>
				{/each}
			</div>
			<label><input type="checkbox" bind:checked={showAll} onchange={loadPasses} /> Include passes you can't see</label>
		</div>
		{#if nowPasses.length}
			<div class="panel flush">
				<table class="data">
					<thead><tr><th>Satellite</th><th>Day</th><th>Appears</th><th>Highest</th><th>Disappears</th><th>Brightness</th><th>Visible</th></tr></thead>
					<tbody>
						{#each nowPasses as p}
							<tr class:dim={!p.visible}>
								<td><button class="link" onclick={() => pick(p.norad)}>{p.name}</button></td>
								<td>{day(p.rise.time)}</td>
								<td>{hm((p.seen?.from ?? p.rise).time)} {compass((p.seen?.from ?? p.rise).az)}{p.seen?.leaves_shadow ? `, out of shadow at ${Math.round(p.seen.from.alt)}°` : ''}</td>
								<td>{hm((p.seen?.top ?? p.max).time)}, {Math.round((p.seen?.top ?? p.max).alt)}° {compass((p.seen?.top ?? p.max).az)}</td>
								<td>{hm((p.seen?.until ?? p.set).time)} {compass((p.seen?.until ?? p.set).az)}{p.seen?.enters_shadow ? `, into shadow at ${Math.round(p.seen.until.alt)}°` : ''}</td>
								<td>{p.mag !== null ? `mag ${p.mag.toFixed(1)}` : '—'}</td>
								<td>{p.visible ? 'Yes' : p.sunlit ? 'Sky too bright' : 'In shadow'}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{:else}
			<p class="empty">{passes === null ? 'Predicting passes…' : passes.error ? 'Pass predictions need CelesTrak orbital elements, which have not been downloaded yet.' : 'No passes found.'}</p>
		{/if}
	</section>

	<section class="section">
		<h2>People in space{people?.data ? `: ${people.data.number}` : ''}</h2>
		{#if people?.data}
			<div class="crew">
				{#each people.data.people as c}
					<div class="person">
						{#if c.image}<img src={proxied(c.image)} alt="" loading="lazy" onerror={(e) => ((e.currentTarget as HTMLImageElement).style.visibility = 'hidden')} />{/if}
						<div>
							<strong>{c.name}</strong>
							<span class="muted">{[c.role, c.agency].filter(Boolean).join(', ')}</span>
							<span>{c.craft}</span>
						</div>
					</div>
				{/each}
			</div>
		{:else}
			<p class="empty">{people?.error ? 'Crew list unavailable right now.' : 'Loading crew…'}</p>
		{/if}
	</section>
</main>

<style>
	.filters {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		margin-bottom: 14px;
	}
	.filters.tight {
		margin: 0;
	}
	.selcard {
		display: flex;
		flex-direction: column;
		background: var(--star-soft);
		padding: 12px 16px;
		border-radius: var(--r-m);
		font-size: 0.92rem;
	}
	.map {
		padding: 0;
		overflow: hidden;
		position: relative;
	}
	.map svg {
		display: block;
		width: 100%;
		height: auto;
	}
	.sea {
		fill: #dfe7f3;
	}
	.land {
		fill: #f7f9fc;
		stroke: #b8c3d6;
		stroke-width: 0.6;
	}
	:global([data-theme='dark']) .sea,
	:global([data-theme='red']) .sea {
		fill: #0b1428;
	}
	:global([data-theme='dark']) .land,
	:global([data-theme='red']) .land {
		fill: #1a2643;
		stroke: #2c3b62;
	}
	.night {
		fill: rgba(10, 18, 50, 0.32);
	}
	.grat {
		stroke: rgba(100, 120, 160, 0.18);
	}
	.track {
		fill: none;
		stroke: var(--star);
		stroke-width: 1.6;
		stroke-dasharray: 4 3;
	}
	.foot {
		fill: rgba(227, 164, 58, 0.12);
		stroke: var(--star);
		stroke-width: 0.8;
	}
	.sat {
		fill: none;
		stroke: #7f8aa8;
		stroke-width: 1;
		cursor: pointer;
	}
	.sat.lit {
		fill: #1e4a8c;
		stroke: none;
	}
	:global([data-theme='dark']) .sat.lit {
		fill: #dce3f5;
	}
	.sat.sel {
		fill: var(--star);
		stroke: #1b2340;
		stroke-width: 1.5;
	}
	.home {
		fill: #b8323a;
		stroke: white;
		stroke-width: 1.5;
	}
	.sun {
		fill: #f6c445;
		stroke: white;
		stroke-width: 1.5;
	}
	.lbl {
		font-size: 13px;
		font-weight: 600;
		fill: var(--ink);
		paint-order: stroke;
		stroke: var(--surface);
		stroke-width: 3px;
	}
	.maptip {
		position: absolute;
		left: 16px;
		bottom: 8px;
		margin: 0;
	}
	.row {
		display: flex;
		justify-content: space-between;
		align-items: end;
		flex-wrap: wrap;
		gap: 10px;
		margin-bottom: 14px;
	}
	.flush {
		padding: 4px 8px;
		overflow-x: auto;
	}
	.link {
		border: 0;
		background: none;
		padding: 0;
		color: var(--accent);
		font-weight: 600;
		text-align: left;
	}
	.crew {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
		gap: 12px;
	}
	.person {
		display: flex;
		gap: 12px;
		align-items: center;
		background: var(--surface);
		border: 1px solid var(--rule);
		border-radius: var(--r-m);
		padding: 10px 12px;
	}
	.person img {
		width: 48px;
		height: 48px;
		border-radius: 50%;
		object-fit: cover;
	}
	.person div {
		display: flex;
		flex-direction: column;
		font-size: 0.9rem;
	}
</style>
