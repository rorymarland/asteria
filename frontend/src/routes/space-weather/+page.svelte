<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { api } from '$lib/api';
	import { app, currentPlace } from '$lib/state.svelte';
	import { dayHm, hm, relative, day } from '$lib/format';
	import Chart from '$lib/components/Chart.svelte';

	let sw: any = $state(null);
	let aurora: any = $state(null);
	let donki: any = $state(null);
	let imgTick = $state(Date.now());
	let openAlert: number | null = $state(null);
	let timer: ReturnType<typeof setInterval>;

	async function load() {
		const [a, b, c] = await Promise.allSettled([api('/api/spaceweather'), api('/api/aurora', {}, true), api('/api/donki')]);
		if (a.status === 'fulfilled') sw = a.value;
		if (b.status === 'fulfilled') aurora = b.value;
		if (c.status === 'fulfilled') donki = c.value;
	}

	onMount(() => {
		load();
		timer = setInterval(() => {
			load();
			imgTick = Date.now();
		}, 120_000);
	});
	onDestroy(() => clearInterval(timer));

	const t = (s: string) => Date.parse(s);
	const kpColour = (v: number) => (v >= 7 ? '#b8323a' : v >= 5 ? '#d9662b' : v >= 4 ? '#e3a43a' : '#2f7d5b');
	const kpObs = $derived((sw?.kp?.series ?? []).map((r: any) => [t(r.time), r.kp] as [number, number]));
	const kpFc = $derived((sw?.kp?.forecast ?? []).filter((r: any) => r.observed === 'predicted' || r.observed === 'estimated').map((r: any) => [t(r.time), r.kp] as [number, number]));

	const storm = (kp: number | null | undefined) =>
		kp === null || kp === undefined ? '—' : kp >= 9 ? 'G5 extreme storm' : kp >= 8 ? 'G4 severe storm' : kp >= 7 ? 'G3 strong storm' : kp >= 6 ? 'G2 moderate storm' : kp >= 5 ? 'G1 minor storm' : kp >= 4 ? 'Active' : 'Quiet';

	const awColour: Record<string, string> = { green: 'var(--good)', yellow: '#d9b400', amber: 'var(--warn)', red: 'var(--bad)' };
	const IMGS = [
		['sdo-193', 'Corona, 193 Å (SDO)'],
		['sdo-171', 'Coronal loops, 171 Å (SDO)'],
		['sdo-304', 'Chromosphere, 304 Å (SDO)'],
		['sdo-hmi', 'Sunspots, visible light (SDO HMI)'],
		['sdo-mag', 'Magnetogram (SDO HMI)'],
		['lasco-c3', 'Outer corona and CMEs (SOHO LASCO C3)'],
		['lasco-c2', 'Inner corona (SOHO LASCO C2)'],
		['ovation-north', 'Aurora forecast, north (NOAA OVATION)']
	];
	let broken = $state<Record<string, boolean>>({});

	const bzSeries = $derived((sw?.solar_wind?.imf ?? []).map((r: any) => [t(r.time), r.bz_gsm] as [number, number | null]));
	const speedSeries = $derived((sw?.solar_wind?.series ?? []).map((r: any) => [t(r.time), r.speed] as [number, number | null]));
	const xSeries = $derived((sw?.xray?.series ?? []).filter((r: any) => r.flux > 0).map((r: any) => [t(r.time), r.flux] as [number, number]));
	const ssn = $derived((sw?.sunspots ?? []).map((r: any) => [Date.parse(r.month + '-15'), r.ssn] as [number, number | null]));
	const ssnSm = $derived((sw?.sunspots ?? []).map((r: any) => [Date.parse(r.month + '-15'), r.smoothed] as [number, number | null]));

	const flareLetter = ['A', 'B', 'C', 'M', 'X'];
	// CMEs with a predicted arrival still ahead (or within the last 12 hours)
	const incoming = $derived(
		(donki?.data?.cmes ?? [])
			.filter((c: any) => c.arrival && Date.parse(c.arrival) > Date.now() - 12 * 3600_000)
			.sort((a: any, b: any) => Date.parse(a.arrival) - Date.parse(b.arrival))
	);
	const unavailable = $derived(sw && sw.kp.now === null && !sw.kp.series.length);
