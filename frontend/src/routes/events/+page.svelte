<script lang="ts">
	import { api } from '$lib/api';
	import { app, prefs, currentPlace } from '$lib/state.svelte';
	import { hm, monthYear, localDateKey, relative } from '$lib/format';

	interface Ev {
		id: string;
		type: string;
		title: string;
		time: string;
		detail: string;
		importance: number;
		visible?: boolean;
		link?: string;
		body?: string;
		dark?: boolean;
		separation?: number;
		zhr?: number;
		moon_illumination?: number;
	}

	let astro: Ev[] = $state([]);
	let launches: Ev[] = $state([]);
	let neos: Ev[] = $state([]);
	let flights: Ev[] = $state([]);
	let loading = $state(true);
	let notes = $state<string[]>([]);

	const CATS: Record<string, { label: string; colour: string }> = {
		'moon-phase': { label: 'Moon phases', colour: '#8f8a78' },
		'lunar-apsis': { label: 'Perigee and apogee', colour: '#b5ad95' },
		eclipse: { label: 'Eclipses', colour: '#b8323a' },
		meteor: { label: 'Meteor showers', colour: '#c4508a' },
		planet: { label: 'Planets', colour: '#c27a12' },
		conjunction: { label: 'Conjunctions', colour: '#1e4a8c' },
		season: { label: 'Seasons', colour: '#2f7d5b' },
		launch: { label: 'Launches', colour: '#5b4fc4' },
		spaceflight: { label: 'Spaceflight', colour: '#3a8fb8' },
		neo: { label: 'Asteroid flybys', colour: '#6b7490' }
	};

	let on = $state<Record<string, boolean>>(Object.fromEntries(Object.keys(CATS).map((k) => [k, k !== 'lunar-apsis'])));
	let visibleOnly = $state(false);
	let highlights = $state(true);
	let horizon = $state(365);
	// Search
	let query = $state('');
	let body = $state('');
	let afterDark = $state(false);
	let maxSep = $state(4);
	let minZhr = $state(0);
	let moonFree = $state(false);
	let searchOpen = $state(false);
	const BODIES = ['Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune'];
	const activeSearch = $derived(!!query || !!body || afterDark || maxSep < 4 || minZhr > 0 || moonFree);
	function resetSearch() {
		query = '';
		body = '';
		afterDark = false;
		maxSep = 4;
		minZhr = 0;
		moonFree = false;
	}

	function pushNote(n: string) {
		if (!notes.includes(n)) notes = [...notes, n];
	}

	async function load() {
		loading = true;
		notes = [];
		const [ev, l, n] = await Promise.allSettled([api('/api/events', { days: 365 }, true), api('/api/launches'), api('/api/neo')]);
		if (ev.status === 'fulfilled') astro = ev.value.events;
		if (l.status === 'fulfilled') {
			const L = l.value.launches;
			if (L.data)
				launches = L.data.map((x: any) => ({
					id: `launch-${x.id}`,
					type: 'launch',
					title: `${x.rocket ?? 'Launch'}: ${x.mission ?? x.name}`,
					time: x.net,
					detail: [x.provider, x.location, x.orbit ? `to ${x.orbit}` : '', x.status_name].filter(Boolean).join(' · '),
					// crewed flights are highlights; routine launches show when highlights are off
					importance: /human|crew/i.test(`${x.mission_type ?? ''} ${x.name}`) || /shenzhou|soyuz ms|crew dragon|starliner/i.test(x.name) ? 3 : 1
				}));
			else pushNote('Launch schedule unavailable (Launch Library 2 could not be reached).');
			const E = l.value.events;
			if (E.data)
				flights = E.data.map((x: any) => ({
					id: `sf-${x.id}`,
					type: 'spaceflight',
					title: x.name,
					time: x.date,
					detail: x.type ? `${x.type}. ${(x.description ?? '').slice(0, 220)}` : (x.description ?? '').slice(0, 220),
					importance: 2
				}));
		}
		if (n.status === 'fulfilled') {
			const C = n.value.close_approaches;
			if (C.data)
				neos = C.data
					.filter((x: any) => x.dist_ld < 5 || (x.diameter_m ?? 0) > 100)
					.map((x: any) => ({
						id: `neo-${x.des}-${x.time}`,
						type: 'neo',
						title: `Asteroid ${x.name} passes Earth`,
						time: new Date(x.time.replace(' ', 'T') + 'Z').toISOString(),
						detail: `${x.dist_ld} lunar distances (${x.dist_km?.toLocaleString('en-GB')} km), ${x.v_rel?.toFixed(1)} km/s, about ${x.diameter_m} m across${x.diameter_estimated ? ' (estimated)' : ''}.`,
						importance: x.dist_ld < 1 ? 3 : 1
					}));
			else pushNote('Asteroid close approaches unavailable (JPL could not be reached).');
		}
		loading = false;
	}

	$effect(() => {
		prefs.placeId;
		app.places.length;
		load();
	});

	const all = $derived(
		[...astro, ...launches, ...neos, ...flights]
			.filter((e) => e.time && on[e.type])
			.filter((e) => !visibleOnly || e.visible !== false)
			.filter((e) => !highlights || (e.importance >= 2 && e.visible !== false))
			.filter((e) => !query || `${e.title} ${e.detail}`.toLowerCase().includes(query.toLowerCase()))
			.filter((e) => !body || e.title.includes(body) || e.body === body.toLowerCase())
			.filter((e) => !afterDark || e.dark === true)
			.filter((e) => e.type !== 'conjunction' || e.separation === undefined || e.separation <= maxSep)
			.filter((e) => e.type !== 'meteor' || ((e.zhr ?? 0) >= minZhr && (!moonFree || (e.moon_illumination ?? 1) <= 0.4)))
			.filter((e) => Date.parse(e.time) >= Date.now() - 86400_000 && Date.parse(e.time) <= Date.now() + horizon * 86400_000)
			.sort((a, b) => Date.parse(a.time) - Date.parse(b.time))
	);

	const months = $derived.by(() => {
		const out: { key: string; label: string; items: Ev[] }[] = [];
		for (const e of all) {
			const k = localDateKey(e.time).slice(0, 7);
			let m = out.find((x) => x.key === k);
			if (!m) out.push((m = { key: k, label: monthYear(e.time), items: [] }));
			m.items.push(e);
		}
		return out;
	});

	const next = $derived(all.find((e) => e.importance >= 3 && Date.parse(e.time) > Date.now()));

	function dayNum(t: string) {
		return new Intl.DateTimeFormat('en-GB', { day: 'numeric', timeZone: app.config?.timezone ?? 'Europe/London' }).format(new Date(t));
	}
	function wd(t: string) {
		return new Intl.DateTimeFormat('en-GB', { weekday: 'short', timeZone: app.config?.timezone ?? 'Europe/London' }).format(new Date(t));
	}

	function ics(e: Ev) {
		const d = new Date(e.time);
		const f = (x: Date) => x.toISOString().replace(/[-:]/g, '').replace(/\.\d+/, '');
		const end = new Date(d.getTime() + 3600_000);
		const body = [
			'BEGIN:VCALENDAR',
			'VERSION:2.0',
			'PRODID:-//Asteria//EN',
			'BEGIN:VEVENT',
			`UID:${e.id}@asteria`,
			`DTSTAMP:${f(new Date())}`,
			`DTSTART:${f(d)}`,
			`DTEND:${f(end)}`,
			`SUMMARY:${e.title.replace(/[,;]/g, ' ')}`,
			`DESCRIPTION:${e.detail.replace(/[,;\n]/g, ' ')}`,
			`LOCATION:${currentPlace().name}`,
			'END:VEVENT',
			'END:VCALENDAR'
		].join('\r\n');
		const a = document.createElement('a');
		a.href = URL.createObjectURL(new Blob([body], { type: 'text/calendar' }));
		a.download = `${e.title.replace(/[^a-zA-Z0-9 ]/g, '').slice(0, 40) || 'event'}.ics`;
		a.click();
	}

	function skyLink(e: Ev): string | null {
		if (['eclipse', 'meteor', 'planet', 'conjunction', 'moon-phase'].includes(e.type)) return `/?t=${encodeURIComponent(e.time)}`;
		return null;
	}
