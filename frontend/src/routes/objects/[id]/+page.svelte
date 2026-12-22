<script lang="ts">
	import { page } from '$app/state';
	import * as A from 'astronomy-engine';
	import { api, proxied } from '$lib/api';
	import { app, prefs, currentPlace } from '$lib/state.svelte';
	import { loadFullCatalog, starLabel, DSO_TYPES, type Catalog } from '$lib/sky/catalog';
	import { hm, dayHm, compass, raStr, decStr, km, relative } from '$lib/format';
	import Chart, { type Band } from '$lib/components/Chart.svelte';
	import MoonDisc from '$lib/components/MoonDisc.svelte';
	import { onList, toggleList, loadObserving } from '$lib/observing.svelte';

	const BODIES: Record<string, A.Body> = {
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
	const WIKI: Record<string, string[]> = {
		sun: ['Sun'],
		moon: ['Moon'],
		mercury: ['Mercury (planet)'],
		venus: ['Venus'],
		mars: ['Mars'],
		jupiter: ['Jupiter'],
		saturn: ['Saturn'],
		uranus: ['Uranus'],
		neptune: ['Neptune']
	};

	interface Obj {
		kind: 'body' | 'dso' | 'star' | 'constellation';
		id: string;
		name: string;
		subtitle: string;
		ra?: number;
		dec?: number;
		mag?: number | null;
		body?: A.Body;
		wiki: string[];
		facts: [string, string][];
	}

	let cat: Catalog | null = $state.raw(null);
	let wiki: any = $state(null);
	let events: any[] = $state([]);
	let now = $state(Date.now());

	const id = $derived(decodeURIComponent(page.params.id ?? ''));

	$effect(() => {
		loadObserving();
		loadFullCatalog().then((c) => (cat = c));
		const t = setInterval(() => (now = Date.now()), 30_000);
		return () => clearInterval(t);
	});

	const obj: Obj | null = $derived.by(() => {
		const low = id.toLowerCase();
		if (BODIES[low]) {
			const name = low[0].toUpperCase() + low.slice(1);
			return { kind: 'body', id: low, name, subtitle: low === 'sun' ? 'Our star' : low === 'moon' ? "Earth's natural satellite" : 'Planet', body: BODIES[low], wiki: WIKI[low], facts: [] };
		}
		if (!cat) return null;
		const d = cat.dsos.find((x) => x.id.toLowerCase() === low);
		if (d) {
			const num = /^M(\d+)$/.exec(d.id);
			return {
				kind: 'dso',
				id: d.id,
				name: d.name ? `${d.id} · ${d.name}` : d.id,
				subtitle: DSO_TYPES[d.type] ?? 'Deep-sky object',
				ra: d.ra,
				dec: d.dec,
				mag: typeof d.mag === 'number' ? d.mag : null,
				wiki: [num ? `Messier ${num[1]}` : d.desig, ...(d.name ? [d.name] : [])],
				facts: [
					['Catalogue', d.desig || d.id],
					['Apparent size', d.dim ? `${d.dim} arcmin` : '—']
				]
			};
		}
		const c = cat.constellations.find((x) => x.id.toLowerCase() === low);
		if (c) return { kind: 'constellation', id: c.id, name: c.name, subtitle: `Constellation · genitive ${c.gen}`, ra: c.ra, dec: c.dec, wiki: [`${c.name} (constellation)`, c.name], facts: [['Abbreviation', c.id]] };
		if (low.startsWith('hip')) {
			const hip = Number(low.slice(3));
			const i = cat.starHip.indexOf(hip);
			if (i >= 0) {
				const n = cat.names[String(hip)];
				const label = starLabel(n, hip);
				return {
					kind: 'star',
					id: `HIP${hip}`,
					name: label,
					subtitle: `Star${n?.c ? ` in ${n.c}` : ''}`,
					ra: cat.starRa[i],
					dec: cat.starDec[i],
					mag: cat.starMag[i],
					wiki: n?.n ? [`${n.n} (star)`, n.n] : [],
					facts: [
						['Hipparcos', String(hip)],
						['Colour index B−V', cat.starBV[i].toFixed(2)],
						['Designation', [n?.b && `${n.b} ${n.c}`, n?.f && `${n.f} ${n.c}`].filter(Boolean).join(', ') || '—']
					]
				};
			}
		}
		return null;
	});

	$effect(() => {
		const o = obj;
		wiki = null;
		if (!o) return;
		(async () => {
			for (const title of o.wiki) {
				try {
					const r = await api('/api/wiki', { title });
					if (r.data?.extract && !/may refer to/.test(r.data.extract)) {
						wiki = r.data;
						return;
					}
				} catch {
					/* try the next title */
				}
			}
			wiki = { missing: true };
		})();
	});

	$effect(() => {
		prefs.placeId;
		const o = obj;
		if (!o || o.kind !== 'body') return;
		api('/api/events', { days: 365 }, true)
			.then((r) => (events = r.events.filter((e: any) => e.body === o.id || e.title.includes(o.name)).slice(0, 12)))
			.catch(() => (events = []));
	});

	const place = $derived(app.places.length ? currentPlace() : { lat: 55.95, lon: -3.19, elevation: 50, name: 'Home' });
	const observer = $derived(new A.Observer(place.lat, place.lon, place.elevation ?? 0));

	function eqOf(o: Obj, t: A.AstroTime): { ra: number; dec: number; dist?: number } {
		if (o.body) {
			const e = A.Equator(o.body, t, observer, true, true);
			return { ra: e.ra, dec: e.dec, dist: e.dist };
		}
		// precess J2000 catalogue position to the date
		const v = A.VectorFromSphere(new A.Spherical(o.dec!, o.ra!, 1), t);
		const r = A.Rotation_EQJ_EQD(t);
		const s = A.EquatorFromVector(A.RotateVector(r, v));
		return { ra: s.ra, dec: s.dec };
	}

	const live: Record<string, any> | null = $derived.by(() => {
		const o = obj;
		if (!o) return null;
		const t = A.MakeTime(new Date(now));
		const eq = eqOf(o, t);
		const hor = A.Horizon(t, observer, eq.ra, eq.dec, 'normal');
		const j2000 = o.body ? A.Equator(o.body, t, observer, false, true) : { ra: o.ra! / 15, dec: o.dec! };
		let extra: Record<string, any> = {};
		if (o.body) {
			const R: Record<string, number> = { Sun: 695700, Moon: 1737.4, Mercury: 2439.7, Venus: 6051.8, Mars: 3389.5, Jupiter: 69911, Saturn: 58232, Uranus: 25362, Neptune: 24622 };
			const distKm = (eq.dist ?? 0) * 149597870.7;
			extra.distance = distKm;
			extra.size = ((2 * Math.atan(R[o.name] / distKm) * 180) / Math.PI) * 3600;
			if (o.body !== A.Body.Sun) {
				const ill = A.Illumination(o.body, t);
				extra.mag = ill.mag;
				extra.illum = ill.phase_fraction;
				extra.elong = A.AngleFromSun(o.body, t);
				if (o.body === A.Body.Moon) extra.phase = A.MoonPhase(t);
			}
		}
		return { alt: hor.altitude, az: hor.azimuth, ra: j2000.ra * 15, dec: j2000.dec, con: A.Constellation(j2000.ra, j2000.dec).name, ...extra };
	});

	// Rise / transit / set using Astronomy Engine; fixed objects become user-defined stars
	const rts = $derived.by(() => {
		const o = obj;
		if (!o || o.kind === 'constellation') return null;
		const body = o.body ?? A.Body.Star1;
		if (!o.body) A.DefineStar(A.Body.Star1, o.ra! / 15, o.dec!, 1000);
		const t = A.MakeTime(new Date(now));
		const rise = A.SearchRiseSet(body, observer, +1, t, 1.5);
		const set = A.SearchRiseSet(body, observer, -1, t, 1.5);
		const tr = A.SearchHourAngle(body, observer, 0, t);
		return { rise: rise?.date, set: set?.date, transit: tr.time.date, transitAlt: tr.hor.altitude };
	});

	// 24-hour altitude curve from local noon
	const curve = $derived.by(() => {
		const o = obj;
		if (!o) return null;
		const start = now - 6 * 3600_000;
		const pts: [number, number][] = [];
		const sun: number[] = [];
		for (let i = 0; i <= 144; i++) {
			const tt = start + i * 600_000;
			const t = A.MakeTime(new Date(tt));
			const eq = eqOf(o, t);
			pts.push([tt, A.Horizon(t, observer, eq.ra, eq.dec, 'normal').altitude]);
			const s = A.Equator(A.Body.Sun, t, observer, true, true);
			sun.push(A.Horizon(t, observer, s.ra, s.dec, 'normal').altitude);
		}
		const bands: Band[] = [];
		for (let i = 0; i < pts.length - 1; i++) {
			const s = sun[i];
			const c = s > 0 ? null : s > -6 ? 'rgba(242,195,139,0.18)' : s > -12 ? 'rgba(59,79,140,0.16)' : s > -18 ? 'rgba(28,39,86,0.22)' : 'rgba(6,10,28,0.28)';
			if (!c) continue;
			const last = bands[bands.length - 1];
			if (last && last.colour === c && last.to === pts[i][0]) last.to = pts[i + 1][0];
			else bands.push({ from: pts[i][0], to: pts[i + 1][0], colour: c });
		}
		return { pts, bands };
	});
</script>

<main class="page">
	{#if !obj}
		<p class="muted">{cat ? `No object called “${id}” in Asteria's catalogues.` : 'Loading…'}</p>
	{:else}
		<div class="head">
			<div class="title">
				<span class="muted">{obj.subtitle}</span>
				<h1>{obj.name}</h1>
				{#if wiki?.description}<p class="desc">{wiki.description}</p>{/if}
				<div class="cta">
					<a class="btn primary" href="/?focus={encodeURIComponent(obj.id)}">Show in the sky</a>
					{#if obj.id !== 'sun' && obj.kind !== 'constellation'}<a class="btn" href="/?focus={encodeURIComponent(obj.id)}&eyepiece=1">Through the eyepiece</a>{/if}
					<button class="btn" class:on={onList(obj.id)} onclick={() => obj && toggleList({ id: obj.id, name: obj.name, kind: obj.kind === 'body' ? (obj.id === 'moon' ? 'moon' : obj.id === 'sun' ? 'sun' : 'planet') : obj.kind, ra: obj.ra ?? null, dec: obj.dec ?? null })}>
						{onList(obj.id) ? '★ On your list' : '☆ Add to list'}
					</button>
					{#if wiki?.url}<a class="btn" href={wiki.url} target="_blank" rel="noopener">Wikipedia</a>{/if}
				</div>
			</div>
			{#if obj.id === 'moon' && live?.phase !== undefined}
				<MoonDisc phase={live.phase} size={180} illum={live.illum} />
			{:else if wiki?.thumbnail}
				<img class="hero" src={proxied(wiki.thumbnail.split('?')[0].replace(/\/\d+px-/, '/960px-'))} alt={obj.name} onerror={(e) => ((e.currentTarget as HTMLImageElement).style.display = 'none')} />
			{/if}
		</div>

		{#if live}
			<section class="now">
				<div class="stat"><span class="v" class:below={live.alt < 0}>{live.alt.toFixed(1)}°</span><span class="l">Altitude now</span></div>
				<div class="stat"><span class="v">{live.az.toFixed(0)}° {compass(live.az)}</span><span class="l">Azimuth</span></div>
				{#if (live.mag ?? obj.mag) !== null && (live.mag ?? obj.mag) !== undefined}
					<div class="stat"><span class="v">{(live.mag ?? obj.mag).toFixed(1)}</span><span class="l">Magnitude</span></div>
				{/if}
				{#if rts}
					{#if !rts.rise && !rts.set}
						<div class="stat"><span class="v">{live.alt > 0 ? 'Always up' : 'Never up'}</span><span class="l">{live.alt > 0 ? 'Circumpolar from here: never sets' : 'Never rises from here'}</span></div>
					{:else}
						<div class="stat"><span class="v">{rts.rise ? hm(rts.rise) : '—'}</span><span class="l">{rts.rise ? `Next rise, ${relative(rts.rise, now)}` : 'Does not rise'}</span></div>
					{/if}
					<div class="stat"><span class="v">{hm(rts.transit)}</span><span class="l">Next highest point, {rts.transitAlt.toFixed(0)}°</span></div>
					{#if rts.rise || rts.set}
						<div class="stat"><span class="v">{rts.set ? hm(rts.set) : '—'}</span><span class="l">{rts.set ? `Next set, ${relative(rts.set, now)}` : 'Does not set'}</span></div>
					{/if}
				{/if}
			</section>
		{/if}

		{#if curve && obj.kind !== 'constellation'}
			<section class="section">
				<h2>Altitude over the next 24 hours from {place.name}</h2>
				<div class="panel">
					<Chart series={[{ name: obj.name, colour: '#1e4a8c', kind: 'area', points: curve.pts }]} bands={curve.bands} height={220} yMin={-30} yMax={90} yTicks={[0, 30, 60, 90]} yFormat={(v) => `${Math.round(v)}°`} now={now} hlines={[{ y: 0, label: 'Horizon', colour: 'var(--muted)' }]} />
				</div>
			</section>
		{/if}

		<section class="section grid g2">
			<div>
				<h2>About</h2>
				{#if wiki?.extract}
					<p class="extract">{wiki.extract}</p>
					<p class="muted small">Summary from Wikipedia, CC BY-SA.</p>
				{:else if wiki?.missing}
					<p class="muted">No encyclopedia summary found for this object.</p>
				{:else}
					<p class="muted">Loading…</p>
				{/if}
			</div>
			<div>
				<h2>Data</h2>
				<table class="data">
					<tbody>
						{#if live}
							<tr><td class="muted">Right ascension (J2000)</td><td>{raStr(live.ra)}</td></tr>
							<tr><td class="muted">Declination (J2000)</td><td>{decStr(live.dec)}</td></tr>
							<tr><td class="muted">Constellation</td><td>{live.con}</td></tr>
							{#if live.distance}<tr><td class="muted">Distance</td><td>{km(live.distance)}</td></tr>{/if}
							{#if live.size}<tr><td class="muted">Apparent diameter</td><td>{live.size > 120 ? `${(live.size / 60).toFixed(1)}′` : `${live.size.toFixed(1)}″`}</td></tr>{/if}
							{#if live.illum !== undefined}<tr><td class="muted">Illuminated</td><td>{(live.illum * 100).toFixed(1)}%</td></tr>{/if}
							{#if live.elong !== undefined}<tr><td class="muted">Angle from the Sun</td><td>{live.elong.toFixed(1)}°</td></tr>{/if}
						{/if}
						{#each obj.facts as [k, v]}<tr><td class="muted">{k}</td><td>{v}</td></tr>{/each}
					</tbody>
				</table>
			</div>
		</section>

		{#if events.length}
			<section class="section">
				<h2>Coming up</h2>
				<table class="data">
					<tbody>
						{#each events as e}<tr><td>{dayHm(e.time)}</td><td><strong>{e.title}</strong><br /><span class="muted">{e.detail}</span></td></tr>{/each}
					</tbody>
				</table>
			</section>
		{/if}
	{/if}
</main>

<style>
	.head {
		display: flex;
		justify-content: space-between;
		gap: 28px;
		align-items: center;
		flex-wrap: wrap;
	}
	.title h1 {
		font-size: clamp(2.2rem, 5vw, 3.6rem);
		margin: 4px 0;
	}
	.desc {
		color: var(--ink-2);
		margin: 0 0 14px;
		font-size: 1.1rem;
	}
	.cta {
		display: flex;
		gap: 8px;
	}
	.cta a {
		text-decoration: none;
		color: var(--ink);
	}
	.cta a.primary {
		color: var(--paper);
	}
	.cta .btn.on {
		border-color: var(--star);
		background: var(--star-soft);
	}
	.hero {
		width: 280px;
		max-width: 100%;
		aspect-ratio: 1;
		object-fit: cover;
		border-radius: var(--r-l);
		background: #05070f;
	}
	.now {
		display: flex;
		flex-wrap: wrap;
		gap: 36px;
		margin-top: 30px;
		padding: 20px 0;
		border-top: 2px solid var(--ink);
		border-bottom: 1px solid var(--rule);
	}
	.v.below {
		color: var(--muted);
	}
	.extract {
		line-height: 1.65;
		max-width: 65ch;
	}
	.small {
		font-size: 0.8rem;
	}
</style>
