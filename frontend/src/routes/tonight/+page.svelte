<script lang="ts">
	import { api, proxied } from '$lib/api';
	import { app, prefs, currentPlace } from '$lib/state.svelte';
	import { hm, dayLong, dayHm, compass, relative, km } from '$lib/format';
	import Chart, { type Series, type Band } from '$lib/components/Chart.svelte';
	import MoonDisc from '$lib/components/MoonDisc.svelte';
	import { DSO_TYPES } from '$lib/sky/catalog';
	import { loadComets, type CometRow } from '$lib/sky/comets';
	import ScoreCard from '$lib/components/ScoreCard.svelte';
	import { observing, loadObserving, loadHorizon, combined, placementTonight, type Placement } from '$lib/observing.svelte';

	let night: any = $state(null);
	let cond: any = $state(null);
	let aurora: any = $state(null);
	let passes: any = $state(null);
	let moonImg: any = $state(null);
	let showers: any = $state(null);
	let cmes: any[] = $state([]);
	let score: any = $state(null);
	let profile: number[] | null = $state(null);
	let error = $state('');

	async function load() {
		error = '';
		try {
			night = await api('/api/tonight', {}, true);
		} catch (e) {
			error = `Couldn't calculate tonight: ${e}`;
			return;
		}
		api('/api/conditions', {}, true).then((r) => (cond = r)).catch(() => {});
		api('/api/score', { bortle: currentPlace().bortle ?? undefined }, true).then((r) => (score = r)).catch(() => {});
		loadComets().then((r) => (comets = r)).catch(() => {});
		loadObserving();
		loadHorizon().then((h) => (profile = combined(h)));
		api('/api/aurora', {}, true).then((r) => (aurora = r)).catch(() => {});
		api('/api/satellites/passes', { days: 2 }, true).then((r) => (passes = r)).catch(() => (passes = { passes: [], error: 'failed' }));
		api('/api/showers').then((r) => (showers = r)).catch(() => {});
		api('/api/donki')
			.then((r) => (cmes = (r.data?.cmes ?? []).filter((c: any) => c.arrival && Date.parse(c.arrival) > Date.now() - 12 * 3600_000)))
			.catch(() => {});
		const mid = night.windows?.astronomical?.[0]?.start || night.sunset;
		api('/api/moon', { t: mid }).then((r) => (moonImg = r)).catch(() => {});
	}

	$effect(() => {
		prefs.placeId;
		app.places.length;
		load();
	});

	const place = $derived(app.places.length ? currentPlace() : null);

	// Objects from the observing list, with where they sit tonight
	const fromList = $derived.by(() => {
		if (!night) return [];
		const start = Math.max(Date.now(), Date.parse(night.sunset ?? '') || Date.now());
		return observing.list
			.map((it) => ({ it, p: placementTonight(it, profile, start) as Placement | null }))
			.filter((x) => x.p)
			.sort((a, b) => (b.p!.hours - a.p!.hours) || (b.p!.bestAlt - a.p!.bestAlt));
	});
	const t = (s: string | null) => (s ? Date.parse(s) : 0);

	const bands: Band[] = $derived.by(() => {
		if (!night) return [];
		const tw = night.twilight;
		const out: Band[] = [];
		const add = (a: string | null, b: string | null, c: string) => a && b && out.push({ from: t(a), to: t(b), colour: c });
		add(night.sunset, tw.civil.dusk, 'rgba(242,195,139,0.25)');
		add(tw.civil.dusk, tw.nautical.dusk, 'rgba(59,79,140,0.2)');
		add(tw.nautical.dusk, tw.astronomical.dusk, 'rgba(28,39,86,0.25)');
		add(tw.astronomical.dusk, tw.astronomical.dawn, 'rgba(6,10,28,0.3)');
		add(tw.astronomical.dawn, tw.nautical.dawn, 'rgba(28,39,86,0.25)');
		add(tw.nautical.dawn, tw.civil.dawn, 'rgba(59,79,140,0.2)');
		add(tw.civil.dawn, night.sunrise, 'rgba(242,195,139,0.25)');
		return out;
	});

	const COL: Record<string, string> = {
		moon: '#9a9480',
		mercury: '#8d8577',
		venus: '#d2a63a',
		mars: '#d1583a',
		jupiter: '#b07b3e',
		saturn: '#5f8a3a',
		uranus: '#3aa6b8',
		neptune: '#3d63d1'
	};

	const curves: Series[] = $derived.by(() => {
		if (!night) return [];
		const times = night.curves.times.map((s: string) => t(s));
		return ['moon', 'venus', 'mars', 'jupiter', 'saturn', 'mercury']
			.filter((k) => night.curves[k].some((v: number) => v > 0))
			.map((k) => ({
				name: k[0].toUpperCase() + k.slice(1),
				colour: COL[k],
				width: k === 'moon' ? 3 : 2,
				dash: k === 'moon' ? '6 4' : undefined,
				points: times.map((tt: number, i: number) => [tt, night.curves[k][i] > -2 ? night.curves[k][i] : null])
			}));
	});

	const summary = $derived.by(() => {
		if (!night) return '';
		const w = night.windows;
		const astro = w.astronomical[0];
		const moonless = w.moonless;
		const moon = night.moon;
		if (!astro) {
			const naut = w.nautical[0];
			return naut
				? `No full darkness tonight: the Sun stays above −18°. The darkest stretch is nautical twilight from ${hm(naut.start)} to ${hm(naut.end)}.`
				: 'No real darkness tonight: twilight lasts all night at this time of year.';
		}
		const tw = night.twilight.astronomical;
		const hours = tw.dusk && tw.dawn ? (t(tw.dawn) - t(tw.dusk)) / 3600_000 : astro.hours;
		let s = `${hours.toFixed(1)} hours of full darkness, from ${hm(tw.dusk ?? astro.start)} to ${hm(tw.dawn ?? astro.end)}.`;
		const ml = moonless.reduce((a: number, b: any) => a + b.hours, 0);
		if (ml >= astro.hours - 0.2) s += ` The Moon is out of the way all night.`;
		else if (ml > 0.5) s += ` ${ml.toFixed(1)} of those hours are moonless (${moonless.map((m: any) => `${hm(m.start)}–${hm(m.end)}`).join(', ')}).`;
		else s += ` The ${moon.phase_name.toLowerCase()} (${Math.round(moon.illumination * 100)}% lit) is up throughout.`;
		const vis = night.planets.filter((p: any) => p.visible && p.mag < 3).map((p: any) => p.name);
		if (vis.length) s += ` Naked-eye planets: ${vis.join(', ')}.`;
		return s;
	});

	const condSeries: Series[] = $derived.by(() => {
		const h = cond?.hourly?.data;
		if (!h || !night) return [];
		const a = t(night.sunset) - 2 * 3600_000,
			b = t(night.sunrise) + 2 * 3600_000;
		const rows = h.filter((r: any) => t(r.time) >= a && t(r.time) <= b);
		return [
			{ name: 'Total', colour: '#6b7490', kind: 'area', points: rows.map((r: any) => [t(r.time), r.cloud_cover]) },
			{ name: 'Low', colour: '#b8323a', points: rows.map((r: any) => [t(r.time), r.cloud_cover_low]) },
			{ name: 'Mid', colour: '#c27a12', points: rows.map((r: any) => [t(r.time), r.cloud_cover_mid]) },
			{ name: 'High', colour: '#1e4a8c', points: rows.map((r: any) => [t(r.time), r.cloud_cover_high]) }
		];
	});

	const astroRows = $derived.by(() => {
		const d = cond?.astro?.data;
		if (!d || !night) return [];
		const a = t(night.sunset) - 3 * 3600_000,
			b = t(night.sunrise) + 3 * 3600_000;
		return d.filter((r: any) => t(r.time) >= a && t(r.time) <= b);
	});

	// 7Timer! cloud cover classes 1–9
	const CLOUD = ['', '0–6%', '6–19%', '19–31%', '31–44%', '44–56%', '56–69%', '69–81%', '81–94%', '94–100%'];
	const SEEING = ['', '<0.5″', '0.5–0.75″', '0.75–1″', '1–1.25″', '1.25–1.5″', '1.5–2″', '2–2.5″', '>2.5″'];
	const TRANSP = ['', '<0.3', '0.3–0.4', '0.4–0.5', '0.5–0.6', '0.6–0.7', '0.7–0.85', '0.85–1', '>1'];
	const scoreColour = (v: number, good: number, bad: number) => (v <= good ? 'var(--good)' : v >= bad ? 'var(--bad)' : 'var(--warn)');

	const tonightPasses = $derived.by(() => {
		if (!passes?.passes || !night) return [];
		const a = t(night.sunset),
			b = t(night.sunrise);
		return passes.passes.filter((p: any) => t(p.rise.time) >= a && t(p.rise.time) <= b);
	});
	// Stations always, then only passes that go right overhead: there can be 200 a night
	let allPasses = $state(false);
	const topPasses = $derived(allPasses ? tonightPasses : tonightPasses.filter((p: any) => p.norad === 25544 || p.norad === 48274 || (p.seen?.top ?? p.max).alt >= 75).slice(0, 12));
	let comets: CometRow[] = $state([]);

	const awColour: Record<string, string> = { green: 'var(--good)', yellow: '#d9b400', amber: 'var(--warn)', red: 'var(--bad)' };
	const awText: Record<string, string> = {
		green: 'No significant activity',
		yellow: 'Minor activity: aurora possible from northern Scotland with a camera',
		amber: 'Amber alert: aurora likely visible by eye from Scotland',
		red: 'Red alert: aurora likely visible by eye across the UK'
	};
