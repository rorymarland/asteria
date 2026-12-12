<script lang="ts">
	import { onMount } from 'svelte';
	import { api } from '$lib/api';
	import { app, currentPlace } from '$lib/state.svelte';
	import { hm, dayHm, compass } from '$lib/format';
	import { DSO_TYPES } from '$lib/sky/catalog';
	import {
		observing,
		loadObserving,
		toggleList,
		addLog,
		removeLog,
		loadHorizon,
		combined,
		placementTonight,
		type Placement
	} from '$lib/observing.svelte';

	let profile: number[] | null = $state(null);
	let score: any = $state(null);
	let showForm = $state(false);
	let msg = $state('');
	let form = $state({ object_id: '', name: '', when: '', rating: 0, seeing: 0, equipment: '', notes: '' });

	function localNowInput() {
		const d = new Date(Date.now() - new Date().getTimezoneOffset() * 60000);
		return d.toISOString().slice(0, 16);
	}

	onMount(() => {
		loadObserving(true);
		loadHorizon().then((h) => (profile = combined(h)));
		api('/api/score', { bortle: currentPlace().bortle ?? undefined }, true)
			.then((r) => (score = r))
			.catch(() => {});
	});

	// Evening start: now, or the coming sunset if it is daytime
	const rows = $derived.by(() => {
		const start = Date.now();
		return observing.list
			.map((it) => ({ it, p: placementTonight(it, profile, start) as Placement | null }))
			.sort((a, b) => (b.p?.hours ?? -1) - (a.p?.hours ?? -1) || (b.p?.bestAlt ?? -90) - (a.p?.bestAlt ?? -90));
	});

	function logFor(id: string) {
		return observing.log.filter((l) => l.object_id === id);
	}

	function startLog(it?: { id: string; name: string }) {
		form = { object_id: it?.id ?? '', name: it?.name ?? '', when: localNowInput(), rating: 0, seeing: 0, equipment: form.equipment, notes: '' };
		showForm = true;
		msg = '';
	}

	async function submit(e: Event) {
		e.preventDefault();
		if (!form.name.trim()) {
			msg = 'Say what you observed.';
			return;
		}
		const tonight = score?.nights?.[0];
		const t = form.when ? new Date(form.when).getTime() / 1000 : undefined;
		const hour = tonight?.hours?.find((h: any) => Math.abs(Date.parse(h.time) / 1000 - (t ?? Date.now() / 1000)) < 1800);
		try {
			await addLog({
				object_id: form.object_id || null,
				name: form.name.trim(),
				time: t,
				place: currentPlace().name,
				rating: form.rating || null,
				seeing: form.seeing || null,
				equipment: form.equipment || null,
				notes: form.notes || null,
				score: hour?.score ?? tonight?.score ?? null,
				cloud: hour?.cloud ?? null
			});
			showForm = false;
			msg = 'Logged.';
		} catch (err) {
			msg = `Couldn't save: ${err}`;
		}
	}

	const kindLabel = (it: { kind: string; id: string }) =>
		it.kind === 'dso' ? 'Deep-sky object' : it.kind === 'planet' ? 'Planet' : it.kind === 'moon' ? 'Moon' : it.kind === 'constellation' ? 'Constellation' : 'Star';
</script>

