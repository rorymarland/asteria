<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { api, proxied } from '$lib/api';
	import { dayHm, relative } from '$lib/format';

	let data: any = $state(null);
	let neo: any = $state(null);
	let now = $state(Date.now());
	let timer: ReturnType<typeof setInterval>;

	onMount(() => {
		api('/api/launches').then((r) => (data = r)).catch(() => (data = { launches: { error: 'unreachable' }, events: {} }));
		api('/api/neo').then((r) => (neo = r)).catch(() => {});
		timer = setInterval(() => (now = Date.now()), 1000);
	});
	onDestroy(() => clearInterval(timer));

	const launches = $derived((data?.launches?.data ?? []).filter((l: any) => Date.parse(l.net) > now - 3600_000));
	const next = $derived(launches[0]);

	function countdown(t: string): string {
		let s = Math.max(0, Math.floor((Date.parse(t) - now) / 1000));
		const d = Math.floor(s / 86400);
		s -= d * 86400;
		const h = Math.floor(s / 3600);
		s -= h * 3600;
		const m = Math.floor(s / 60);
		s -= m * 60;
		return `${d ? d + 'd ' : ''}${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
	}
	const statusColour: Record<string, string> = { Go: 'var(--good)', TBC: 'var(--warn)', TBD: 'var(--muted)', Hold: 'var(--bad)' };
</script>

<main class="page">
	<div class="page-head">
		<div>
			<h1>Spaceflight</h1>
			<p>Upcoming launches worldwide, dockings and spacewalks, asteroids passing close to Earth, and recent fireballs.</p>
		</div>
	</div>

	{#if next}
		<section class="hero">
			{#if next.image}<img src={proxied(next.image)} alt="" />{/if}
			<div class="hero-text">
				<span class="muted">Next launch</span>
				<h2>{next.name}</h2>
				<p class="count">T− {countdown(next.net)}</p>
				<p>{next.provider} · {next.location}</p>
				{#if next.description}<p class="desc">{next.description}</p>{/if}
				{#if next.video}<a class="btn primary" href={next.video} target="_blank" rel="noopener">Watch the webcast</a>{/if}
			</div>
		</section>
	{/if}

	<section class="section">
		<h2>Launch schedule</h2>
		{#if launches.length}
			<div class="panel flush">
				<table class="data">
					<thead><tr><th>When</th><th>Mission</th><th>Rocket</th><th>From</th><th>Orbit</th><th>Status</th></tr></thead>
					<tbody>
						{#each launches as l}
							<tr>
								<td>{dayHm(l.net)}<br /><span class="muted">{relative(l.net, now)}</span></td>
								<td><strong>{l.mission ?? l.name}</strong><br /><span class="muted">{l.provider}</span></td>
								<td>{l.rocket}</td>
								<td>{l.location}</td>
								<td>{l.orbit ?? '—'}</td>
								<td><span style:color={statusColour[l.status] ?? 'var(--ink)'}>{l.status_name ?? l.status}</span></td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{:else}
			<p class="empty">{data ? 'Launch schedule unavailable: The Space Devs Launch Library could not be reached.' : 'Loading launches…'}</p>
		{/if}
	</section>

	{#if data?.events?.data?.length}
		<section class="section">
			<h2>Dockings, spacewalks and other events</h2>
			<div class="grid g2">
				{#each data.events.data as e}
					<article class="panel ev">
						<span class="muted">{e.type} · {dayHm(e.date)}</span>
						<h3>{e.name}</h3>
						<p>{e.description}</p>
					</article>
				{/each}
			</div>
		</section>
	{/if}

	<section class="section">
		<h2>Asteroids passing Earth, next 60 days</h2>
		<p class="muted sub">Close approaches within 0.05 AU (about 19.5 lunar distances), from JPL's Small-Body Database.</p>
		{#if neo?.close_approaches?.data?.length}
			<div class="panel flush">
				<table class="data">
					<thead><tr><th>Object</th><th>Closest</th><th>Distance</th><th>Speed</th><th>Size</th></tr></thead>
					<tbody>
						{#each neo.close_approaches.data as a}
							<tr class:hi={a.dist_ld < 1}>
								<td><strong>{a.name}</strong></td>
								<td>{dayHm(a.time.replace(' ', 'T') + 'Z')}</td>
								<td>{a.dist_ld} LD<br /><span class="muted">{a.dist_km?.toLocaleString('en-GB')} km</span></td>
								<td>{a.v_rel?.toFixed(1)} km/s</td>
								<td>{a.diameter_m ? `${a.diameter_m.toLocaleString('en-GB')} m${a.diameter_estimated ? '*' : ''}` : '—'}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			<p class="muted sub">* Size estimated from absolute magnitude assuming 14% albedo. LD = lunar distance (384,400 km).</p>
		{:else}
			<p class="empty">{neo ? 'JPL close-approach data unavailable.' : 'Loading…'}</p>
		{/if}
	</section>

	{#if neo?.fireballs?.data?.length}
		<section class="section">
			<h2>Recent fireballs detected by US government sensors</h2>
			<div class="panel flush">
				<table class="data">
					<thead><tr><th>When</th><th>Where</th><th>Altitude</th><th>Speed</th><th>Impact energy</th></tr></thead>
					<tbody>
						{#each neo.fireballs.data as f}
							<tr>
								<td>{dayHm(f.time.replace(' ', 'T') + 'Z')}</td>
								<td>{f.lat != null ? `${f.lat.toFixed(1)}°, ${f.lon.toFixed(1)}°` : 'Unknown'}</td>
								<td>{f.alt_km != null ? `${f.alt_km} km` : '—'}</td>
								<td>{f.vel_kms != null ? `${f.vel_kms} km/s` : '—'}</td>
								<td>{f.energy_kt} kt TNT</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		</section>
	{/if}
</main>

<style>
	.hero {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr);
		background: var(--ink);
		color: var(--paper);
		border-radius: var(--r-l);
		overflow: hidden;
	}
	.hero img {
		width: 100%;
		height: 100%;
		max-height: 360px;
		object-fit: cover;
	}
	.hero-text {
		padding: 28px;
	}
	.hero-text h2 {
		font-size: 1.7rem;
		margin: 4px 0;
	}
	.count {
		font-stretch: 125%;
		font-size: 2.6rem;
		font-weight: 300;
		margin: 6px 0;
		color: var(--star);
	}
	.desc {
		opacity: 0.85;
		max-width: 60ch;
		font-size: 0.95rem;
	}
	.flush {
		padding: 4px 8px;
		overflow-x: auto;
	}
	.sub {
		margin: -6px 0 12px;
		font-size: 0.88rem;
	}
	tr.hi td {
		background: var(--star-soft);
	}
	.ev p {
		font-size: 0.9rem;
		color: var(--ink-2);
		margin: 6px 0 0;
	}
	@media (max-width: 720px) {
		.hero {
			grid-template-columns: 1fr;
		}
	}
</style>
