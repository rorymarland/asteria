<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { api, send } from '$lib/api';
	import { app, prefs, savePrefs, type Place } from '$lib/state.svelte';
	import { age } from '$lib/format';

	let sources: any = $state(null);
	let form = $state({ id: '', name: '', lat: '', lon: '', elevation: '0', bortle: '', notes: '' });
	let msg = $state('');
	let timer: ReturnType<typeof setInterval>;

	async function loadSources() {
		sources = await api('/api/sources').catch(() => null);
	}
	onMount(() => {
		loadSources();
		timer = setInterval(loadSources, 30_000);
	});
	onDestroy(() => clearInterval(timer));

	function edit(p: Place) {
		form = { id: p.id, name: p.name, lat: String(p.lat), lon: String(p.lon), elevation: String(p.elevation ?? 0), bortle: p.bortle ? String(p.bortle) : '', notes: p.notes ?? '' };
	}

	function useGps() {
		msg = 'Finding your position…';
		navigator.geolocation?.getCurrentPosition(
			(pos) => {
				form.lat = pos.coords.latitude.toFixed(4);
				form.lon = pos.coords.longitude.toFixed(4);
				if (pos.coords.altitude) form.elevation = String(Math.round(pos.coords.altitude));
				msg = '';
			},
			() => (msg = 'Location unavailable. Browsers only share it over HTTPS.')
		);
	}

	async function save(e: Event) {
		e.preventDefault();
		msg = '';
		const lat = parseFloat(form.lat),
			lon = parseFloat(form.lon);
		if (!form.name.trim() || isNaN(lat) || isNaN(lon)) {
			msg = 'Give the place a name, latitude and longitude.';
			return;
		}
		try {
			await send('/api/locations', 'POST', {
				id: form.id || null,
				name: form.name.trim(),
				lat,
				lon,
				elevation: parseFloat(form.elevation) || 0,
				bortle: form.bortle ? Number(form.bortle) : null,
				notes: form.notes || null
			});
			app.places = await api('/api/locations');
			form = { id: '', name: '', lat: '', lon: '', elevation: '0', bortle: '', notes: '' };
			msg = 'Place saved.';
		} catch (err) {
			msg = `Couldn't save: ${err}`;
		}
	}

	async function remove(p: Place) {
		await send(`/api/locations/${p.id}`, 'DELETE');
		app.places = await api('/api/locations');
		if (prefs.placeId === p.id) {
			prefs.placeId = 'home';
			savePrefs();
		}
	}

	const STATE: Record<string, string> = { ok: 'Working', stale: 'Using cached data', error: 'Unreachable', idle: 'Not used yet' };
	const grouped = $derived.by(() => {
		const g: Record<string, any[]> = {};
		for (const s of sources?.sources ?? []) (g[s.category] ??= []).push(s);
		return Object.entries(g);
	});
</script>

