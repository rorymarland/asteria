<script lang="ts">
	import { tick } from 'svelte';
	import { loadComets, cometStore, type CometRow } from '$lib/sky/comets';
	import { app, prefs, currentPlace } from '$lib/state.svelte';
	import { hm, day, compass } from '$lib/format';
	import Chart, { type Series } from '$lib/components/Chart.svelte';

	let rows = $state<CometRow[] | null>(null);
	let failed = $state(false);
	const COL = ['#1e4a8c', '#2f7d5b', '#c27a12', '#8a4fc4', '#b8323a', '#3aa6b8'];

	$effect(() => {
		prefs.placeId;
		app.places.length;
		loadComets()
			.then(async (r) => {
				rows = r;
				failed = !cometStore.fetched;
				await tick();
				if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView({ block: 'center' });
			})
			.catch(() => (failed = true));
	});

	// The chart follows whichever comets get brightest over the next six months
	const best = $derived([...((rows ?? []) as CometRow[])].sort((a, b) => a.peak_mag - b.peak_mag).slice(0, 6));
	const series: Series[] = $derived(best.map((c, i) => ({ name: c.name, colour: COL[i], points: c.mag_curve.map((p) => [Date.parse(p.time), -p.mag] as [number, number]) })));
	const range = $derived.by(() => {
		const all = best.flatMap((c) => c.mag_curve.map((p) => p.mag));
		const lo = Math.floor(Math.min(...all, 8));
		const hi = Math.min(17, Math.ceil(Math.max(...all, 12)));
		return { min: -hi, max: -lo, ticks: Array.from({ length: Math.floor((hi - lo) / 2) + 1 }, (_, i) => -(lo + i * 2)) };
	});
	const need = (m: number) => (m < 5.5 ? 'Naked eye from a dark place' : m < 9 ? 'Binoculars' : m < 11.5 ? 'Small telescope, dark sky' : m < 13.5 ? 'Large telescope' : 'Cameras only');
	const place = $derived(app.places.length ? currentPlace() : null);
</script>

<main class="page">
	<div class="page-head">
		<div>
			<h1>Comets</h1>
			<p>Everything the Minor Planet Center predicts at magnitude 14 or brighter now, plus any due to become easier within six months. Lower numbers are brighter.</p>
		</div>
	</div>

	{#if rows?.length}
		<section class="section">
			<div class="panel flush">
				<table class="data">
					<thead><tr><th>Comet</th><th>Magnitude now</th><th>Brightest</th><th>You'd need</th><th>In</th><th>Best tonight{place ? ` from ${place.name}` : ''}</th><th></th></tr></thead>
					<tbody>
						{#each rows as c (c.id)}
							<tr id={c.id} class:dim={!c.best_time}>
								<td><strong>{c.name}</strong></td>
								<td>{c.mag.toFixed(1)}, {c.trend}</td>
								<td>{Math.abs(c.peak_mag - c.mag) < 0.15 ? 'About now' : `${c.peak_mag.toFixed(1)} around ${day(c.peak_time)}`}</td>
								<td>{need(c.mag)}</td>
								<td>{c.constellation}</td>
								<td>{c.best_time ? `${hm(c.best_time)}, ${c.best_alt?.toFixed(0)}° up in the ${compass(c.best_az ?? 0)}` : 'Not up in darkness'}</td>
								<td><a href="/?focus={c.id}">Show</a></td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			<p class="muted">Comets are famously unpredictable. The official formula is cautious for some of them, 2P/Encke included, and the glow is spread out, so a comet always looks fainter than a star of the same magnitude.</p>
		</section>
		<section class="section">
			<h2>The next six months</h2>
			<div class="panel">
				<Chart {series} height={260} yMin={range.min} yMax={range.max} yTicks={range.ticks} yFormat={(v) => `${Math.round(-v)}`} xDays now={Date.now()} yLabel="Predicted magnitude" />
				<div class="legend">{#each series as s}<span><i style:background={s.colour}></i>{s.name}</span>{/each}</div>
			</div>
		</section>
	{:else}
		<p class="empty">{failed ? 'Comet orbits could not be fetched from the Minor Planet Center. Asteria will try again shortly.' : rows ? 'No comets are within reach at the moment.' : 'Working out where the comets are…'}</p>
	{/if}
</main>

<style>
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
	}
	tr:target {
		background: var(--star-soft);
	}
</style>