<main class="page">
	<div class="page-head">
		<div>
			<h1>Observing</h1>
			<p>Your list of things to find, ranked by how well placed they are tonight from {app.places.length ? currentPlace().name : 'here'}, and a log of what you've seen.</p>
		</div>
		<button class="btn primary" onclick={() => startLog()}>Log an observation</button>
	</div>

	{#if showForm}
		<form class="panel logform" onsubmit={submit}>
			<h3>Log an observation</h3>
			<div class="two">
				<label>What <input bind:value={form.name} placeholder="M42 Orion Nebula" /></label>
				<label>When <input type="datetime-local" bind:value={form.when} /></label>
			</div>
			<div class="two">
				<label>
					How was it?
					<span class="stars" role="radiogroup" aria-label="Rating">
						{#each [1, 2, 3, 4, 5] as n}
							<button type="button" class:on={form.rating >= n} onclick={() => (form.rating = n)} aria-label="{n} of 5">★</button>
						{/each}
					</span>
				</label>
				<label>
					Seeing
					<select bind:value={form.seeing}>
						<option value={0}>Not noted</option>
						<option value={1}>1, very poor</option>
						<option value={2}>2, poor</option>
						<option value={3}>3, average</option>
						<option value={4}>4, good</option>
						<option value={5}>5, excellent</option>
					</select>
				</label>
			</div>
			<label>Equipment <input bind:value={form.equipment} placeholder="Naked eye, 10×50 binoculars…" /></label>
			<label>Notes <textarea rows="3" bind:value={form.notes} placeholder="What you saw, how it looked, anything to remember"></textarea></label>
			<div class="pa">
				<button class="btn primary" type="submit">Save to log</button>
				<button class="btn" type="button" onclick={() => (showForm = false)}>Cancel</button>
			</div>
			{#if msg}<p class="muted">{msg}</p>{/if}
		</form>
	{:else if msg}
		<p class="muted">{msg}</p>
	{/if}

	<section class="section">
		<h2>Your list</h2>
		{#if rows.length}
			<div class="panel flush">
				<table class="data">
					<thead><tr><th>Object</th><th>Clear of your horizon</th><th>Highest in darkness</th><th>Good hours</th><th>Seen</th><th></th></tr></thead>
					<tbody>
						{#each rows as { it, p }}
							{@const seen = logFor(it.id)}
							<tr class:dim={!p || p.hours < 0.5}>
								<td><a href="/objects/{encodeURIComponent(it.id)}"><strong>{it.name}</strong></a><br /><span class="muted">{kindLabel(it)}</span></td>
								<td>{p?.clearFrom ? `${hm(p.clearFrom)}–${hm(p.clearUntil)}` : 'Not in the next night'}</td>
								<td>{p?.bestTime ? `${p.bestAlt.toFixed(0)}° ${compass(p.bestAz)} at ${hm(p.bestTime)}` : '—'}</td>
								<td>{p ? `${p.hours.toFixed(1)} h` : '—'}</td>
								<td>{seen.length ? `${seen.length}×` : 'Not yet'}</td>
								<td>
									<div class="acts">
										<a class="btn" href="/?focus={encodeURIComponent(it.id)}">Show</a>
										<button class="btn" onclick={() => startLog(it)}>Log</button>
										<button class="btn" onclick={() => toggleList(it)} aria-label="Remove {it.name} from list">Remove</button>
									</div>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			<p class="muted small">"Good hours" counts time in full or nautical darkness with the object at least 15° up and clear of your skyline{profile ? ', including trees and buildings you have marked' : ''}.</p>
		{:else}
			<p class="empty">Your list is empty. Tap an object in the sky view, or open its page, and choose "Add to list".</p>
		{/if}
	</section>

	<section class="section">
		<h2>Log</h2>
		{#if observing.log.length}
			<ol class="log">
				{#each observing.log as l}
					<li>
						<div class="when">{dayHm(l.time * 1000)}</div>
						<div class="what">
							<h3>{l.name}{#if l.rating}<span class="rating" aria-label="{l.rating} of 5">{'★'.repeat(l.rating)}</span>{/if}</h3>
							<p class="meta">
								{[l.place, l.equipment, l.seeing ? `seeing ${l.seeing}/5` : '', l.score !== null && l.score !== undefined ? `score ${l.score}` : '', l.cloud !== null && l.cloud !== undefined ? `cloud ${l.cloud}%` : ''].filter(Boolean).join(', ')}
							</p>
							{#if l.notes}<p>{l.notes}</p>{/if}
						</div>
						<button class="btn del" onclick={() => removeLog(l.id)} aria-label="Delete log entry">Delete</button>
					</li>
				{/each}
			</ol>
		{:else}
			<p class="empty">Nothing logged yet. After a session, log what you saw; tonight's score and cloud are saved with it.</p>
		{/if}
	</section>
</main>

<style>
	.flush {
		padding: 4px 8px;
		overflow-x: auto;
	}
	.acts {
		display: flex;
		gap: 6px;
		white-space: nowrap;
	}
	.acts .btn {
		text-decoration: none;
		color: var(--ink);
		font-size: 0.82rem;
	}
	.small {
		font-size: 0.85rem;
	}
	.logform {
		display: grid;
		gap: 10px;
		margin-bottom: 10px;
	}
	.logform label {
		display: flex;
		flex-direction: column;
		gap: 4px;
		font-size: 0.88rem;
		color: var(--ink-2);
	}
	.logform input,
	.logform select,
	.logform textarea {
		border: 1px solid var(--rule);
		background: var(--surface-2);
		border-radius: var(--r-s);
		padding: 8px 10px;
		color: var(--ink);
		font: inherit;
	}
	.two {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 10px;
	}
	.stars {
		display: flex;
		gap: 2px;
	}
	.stars button {
		border: 0;
		background: none;
		font-size: 1.4rem;
		color: var(--rule);
		padding: 0 2px;
	}
	.stars button.on {
		color: var(--star);
	}
	.pa {
		display: flex;
		gap: 8px;
	}
	.log {
		list-style: none;
		padding: 0;
		margin: 0;
	}
	.log li {
		display: grid;
		grid-template-columns: 150px 1fr auto;
		gap: 16px;
		padding: 14px 0;
		border-bottom: 1px solid var(--rule);
	}
	.log .when {
		color: var(--muted);
		font-size: 0.9rem;
	}
	.log h3 {
		font-stretch: 100%;
	}
	.rating {
		color: var(--star);
		margin-left: 8px;
		letter-spacing: 1px;
	}
	.log p {
		margin: 4px 0 0;
		max-width: 70ch;
	}
	.meta {
		color: var(--muted);
		font-size: 0.85rem;
	}
	.del {
		align-self: start;
		font-size: 0.8rem;
	}
	@media (max-width: 720px) {
		.two {
			grid-template-columns: 1fr;
		}
		.log li {
			grid-template-columns: 1fr auto;
		}
		.log .when {
			grid-column: 1 / -1;
		}
	}
</style>