<main class="page">
	<div class="page-head">
		<div>
			<h1>Settings</h1>
			<p>Observing places, display preferences and the status of every data source Asteria uses.</p>
		</div>
		{#if app.config}<span class="chip">Asteria {app.config.version}</span>{/if}
	</div>

	<section class="section grid g2">
		<div>
			<h2>Places</h2>
			<ul class="places">
				{#each app.places as p}
					<li class:on={prefs.placeId === p.id}>
						<div>
							<strong>{p.name}</strong>{#if p.home}<span class="chip">Home, from .env</span>{/if}
							<span class="muted">{p.lat.toFixed(4)}°, {p.lon.toFixed(4)}°, {p.elevation ?? 0} m{p.bortle ? `, Bortle ${p.bortle}` : ''}</span>
							{#if p.notes}<span class="muted">{p.notes}</span>{/if}
						</div>
						<div class="pa">
							<button class="btn" onclick={() => ((prefs.placeId = p.id), savePrefs())}>{prefs.placeId === p.id ? 'In use' : 'Use'}</button>
							{#if !p.home}
								<button class="btn" onclick={() => edit(p)}>Edit</button>
								<button class="btn" onclick={() => remove(p)}>Delete</button>
							{/if}
						</div>
					</li>
				{/each}
			</ul>
		</div>
		<form class="panel" onsubmit={save}>
			<h3>{form.id ? 'Edit place' : 'Add a place'}</h3>
			<label>Name <input bind:value={form.name} placeholder="Galloway Forest Dark Sky Park" /></label>
			<div class="two">
				<label>Latitude <input bind:value={form.lat} inputmode="decimal" placeholder="55.10" /></label>
				<label>Longitude <input bind:value={form.lon} inputmode="decimal" placeholder="-4.45" /></label>
			</div>
			<div class="two">
				<label>Elevation (m) <input bind:value={form.elevation} inputmode="numeric" /></label>
				<label
					>Bortle class
					<select bind:value={form.bortle}>
						<option value="">Unknown</option>
						{#each [1, 2, 3, 4, 5, 6, 7, 8, 9] as b}<option value={String(b)}>{b}{b === 1 ? ' (pristine)' : b === 9 ? ' (city centre)' : ''}</option>{/each}
					</select>
				</label>
			</div>
			<label>Notes <input bind:value={form.notes} placeholder="Parking, horizon, access" /></label>
			<div class="pa">
				<button class="btn primary" type="submit">{form.id ? 'Save changes' : 'Add place'}</button>
				<button class="btn" type="button" onclick={useGps}>Use my position</button>
			</div>
			{#if msg}<p class="muted">{msg}</p>{/if}
		</form>
	</section>

	<section class="section">
		<h2>Display</h2>
		<div class="panel prefs">
			<label>
				Theme
				<select bind:value={prefs.theme} onchange={savePrefs}>
					<option value="light">Light</option>
					<option value="dark">Dark</option>
					<option value="red">Night vision (red)</option>
				</select>
			</label>
			<label>
				Night vision brightness
				<input type="range" min="0.25" max="1" step="0.05" bind:value={prefs.nightBrightness} oninput={savePrefs} />
				{Math.round(prefs.nightBrightness * 100)}%. Press N anywhere to switch red mode on or off.
			</label>
			<label><input type="checkbox" bind:checked={prefs.refraction} onchange={savePrefs} /> Apply atmospheric refraction near the horizon</label>
			<label>
				Extra star depth
				<input type="range" min="-2" max="2" step="0.25" bind:value={prefs.magBoost} onchange={savePrefs} />
				{prefs.magBoost} mag
			</label>
		</div>
	</section>

	<section class="section">
		<h2>Data sources</h2>
		<p class="muted">Every live feed is cached on the server, so a source that goes down falls back to its last good response.</p>
		{#each grouped as [cat, list]}
			<h3 class="cat">{cat}</h3>
			<table class="data">
				<tbody>
					{#each list as s}
						<tr>
							<td class="st"><span class="dot" style:color={s.state === 'ok' ? 'var(--good)' : s.state === 'stale' ? 'var(--warn)' : s.state === 'error' ? 'var(--bad)' : 'var(--muted)'}></span>{STATE[s.state]}</td>
							<td><a href={s.url} target="_blank" rel="noopener">{s.name}</a>{#if s.error}<br /><span class="muted err">{s.error}</span>{/if}</td>
							<td class="muted">{s.last_ok ? `Updated ${age(s.last_ok)}` : ''}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		{/each}
		{#if sources?.computed}
			<h3 class="cat">Calculated on your server</h3>
			<table class="data">
				<tbody>
					{#each sources.computed as c}
						<tr><td class="st"><span class="dot" style:color="var(--good)"></span>Local</td><td><a href={c.url} target="_blank" rel="noopener">{c.name}</a></td><td class="muted">{c.detail}</td></tr>
					{/each}
				</tbody>
			</table>
		{/if}
		{#if app.config && !app.config.nasa_key}
			<p class="note">NASA feeds (APOD, DONKI) are using the shared DEMO_KEY, which allows about 50 requests a day. Set <code>NASA_API_KEY</code> in .env with a free key from api.nasa.gov for headroom.</p>
		{/if}
	</section>
</main>

<style>
	.places {
		list-style: none;
		padding: 0;
		margin: 0;
	}
	.places li {
		display: flex;
		justify-content: space-between;
		gap: 12px;
		padding: 12px 14px;
		border: 1px solid var(--rule);
		border-radius: var(--r-m);
		background: var(--surface);
		margin-bottom: 8px;
		flex-wrap: wrap;
	}
	.places li.on {
		border-color: var(--star);
		box-shadow: inset 3px 0 0 var(--star);
	}
	.places li > div:first-child {
		display: flex;
		flex-direction: column;
	}
	.places .chip {
		margin-left: 8px;
	}
	.pa {
		display: flex;
		gap: 6px;
		align-items: center;
		flex-wrap: wrap;
	}
	form label,
	.prefs label {
		display: flex;
		flex-direction: column;
		gap: 4px;
		font-size: 0.88rem;
		color: var(--ink-2);
		margin-bottom: 10px;
	}
	.prefs label:has(input[type='checkbox']) {
		flex-direction: row;
		align-items: center;
	}
	form input,
	form select,
	.prefs select {
		border: 1px solid var(--rule);
		background: var(--surface-2);
		border-radius: var(--r-s);
		padding: 8px 10px;
		color: var(--ink);
	}
	.two {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 10px;
	}
	form h3 {
		margin-bottom: 12px;
	}
	.cat {
		margin: 22px 0 4px;
	}
	.st {
		white-space: nowrap;
		width: 170px;
	}
	.st .dot {
		margin-right: 8px;
	}
	.err {
		font-size: 0.8rem;
	}
	.note {
		margin-top: 18px;
		padding: 12px 16px;
		background: var(--star-soft);
		border-radius: var(--r-m);
	}
</style>