</script>

<main class="page">
	<div class="page-head">
		<div>
			<h1>Events</h1>
			<p>Eclipses, meteor showers, planetary alignments, Moon phases, launches and asteroid flybys for the year ahead, worked out for {app.places.length ? currentPlace().name : 'your location'}.</p>
		</div>
		{#if next}
			<div class="next">
				<span class="muted">Next highlight</span>
				<strong>{next.title}</strong>
				<span>{relative(next.time)}</span>
			</div>
		{/if}
	</div>

	<div class="filters">
		{#each Object.entries(CATS) as [k, c]}
			<button class="chip" class:on={on[k]} onclick={() => (on[k] = !on[k])}><span class="dot" style:color={on[k] ? 'currentColor' : c.colour}></span>{c.label}</button>
		{/each}
	</div>
	<div class="search">
		<input type="search" placeholder="Search events: Perseids, eclipse, Jupiter…" bind:value={query} aria-label="Search events" />
		<button class="btn" class:primary={searchOpen || activeSearch} onclick={() => (searchOpen = !searchOpen)} aria-expanded={searchOpen}>Refine{activeSearch ? ' (on)' : ''}</button>
	</div>
	{#if searchOpen}
		<div class="panel refine">
			<label>
				Involving
				<select bind:value={body}>
					<option value="">Anything</option>
					{#each BODIES as b}<option value={b}>{b}</option>{/each}
				</select>
			</label>
			<label><input type="checkbox" bind:checked={afterDark} /> Happens after dark here</label>
			<label>
				Conjunctions closer than
				<input type="range" min="0.25" max="4" step="0.25" bind:value={maxSep} />
				<span class="num">{maxSep}°</span>
			</label>
			<label>
				Meteor showers with at least
				<select bind:value={minZhr}>
					<option value={0}>any rate</option>
					<option value={15}>15 an hour</option>
					<option value={50}>50 an hour</option>
					<option value={100}>100 an hour</option>
				</select>
			</label>
			<label><input type="checkbox" bind:checked={moonFree} /> Meteor peaks with little moonlight</label>
			{#if activeSearch}<button class="btn" onclick={resetSearch}>Clear search</button>{/if}
		</div>
	{/if}

	<div class="filters">
		<label><input type="checkbox" bind:checked={highlights} /> Highlights only</label>
		<label><input type="checkbox" bind:checked={visibleOnly} /> Visible from here</label>
		<label>
			Show
			<select bind:value={horizon}>
				<option value={30}>next 30 days</option>
				<option value={90}>next 3 months</option>
				<option value={365}>next 12 months</option>
			</select>
		</label>
	</div>
	{#each notes as n}<p class="muted note">{n}</p>{/each}

	{#if loading && !astro.length}
		<p class="muted">Calculating a year of events…</p>
	{/if}

	{#each months as m}
		<section class="month">
			<h2>{m.label}</h2>
			<ol>
				{#each m.items as e}
					<li class="ev" class:hi={e.importance >= 3} class:past={Date.parse(e.time) < Date.now()}>
						<div class="when">
							<span class="d">{dayNum(e.time)}</span>
							<span class="w">{wd(e.time)}</span>
						</div>
						<div class="bar" style:background={CATS[e.type]?.colour}></div>
						<div class="what">
							<h3>{e.title}</h3>
							<p>{e.detail}</p>
							<div class="meta">
								<span>{hm(e.time)}</span>
								<span>{CATS[e.type]?.label}</span>
								{#if e.visible === true}<span class="vis">Visible from here</span>{/if}
								{#if e.visible === false}<span class="muted">Not visible from here</span>{/if}
							</div>
						</div>
						<div class="act">
							{#if skyLink(e)}<a class="btn" href={skyLink(e)}>See sky</a>{/if}
							<button class="btn" onclick={() => ics(e)}>Add to calendar</button>
						</div>
					</li>
				{/each}
			</ol>
		</section>
	{:else}
		{#if !loading}<p class="empty">No events match these filters.</p>{/if}
	{/each}
</main>

<style>
	.next {
		display: flex;
		flex-direction: column;
		padding: 12px 16px;
		background: var(--star-soft);
		border-radius: var(--r-m);
		max-width: 360px;
	}
	.search {
		display: flex;
		gap: 8px;
		margin-bottom: 12px;
	}
	.search input {
		flex: 1;
		border: 1px solid var(--rule);
		background: var(--surface);
		border-radius: var(--r-s);
		padding: 9px 12px;
		color: var(--ink);
	}
	.refine {
		display: flex;
		flex-wrap: wrap;
		gap: 10px 22px;
		align-items: center;
		margin-bottom: 12px;
		font-size: 0.9rem;
	}
	.refine label {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.refine select {
		border: 1px solid var(--rule);
		background: var(--surface-2);
		border-radius: var(--r-s);
		padding: 4px 6px;
		color: var(--ink);
	}
	.filters {
		display: flex;
		flex-wrap: wrap;
		gap: 8px 16px;
		margin-bottom: 12px;
		align-items: center;
		font-size: 0.92rem;
	}
	.filters .chip {
		cursor: pointer;
	}
	.filters select {
		border: 1px solid var(--rule);
		background: var(--surface);
		border-radius: var(--r-s);
		padding: 3px 6px;
	}
	.note {
		margin: 4px 0;
		font-size: 0.88rem;
	}
	.month {
		margin-top: 36px;
	}
	.month h2 {
		font-size: 1.6rem;
		padding-bottom: 8px;
		border-bottom: 2px solid var(--ink);
	}
	ol {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	.ev {
		display: grid;
		grid-template-columns: 64px 4px 1fr auto;
		gap: 16px;
		padding: 14px 0;
		border-bottom: 1px solid var(--rule);
		align-items: start;
	}
	.ev.past {
		opacity: 0.55;
	}
	.when {
		display: flex;
		flex-direction: column;
		align-items: flex-end;
	}
	.when .d {
		font-stretch: 125%;
		font-size: 1.9rem;
		font-weight: 300;
		line-height: 1;
	}
	.ev.hi .when .d {
		font-weight: 650;
	}
	.when .w {
		color: var(--muted);
		font-size: 0.82rem;
	}
	.bar {
		width: 4px;
		align-self: stretch;
		border-radius: 2px;
	}
	.what h3 {
		font-stretch: 100%;
		font-size: 1.02rem;
	}
	.ev.hi .what h3 {
		font-stretch: 115%;
		font-size: 1.12rem;
	}
	.what p {
		margin: 3px 0 6px;
		color: var(--ink-2);
		font-size: 0.92rem;
		max-width: 75ch;
	}
	.meta {
		display: flex;
		flex-wrap: wrap;
		gap: 12px;
		font-size: 0.82rem;
		color: var(--muted);
	}
	.vis {
		color: var(--good);
		font-weight: 600;
	}
	.act {
		display: flex;
		gap: 6px;
	}
	.act .btn {
		font-size: 0.8rem;
		text-decoration: none;
		color: var(--ink);
		white-space: nowrap;
	}
	@media (max-width: 720px) {
		.ev {
			grid-template-columns: 44px 4px 1fr;
		}
		.act {
			grid-column: 3;
		}
		.when .d {
			font-size: 1.5rem;
		}
	}
</style>