</script>

<main class="page">
	<div class="page-head">
		<div>
			<h1>Space weather</h1>
			<p>The Sun's activity right now, the solar wind reaching Earth, and what it means for aurora over {app.places.length ? currentPlace().name : 'the UK'}. Refreshes every two minutes.</p>
		</div>
		{#if sw?.fetched}<span class="chip">{sw.stale ? 'Showing last good data, ' : 'Updated '}{relative(sw.fetched * 1000)}</span>{/if}
	</div>

	{#if unavailable}
		<p class="empty">NOAA's Space Weather Prediction Center couldn't be reached, so live readings are missing. They'll appear as soon as the server can fetch them.</p>
	{/if}

	{#each incoming as c}
		<div class="incoming">
			<strong>CME {c.glancing ? 'glancing blow' : 'arrival'} predicted {dayHm(c.arrival)}</strong>
			<span>{relative(c.arrival)}. Launched {dayHm(c.start)} at {c.speed ? `${Math.round(c.speed)} km/s` : 'unknown speed'}. Arrivals can lift Kp and bring aurora within a day; check AuroraWatch UK when it lands.</span>
		</div>
	{/each}

	<section class="headline">
		<div class="big">
			<span class="l">Planetary K-index now</span>
			<span class="v" style:color={sw?.kp?.now != null ? kpColour(sw.kp.now) : 'var(--muted)'}>{sw?.kp?.now != null ? sw.kp.now.toFixed(1) : '—'}</span>
			<span class="s">{storm(sw?.kp?.now)}</span>
		</div>
		<div class="stat"><span class="v">{sw?.solar_wind?.speed != null ? Math.round(sw.solar_wind.speed) : '—'}</span><span class="l">Solar wind, km/s</span></div>
		<div class="stat"><span class="v">{sw?.solar_wind?.density != null ? sw.solar_wind.density.toFixed(1) : '—'}</span><span class="l">Density, p/cm³</span></div>
		<div class="stat">
			<span class="v" style:color={sw?.solar_wind?.bz != null && sw.solar_wind.bz < -5 ? 'var(--bad)' : undefined}>{sw?.solar_wind?.bz != null ? sw.solar_wind.bz.toFixed(1) : '—'}</span>
			<span class="l">Bz, nT (south is negative)</span>
		</div>
		<div class="stat"><span class="v">{sw?.xray?.class ?? '—'}</span><span class="l">X-ray flux now; 24 h max {sw?.xray?.max_class ?? '—'}</span></div>
		<div class="scales">
			{#each ['R', 'S', 'G'] as k}
				{@const v = sw?.scales?.[k]}
				<div class="scale" class:active={v && v.scale !== '0' && v.scale !== null}>
					<strong>{k}{v?.scale ?? '–'}</strong>
					<span>{k === 'R' ? 'Radio blackout' : k === 'S' ? 'Radiation storm' : 'Geomagnetic storm'}</span>
				</div>
			{/each}
		</div>
	</section>

	<section class="section grid g2">
		<div class="panel">
			<h3>Kp index, last week and forecast</h3>
			<Chart
				series={[
					{ name: 'Observed', colour: '#2f7d5b', kind: 'bar', points: kpObs, barColour: kpColour },
					{ name: 'Forecast', colour: '#9aa3bd', kind: 'bar', points: kpFc, barColour: (v) => kpColour(v) + '88' }
				]}
				height={210}
				yMin={0}
				yMax={9}
				yTicks={[0, 3, 5, 7, 9]}
				hlines={[{ y: 5, label: 'Storm level', colour: 'var(--warn)' }]}
				now={Date.now()}
			/>
		</div>
		<div class="panel">
			<h3>Aurora over {app.places.length ? currentPlace().name : 'you'}</h3>
			{#if aurora?.aurorawatch?.data}
				{@const aw = aurora.aurorawatch.data}
				<p class="aw"><span class="dot" style:color={awColour[aw.status]}></span> AuroraWatch UK status: <strong>{aw.status}</strong></p>
				{#if aw.activity?.length}
					<Chart
						series={[{ name: 'Disturbance', colour: '#1e4a8c', kind: 'bar', points: aw.activity.map((a: any) => [t(a.time), a.value]), barColour: (v) => (v >= (aw.thresholds.red ?? 200) ? '#b8323a' : v >= (aw.thresholds.amber ?? 100) ? '#d9662b' : v >= (aw.thresholds.yellow ?? 50) ? '#d9b400' : '#2f7d5b') }]}
						height={150}
						yMin={0}
						yFormat={(v) => `${Math.round(v)} nT`}
						hlines={[{ y: aw.thresholds.amber ?? 100, label: 'Amber', colour: 'var(--warn)' }]}
					/>
				{/if}
			{:else}
				<p class="muted">AuroraWatch UK is unavailable right now.</p>
			{/if}
			{#if aurora?.ovation && aurora.ovation.probability_view_north !== null}
				<p>NOAA OVATION gives a <strong>{aurora.ovation.probability_view_north}%</strong> chance of aurora in your northern sky, {aurora.ovation.probability_overhead ?? 0}% overhead.</p>
			{/if}
		</div>
	</section>

	<section class="section grid g2">
		<div class="panel">
			<h3>Solar wind speed</h3>
			<Chart series={[{ name: 'Speed', colour: '#c27a12', kind: 'area', points: speedSeries }]} height={180} yFormat={(v) => `${Math.round(v)}`} yLabel="km/s" />
		</div>
		<div class="panel">
			<h3>Interplanetary magnetic field, Bz</h3>
			<Chart series={[{ name: 'Bz', colour: '#1e4a8c', points: bzSeries }]} height={180} hlines={[{ y: 0, colour: 'var(--muted)' }]} yFormat={(v) => v.toFixed(0)} yLabel="nT" />
		</div>
		<div class="panel">
			<h3>GOES X-ray flux (flares)</h3>
			<Chart
				series={[{ name: 'Flux', colour: '#b8323a', points: xSeries }]}
				height={180}
				log
				yMin={1e-8}
				yMax={1e-3}
				yTicks={[1e-8, 1e-7, 1e-6, 1e-5, 1e-4]}
				yFormat={(v) => flareLetter[Math.round(Math.log10(v)) + 8] ?? v.toExponential(0)}
			/>
		</div>
		<div class="panel">
			<h3>Sunspot number, last three years</h3>
			<Chart series={[{ name: 'Monthly', colour: '#c9a227', kind: 'bar', points: ssn }, { name: 'Smoothed', colour: '#1b2340', points: ssnSm }]} height={180} yMin={0} />
		</div>
	</section>

	<section class="section">
		<h2>The Sun right now</h2>
		<div class="imgs">
			{#each IMGS as [k, label]}
				<figure>
					{#if !broken[k]}
						<img src="/api/img/{k}?t={Math.floor(imgTick / 600000)}" alt={label} loading="lazy" onerror={() => (broken[k] = true)} />
					{:else}
						<div class="noimg">Image unavailable</div>
					{/if}
					<figcaption>{label}</figcaption>
				</figure>
			{/each}
		</div>
	</section>

	<section class="section grid g2">
		<div>
			<h2>Coronal mass ejections</h2>
			{#if donki?.data?.cmes?.length}
				<ul class="list">
					{#each donki.data.cmes.slice(0, 8) as c}
						<li>
							<div class="lh"><strong>{dayHm(c.start)}</strong>{#if c.earth_directed}<span class="chip star">{c.glancing ? 'Glancing blow' : 'Earth-directed'}</span>{/if}</div>
							<span class="muted">{c.speed ? `${Math.round(c.speed)} km/s` : ''}{c.half_angle ? `, half-angle ${c.half_angle}°` : ''}{c.arrival ? `. Predicted arrival ${dayHm(c.arrival)}` : ''}</span>
							{#if c.note}<p>{c.note}</p>{/if}
						</li>
					{/each}
				</ul>
			{:else}
				<p class="empty">{donki?.error ? 'NASA DONKI could not be reached.' : 'No CMEs logged in the last two weeks.'}</p>
			{/if}
		</div>
		<div>
			<h2>Solar flares, last two weeks</h2>
			{#if donki?.data?.flares?.length}
				<table class="data">
					<thead><tr><th>Class</th><th>Peak</th><th>Region</th><th>Location</th></tr></thead>
					<tbody>
						{#each donki.data.flares.slice(0, 14) as f}
							<tr><td><strong style:color={f.class?.startsWith('X') ? 'var(--bad)' : f.class?.startsWith('M') ? 'var(--warn)' : undefined}>{f.class}</strong></td><td>{dayHm(f.peak)}</td><td>{f.region ?? '—'}</td><td>{f.location ?? '—'}</td></tr>
						{/each}
					</tbody>
				</table>
			{:else}
				<p class="empty">{donki?.error ? 'NASA DONKI could not be reached.' : 'No M or X flares logged recently.'}</p>
			{/if}
		</div>
	</section>

	<section class="section">
		<h2>NOAA alerts and warnings</h2>
		{#if sw?.alerts?.length}
			<ul class="list">
				{#each sw.alerts as a, i}
					<li>
						<button class="ab" onclick={() => (openAlert = openAlert === i ? null : i)}>
							<strong>{a.headline || a.id}</strong><span class="muted">{dayHm(a.issued)}</span>
						</button>
						{#if openAlert === i}<pre>{a.message}</pre>{/if}
					</li>
				{/each}
			</ul>
		{:else}
			<p class="empty">No alerts loaded.</p>
		{/if}
	</section>
</main>

<style>
	.incoming {
		display: flex;
		flex-direction: column;
		gap: 2px;
		padding: 14px 18px;
		margin-bottom: 14px;
		border-radius: var(--r-m);
		background: var(--star-soft);
		box-shadow: inset 4px 0 0 var(--star);
	}
	.headline {
		display: flex;
		flex-wrap: wrap;
		gap: 32px;
		align-items: end;
		padding: 22px 24px;
		background: var(--surface);
		border: 1px solid var(--rule);
		border-radius: var(--r-l);
	}
	.big {
		display: flex;
		flex-direction: column;
		padding-right: 32px;
		border-right: 1px solid var(--rule);
	}
	.big .v {
		font-stretch: 125%;
		font-size: 4.4rem;
		font-weight: 300;
		line-height: 1;
	}
	.big .l,
	.big .s {
		color: var(--muted);
		font-size: 0.88rem;
	}
	.big .s {
		color: var(--ink);
		font-weight: 600;
	}
	.scales {
		display: flex;
		gap: 8px;
		margin-left: auto;
	}
	.scale {
		display: flex;
		flex-direction: column;
		padding: 8px 12px;
		border-radius: var(--r-s);
		background: var(--surface-2);
		font-size: 0.78rem;
		color: var(--muted);
	}
	.scale strong {
		font-stretch: 125%;
		font-size: 1.3rem;
		color: var(--ink);
	}
	.scale.active {
		background: var(--star-soft);
	}
	.aw {
		display: flex;
		gap: 8px;
		align-items: center;
	}
	.panel h3 {
		margin-bottom: 8px;
	}
	.imgs {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
		gap: 14px;
	}
	figure {
		margin: 0;
	}
	figure img,
	.noimg {
		width: 100%;
		aspect-ratio: 1;
		object-fit: cover;
		border-radius: var(--r-m);
		background: #05070f;
		display: block;
	}
	.noimg {
		display: grid;
		place-items: center;
		color: #7f8aa8;
		font-size: 0.85rem;
	}
	figcaption {
		font-size: 0.82rem;
		color: var(--muted);
		margin-top: 6px;
	}
	.list {
		list-style: none;
		padding: 0;
		margin: 0;
	}
	.list li {
		padding: 10px 0;
		border-bottom: 1px solid var(--rule);
	}
	.list p {
		margin: 4px 0 0;
		font-size: 0.9rem;
		color: var(--ink-2);
	}
	.lh {
		display: flex;
		gap: 10px;
		align-items: center;
	}
	.ab {
		border: 0;
		background: none;
		padding: 0;
		display: flex;
		flex-direction: column;
		text-align: left;
		width: 100%;
	}
	pre {
		white-space: pre-wrap;
		font-size: 0.8rem;
		background: var(--surface-2);
		padding: 12px;
		border-radius: var(--r-s);
	}
	@media (max-width: 720px) {
		.big {
			border: 0;
			padding: 0;
		}
		.scales {
			margin-left: 0;
		}
	}
</style>
