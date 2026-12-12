<script lang="ts">
	// Tonight's stargazing score with the cloud-model agreement behind it.
	import { hm, day } from '$lib/format';
	import Chart, { type Series, type Band } from './Chart.svelte';

	let { data, compact = false }: { data: any; compact?: boolean } = $props();

	const nights = $derived(data?.nights ?? []);
	const tonight = $derived(nights[0]);
	const later = $derived(nights.slice(1, 3));
	const t = (s: string) => Date.parse(s);

	const MODEL_COLOURS = ['#1e4a8c', '#2f7d5b', '#c27a12', '#8a4fc4', '#b8323a'];

	const series: Series[] = $derived.by(() => {
		if (!tonight) return [];
		const names: string[] = data.models ?? [];
		const out: Series[] = names
			.filter((m) => tonight.hours.some((h: any) => h.models?.[m] !== undefined))
			.map((m, i) => ({
				name: m,
				colour: MODEL_COLOURS[i % MODEL_COLOURS.length],
				width: 1.4,
				points: tonight.hours.map((h: any) => [t(h.time), h.models?.[m] ?? null])
			}));
		out.push({ name: 'Score', colour: '#e3a43a', width: 3, kind: 'area', points: tonight.hours.map((h: any) => [t(h.time), h.score]) });
		return out;
	});

	const bands: Band[] = $derived(tonight ? [{ from: t(tonight.best_window.start), to: t(tonight.best_window.end), colour: 'rgba(227,164,58,0.16)' }] : []);

	const tone = (s: number) => (s >= 65 ? 'good' : s >= 45 ? 'fair' : 'poor');
	const confText: Record<string, string> = {
		high: 'Models agree',
		medium: 'Models broadly agree',
		low: 'Models disagree',
		'single model': 'One model only'
	};
</script>

{#if tonight}
	<section class="score {tone(tonight.score)}" class:compact>
		<div class="main">
			<div class="num">
				<span class="v">{tonight.score}</span>
				<span class="of">/100</span>
			</div>
			<div class="txt">
				<h2>{tonight.label} tonight</h2>
				<p>{tonight.summary}</p>
				<div class="chips">
					<span class="chip">Best {hm(tonight.best_window.start)}–{hm(tonight.best_window.end)}</span>
					<span class="chip conf-{tonight.confidence.replace(' ', '-')}">{confText[tonight.confidence]}{tonight.spread !== null ? ` (±${Math.round(tonight.spread / 2)}% cloud)` : ''}</span>
					<span class="chip">Moon {Math.round(tonight.moon_illum * 100)}% lit{tonight.moon_up_hours ? `, up ${tonight.moon_up_hours} h` : ', down'}</span>
					{#if tonight.aurora_possible}<span class="chip star">Aurora possible{tonight.kp_max ? `, Kp ${tonight.kp_max}` : ''}</span>{/if}
				</div>
			</div>
			{#if later.length}
				<div class="later">
					{#each later as n}
						<div class="mini {tone(n.score)}">
							<span class="d">{day(n.date + 'T12:00:00Z')}</span>
							<span class="s">{n.score}</span>
							<span class="l">{n.label}{n.confidence === 'low' ? ', uncertain' : ''}</span>
						</div>
					{/each}
				</div>
			{/if}
		</div>
		{#if !compact}
			<div class="chart">
				<Chart {series} {bands} height={190} yMin={0} yMax={100} yTicks={[0, 50, 100]} yFormat={(v) => `${Math.round(v)}`} now={Date.now()} yLabel="Cloud % by model, and score" />
				<div class="legend">
					{#each series as s}<span><i style:background={s.colour}></i>{s.name}</span>{/each}
				</div>
			</div>
		{/if}
	</section>
{:else if data?.models_error}
	<p class="empty">Tonight's score needs the Open-Meteo cloud forecast, which couldn't be fetched.</p>
{/if}

<style>
	.score {
		background: var(--surface);
		border: 1px solid var(--rule);
		border-radius: var(--r-l);
		padding: 20px 22px;
		box-shadow: inset 5px 0 0 var(--tone);
	}
	.good {
		--tone: var(--good);
	}
	.fair {
		--tone: var(--star);
	}
	.poor {
		--tone: var(--muted);
	}
	.main {
		display: flex;
		gap: 24px;
		align-items: center;
		flex-wrap: wrap;
	}
	.num {
		display: flex;
		align-items: baseline;
		gap: 2px;
	}
	.num .v {
		font-stretch: 125%;
		font-size: 4.4rem;
		font-weight: 300;
		line-height: 1;
		color: var(--tone);
	}
	.num .of {
		color: var(--muted);
		font-size: 1rem;
	}
	.txt {
		flex: 1;
		min-width: 260px;
	}
	.txt h2 {
		font-size: 1.4rem;
	}
	.txt p {
		margin: 4px 0 10px;
		color: var(--ink-2);
	}
	.chips {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.conf-low {
		color: var(--bad);
	}
	.later {
		display: flex;
		gap: 10px;
	}
	.mini {
		display: flex;
		flex-direction: column;
		padding: 8px 14px;
		border-radius: var(--r-m);
		background: var(--surface-2);
		box-shadow: inset 3px 0 0 var(--tone);
		min-width: 110px;
	}
	.mini .d {
		font-size: 0.8rem;
		color: var(--muted);
	}
	.mini .s {
		font-stretch: 125%;
		font-size: 1.6rem;
		font-weight: 500;
	}
	.mini .l {
		font-size: 0.8rem;
	}
	.chart {
		margin-top: 16px;
	}
	.legend {
		display: flex;
		flex-wrap: wrap;
		gap: 12px;
		font-size: 0.8rem;
		margin-top: 6px;
	}
	.legend i {
		display: inline-block;
		width: 10px;
		height: 10px;
		border-radius: 50%;
		margin-right: 5px;
		vertical-align: -1px;
	}
	.compact .num .v {
		font-size: 3rem;
	}
</style>
