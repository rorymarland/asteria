<script lang="ts">
	import { onMount } from 'svelte';
	import { api, proxied } from '$lib/api';
	import { dayLong } from '$lib/format';

	let apod: any = $state(null);
	let epic: any = $state(null);
	let broken = $state<Record<string, boolean>>({});

	onMount(() => {
		api('/api/apod').then((r) => (apod = r)).catch(() => {});
		api('/api/epic').then((r) => (epic = r)).catch(() => {});
	});

	const LIVE = [
		['sdo-hmi', 'The Sun in visible light, with today’s sunspots', 'NASA SDO'],
		['sdo-193', 'The solar corona at 1.5 million °C', 'NASA SDO'],
		['lasco-c3', 'A 30-solar-radius view for coronal mass ejections', 'ESA/NASA SOHO'],
		['suvi-195', 'Extreme ultraviolet Sun', 'NOAA GOES SUVI'],
		['aurora-tonight', 'How far south aurora may be seen tonight', 'NOAA SWPC']
	];
</script>

<main class="page">
	<div class="page-head">
		<div>
			<h1>Images</h1>
			<p>Today's astronomy picture, Earth from a million miles away, and the latest views of the Sun.</p>
		</div>
	</div>

	<section class="apod">
		{#if apod?.data}
			{@const a = apod.data}
			<div class="media">
				{#if a.media_type === 'image'}
					<img src={proxied(a.url)} alt={a.title} />
				{:else if a.thumbnail_url}
					<a href={a.url} target="_blank" rel="noopener"><img src={proxied(a.thumbnail_url)} alt={a.title} /></a>
				{:else}
					<a class="btn" href={a.url} target="_blank" rel="noopener">Open today's video</a>
				{/if}
			</div>
			<div class="txt">
				<span class="muted">Astronomy Picture of the Day · {dayLong(a.date + 'T12:00:00Z')}</span>
				<h2>{a.title}</h2>
				{#if a.copyright}<p class="muted">Image: {a.copyright.trim()}</p>{/if}
				<p class="exp">{a.explanation}</p>
				{#if a.hdurl}<a href={a.hdurl} target="_blank" rel="noopener">Full-resolution image</a>{/if}
			</div>
		{:else}
			<p class="empty">{apod?.error ? 'NASA APOD could not be reached. Add a free NASA API key in .env for a higher rate limit.' : 'Loading today’s picture…'}</p>
		{/if}
	</section>

	<section class="section grid g2">
		<figure class="panel">
			<h3>Earth today (NASA EPIC, DSCOVR)</h3>
			{#if epic?.data}
				<img class="round" src={proxied(epic.data.url)} alt="The sunlit face of Earth photographed by the DSCOVR spacecraft" />
				<figcaption class="muted">{epic.data.caption} Taken {epic.data.date} UTC.</figcaption>
			{:else}
				<p class="empty">{epic?.error ? 'EPIC images unavailable.' : 'Loading…'}</p>
			{/if}
		</figure>
		<div class="live">
			{#each LIVE as [k, label, src]}
				<figure>
					{#if !broken[k]}
						<img src="/api/img/{k}" alt={label} loading="lazy" onerror={() => (broken[k] = true)} />
					{:else}
						<div class="noimg">Unavailable</div>
					{/if}
					<figcaption><strong>{label}</strong> <span class="muted">{src}</span></figcaption>
				</figure>
			{/each}
		</div>
	</section>
</main>

<style>
	.apod {
		display: grid;
		grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr);
		gap: 28px;
		align-items: start;
	}
	.media img {
		width: 100%;
		border-radius: var(--r-m);
		display: block;
	}
	.txt h2 {
		font-size: 1.8rem;
		margin: 6px 0;
	}
	.exp {
		line-height: 1.65;
		max-width: 65ch;
	}
	.round {
		width: 100%;
		border-radius: 50%;
		background: #000;
	}
	figure {
		margin: 0;
	}
	.live {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 14px;
	}
	.live img,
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
	}
	figcaption {
		font-size: 0.82rem;
		margin-top: 6px;
		display: flex;
		flex-direction: column;
	}
	@media (max-width: 800px) {
		.apod {
			grid-template-columns: 1fr;
		}
	}
</style>