</script>

<main class="page">
	<div class="page-head">
		<div>
			<h1>Tonight{place ? ` from ${place.name}` : ''}</h1>
			{#if night}<p class="date">{dayLong(night.date + 'T12:00:00Z')} into the following morning</p>{/if}
		</div>
		{#if night}
			<div class="times">
				<div class="stat"><span class="v">{hm(night.sunset)}</span><span class="l">Sunset</span></div>
				<div class="stat"><span class="v">{hm(night.twilight.astronomical.dusk)}</span><span class="l">Dark from</span></div>
				<div class="stat"><span class="v">{hm(night.twilight.astronomical.dawn)}</span><span class="l">Dark until</span></div>
				<div class="stat"><span class="v">{hm(night.sunrise)}</span><span class="l">Sunrise</span></div>
			</div>
		{/if}
	</div>

	{#if error}<p class="empty">{error}</p>{/if}

	{#if night}
		{#if score}<div class="scorewrap"><ScoreCard data={score} /></div>{/if}

		<p class="lede">{summary}</p>

		<section class="section">
			<h2>What's up, and when</h2>
			<div class="panel">
				<Chart series={curves} {bands} height={280} yMin={-5} yMax={70} yTicks={[0, 15, 30, 45, 60]} yFormat={(v) => `${Math.round(v)}°`} now={Date.now()} hlines={[{ y: 0, label: 'Horizon', colour: 'var(--muted)' }]} yLabel="Altitude" />
				<div class="legend">
					{#each curves as c}<span><i style:background={c.colour}></i>{c.name}</span>{/each}
					<span class="muted">Shading: twilight stages, darkest band is full darkness</span>
				</div>
			</div>
		</section>

		<section class="section grid g3">
			<div class="panel moon">
				<h3>The Moon</h3>
				<div class="moonrow">
					{#if moonImg?.data?.url}
						<img src={proxied(moonImg.data.url)} alt="The Moon's appearance tonight (NASA SVS)" width="110" height="110" />
					{:else}
						<MoonDisc phase={night.moon.phase} size={110} illum={night.moon.illumination} />
					{/if}
					<div>
						<p class="big">{night.moon.phase_name}</p>
						<p>{Math.round(night.moon.illumination * 100)}% lit, {night.moon.age_days?.toFixed(1)} days old</p>
						<p>Rises {hm(night.moon.rise)}, sets {hm(night.moon.set)}</p>
						<p class="muted">{km(night.moon.distance_km)} away, in {night.moon.constellation}</p>
					</div>
				</div>
			</div>

			<div class="panel">
				<h3>Aurora chance</h3>
				{#if aurora?.aurorawatch?.data}
					{@const s = aurora.aurorawatch.data.status}
					<p class="aw"><span class="dot" style:color={awColour[s]}></span><strong>AuroraWatch UK: {s}</strong></p>
					<p>{awText[s] ?? ''}</p>
				{:else}
					<p class="muted">AuroraWatch UK status unavailable{aurora?.aurorawatch?.error ? ' (source unreachable)' : ''}.</p>
				{/if}
				{#if aurora?.ovation?.probability_view_north !== null && aurora?.ovation?.probability_view_north !== undefined}
					<p>NOAA OVATION: {aurora.ovation.probability_view_north}% chance in the northern sky{aurora.ovation.oval_edge_lat ? `; oval edge near ${aurora.ovation.oval_edge_lat}°N` : ''}.</p>
				{/if}
				{#each cmes as c}
					<p class="cme"><strong>CME {c.glancing ? 'glancing blow' : 'arrival'} expected {dayHm(c.arrival)}</strong>, which can lift aurora chances.</p>
				{/each}
				<a href="/space-weather">Space weather details</a>
			</div>

			<div class="panel">
				<h3>Meteors</h3>
				{#if showers?.active?.length}
					{#each showers.active as s}
						<p>
							<strong>{s.name}</strong>
							{Math.abs(s.days_from_peak) < 1 ? 'peaking now' : s.days_from_peak < 0 ? `peak in ${Math.abs(s.days_from_peak).toFixed(0)} days` : `peaked ${s.days_from_peak.toFixed(0)} days ago`}, up to ~{s.zhr}/hour at peak under dark skies.
						</p>
					{/each}
				{:else if showers}
					<p class="muted">No major shower is active. Expect a handful of sporadic meteors an hour after midnight.</p>
				{/if}
			</div>
		</section>

		<section class="section">
			<h2>Observing conditions</h2>
			<div class="grid g2">
				<div class="panel">
					<h3>Cloud cover (Open-Meteo)</h3>
					{#if condSeries.length}
						<Chart series={condSeries} {bands} height={190} yMin={0} yMax={100} yTicks={[0, 50, 100]} yFormat={(v) => `${Math.round(v)}%`} now={Date.now()} />
						<div class="legend">{#each condSeries as c}<span><i style:background={c.colour}></i>{c.name}</span>{/each}</div>
					{:else}
						<p class="empty">{cond?.hourly?.error ? 'Cloud forecast unavailable: Open-Meteo could not be reached.' : 'Loading cloud forecast…'}</p>
					{/if}
				</div>
				<div class="panel">
					<h3>Seeing and transparency (7Timer! ASTRO)</h3>
					{#if astroRows.length}
						<table class="data">
							<thead><tr><th>Time</th><th>Cloud</th><th>Seeing</th><th>Transparency</th><th>Wind</th></tr></thead>
							<tbody>
								{#each astroRows as r}
									<tr>
										<td>{hm(r.time)}</td>
										<td style:color={scoreColour(r.cloud, 2, 6)}>{CLOUD[r.cloud] ?? '—'}</td>
										<td style:color={scoreColour(r.seeing, 3, 6)}>{SEEING[r.seeing] ?? '—'}</td>
										<td style:color={scoreColour(r.transparency, 3, 6)}>{TRANSP[r.transparency] ?? '—'} mag</td>
										<td>{r.wind}/8</td>
									</tr>
								{/each}
							</tbody>
						</table>
					{:else}
						<p class="empty">{cond?.astro?.error ? 'Seeing forecast unavailable: 7Timer! could not be reached.' : 'Loading seeing forecast…'}</p>
					{/if}
				</div>
			</div>
		</section>

		<section class="section">
			<h2>Planets</h2>
			<div class="panel flush">
				<table class="data">
					<thead>
						<tr><th>Planet</th><th>Magnitude</th><th>In</th><th>Rises</th><th>Highest</th><th>Sets</th>{#if night.local_horizon}<th>Clear of your horizon</th>{/if}<th>Best tonight</th><th></th></tr>
					</thead>
					<tbody>
						{#each night.planets as p}
							<tr class:dim={!p.visible}>
								<td><a href="/objects/{p.id}"><strong>{p.name}</strong></a></td>
								<td>{p.mag.toFixed(1)}</td>
								<td>{p.constellation}</td>
								<td>{hm(p.rise)}</td>
								<td>{hm(p.transit)} at {p.transit_alt.toFixed(0)}°</td>
								<td>{hm(p.set)}</td>
								{#if night.local_horizon}<td>{p.clear_from ? `${hm(p.clear_from)}–${hm(p.clear_until)}` : 'Hidden'}</td>{/if}
								<td>{p.visible ? `${hm(p.best_time)}, ${p.best_alt.toFixed(0)}° up` : p.elongation < 12 ? 'Too close to the Sun' : 'Below the horizon in darkness'}</td>
								<td><a href="/?focus={p.id}">Show</a></td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		</section>

		<section class="section">
			<h2>From your observing list</h2>
			{#if fromList.length}
				<div class="panel flush">
					<table class="data">
						<thead><tr><th>Object</th><th>Clear of your horizon</th><th>Highest in darkness</th><th>Good hours</th><th></th></tr></thead>
						<tbody>
							{#each fromList as { it, p }}
								<tr class:dim={!p || p.hours < 0.5}>
									<td><a href="/objects/{encodeURIComponent(it.id)}"><strong>{it.name}</strong></a></td>
									<td>{p?.clearFrom ? `${hm(p.clearFrom)}–${hm(p.clearUntil)}` : 'Not tonight'}</td>
									<td>{p?.bestTime ? `${p.bestAlt.toFixed(0)}° ${compass(p.bestAz)} at ${hm(p.bestTime)}` : '—'}</td>
									<td>{p ? p.hours.toFixed(1) : '0'} h</td>
									<td><a href="/?focus={encodeURIComponent(it.id)}">Show</a></td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{:else}
				<p class="empty">Star objects in the sky view or on their pages to build your observing list. They'll show here with where they sit tonight. <a href="/observing">Open your list</a></p>
			{/if}
		</section>

		<section class="section">
			<h2>Satellite passes you can see</h2>
			{#if tonightPasses.length > topPasses.length || allPasses}<p class="muted sub">{allPasses ? `All ${tonightPasses.length} passes.` : `Space stations and overhead passes, ${topPasses.length} of ${tonightPasses.length}.`} <button class="link" onclick={() => (allPasses = !allPasses)}>{allPasses ? 'Show the best' : 'Show all'}</button></p>{/if}
			{#if tonightPasses.length}
				<div class="panel flush">
					<table class="data">
						<thead><tr><th>Satellite</th><th>Starts</th><th>Highest</th><th>Ends</th><th>Brightness</th></tr></thead>
						<tbody>
							{#each topPasses as p}
								<tr>
									<td><strong>{p.name}</strong></td>
									<td>{hm((p.seen?.from ?? p.rise).time)} in the {compass((p.seen?.from ?? p.rise).az)}</td>
									<td>{hm((p.seen?.top ?? p.max).time)} at {Math.round((p.seen?.top ?? p.max).alt)}° {compass((p.seen?.top ?? p.max).az)}</td>
									<td>{p.seen?.enters_shadow ? `${hm(p.seen.until.time)}, fades into shadow` : `${hm(p.set.time)} in the ${compass(p.set.az)}`}</td>
									<td>{p.mag !== null ? `mag ${p.mag.toFixed(1)}` : '—'}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{:else}
				<p class="empty">{passes?.error ? 'Pass predictions need satellite orbits from CelesTrak, which could not be reached yet.' : passes ? 'No sunlit passes of space stations or the brightest satellites tonight.' : 'Working out passes…'}</p>
			{/if}
		</section>

		{#if comets.length}
			<section class="section">
				<h2>Comets</h2>
				<div class="panel flush">
					<table class="data">
						<thead><tr><th>Comet</th><th>Predicted magnitude</th><th>In</th><th>Best tonight</th><th></th></tr></thead>
						<tbody>
							{#each comets.slice(0, 5) as c}
								<tr class:dim={!c.best_time}>
									<td><a href="/comets#{c.id}"><strong>{c.name}</strong></a></td>
									<td>{c.mag.toFixed(1)}, {c.trend}</td>
									<td>{c.constellation}</td>
									<td>{c.best_time ? `${hm(c.best_time)}, ${c.best_alt?.toFixed(0)}° ${compass(c.best_az ?? 0)}` : 'Not up in darkness'}</td>
									<td><a href="/?focus={c.id}">Show</a></td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			</section>
		{/if}

		<section class="section">
			<h2>Deep-sky picks</h2>
			<p class="muted sub">Messier objects highest in the dark hours, ranked for brightness, altitude and moonlight.</p>
			<div class="targets">
				{#each night.targets as d}
					<a class="target" href="/objects/{d.id}">
						<span class="id">{d.id}</span>
						<span class="nm">{d.name || DSO_TYPES[d.type]}</span>
						<span class="muted">{DSO_TYPES[d.type] ?? d.type}, mag {d.mag}</span>
						<span>{d.best_alt}° at {hm(d.best_time)}</span>
					</a>
				{/each}
			</div>
		</section>
	{:else if !error}
		<p class="muted">Working out tonight's sky…</p>
	{/if}
</main>

<style>
	.date {
		color: var(--muted) !important;
	}
	.link {
		border: 0;
		background: none;
		padding: 0;
		color: var(--accent);
		text-decoration: underline;
	}
	.scorewrap {
		margin-bottom: 22px;
	}
	.times {
		display: flex;
		gap: 28px;
	}
	.lede {
		font-size: 1.2rem;
		max-width: 70ch;
		line-height: 1.55;
		margin: 0;
		padding-left: 16px;
		border-left: 3px solid var(--star);
	}
	.legend {
		display: flex;
		flex-wrap: wrap;
		gap: 14px;
		font-size: 0.82rem;
		margin-top: 8px;
	}
	.legend i {
		display: inline-block;
		width: 10px;
		height: 10px;
		border-radius: 50%;
		margin-right: 5px;
		vertical-align: -1px;
	}
	.panel h3 {
		margin-bottom: 10px;
	}
	.panel p {
		margin: 4px 0;
	}
	.moonrow {
		display: flex;
		gap: 16px;
		align-items: center;
	}
	.moonrow img {
		border-radius: 50%;
		background: #111;
	}
	.big {
		font-stretch: 115%;
		font-weight: 620;
		font-size: 1.15rem;
	}
	.cme {
		background: var(--star-soft);
		padding: 6px 10px;
		border-radius: var(--r-s);
	}
	.aw {
		display: flex;
		align-items: center;
		gap: 8px;
		text-transform: capitalize;
	}
	.flush {
		padding: 4px 8px;
		overflow-x: auto;
	}
	.sub {
		margin: -6px 0 14px;
	}
	.targets {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
		gap: 1px;
		background: var(--surface);
		box-shadow: inset 0 0 0 1px var(--rule);
		border: 1px solid var(--rule);
		border-radius: var(--r-m);
		overflow: hidden;
	}
	.target {
		background: var(--surface);
		outline: 1px solid var(--rule);
		padding: 14px 16px;
		display: flex;
		flex-direction: column;
		text-decoration: none;
		color: var(--ink);
		font-size: 0.88rem;
	}
	.target:hover {
		background: var(--accent-soft);
	}
	.target .id {
		font-stretch: 125%;
		font-weight: 700;
		font-size: 1.3rem;
		color: var(--accent);
	}
	.target .nm {
		font-weight: 560;
	}
	@media (max-width: 720px) {
		.times {
			gap: 16px;
		}
		.times .v {
			font-size: 1.3rem;
		}
	}
</style>
