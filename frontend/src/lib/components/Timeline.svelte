<script lang="ts">
	// Scrubbable twilight ribbon: one local noon to the next, coloured by the real Sun altitude.
	import * as A from 'astronomy-engine';
	import { clock, goLive, setSim, setRate, simNow, currentPlace, tz } from '$lib/state.svelte';
	import { hm, day } from '$lib/format';

	let { now }: { now: number } = $props();

	let el: HTMLDivElement | undefined = $state();
	let dragging = $state(false);
	let dateInput = $state('');

	function localNoonBefore(t: number): number {
		// local date of (t - 12h), then 12:00 local on that date
		const parts = new Intl.DateTimeFormat('en-GB', {
			timeZone: tz(),
			year: 'numeric',
			month: '2-digit',
			day: '2-digit',
			hour: '2-digit',
			hourCycle: 'h23',
			minute: '2-digit'
		}).formatToParts(new Date(t - 12 * 3600_000));
		const g = (k: string) => Number(parts.find((p) => p.type === k)?.value);
		const guess = Date.UTC(g('year'), g('month') - 1, g('day'), 12, 0);
		// correct for the zone offset at that moment
		const off = zoneOffset(guess);
		return guess - off;
	}

	function zoneOffset(t: number): number {
		const p = new Intl.DateTimeFormat('en-GB', {
			timeZone: tz(),
			year: 'numeric',
			month: '2-digit',
			day: '2-digit',
			hour: '2-digit',
			minute: '2-digit',
			hourCycle: 'h23'
		}).formatToParts(new Date(t));
		const g = (k: string) => Number(p.find((x) => x.type === k)?.value);
		return Date.UTC(g('year'), g('month') - 1, g('day'), g('hour'), g('minute')) - t;
	}

	const start = $derived(localNoonBefore(now));
	const end = $derived(start + 24 * 3600_000);

	interface Sample {
		t: number;
		sun: number;
		moon: number;
		moonIllum: number;
	}

	const samples = $derived.by(() => {
		const p = currentPlace();
		const o = new A.Observer(p.lat, p.lon, p.elevation ?? 0);
		const out: Sample[] = [];
		const N = 144;
		for (let i = 0; i <= N; i++) {
			const t = start + (i / N) * (end - start);
			const at = A.MakeTime(new Date(t));
			const s = A.Equator(A.Body.Sun, at, o, true, true);
			const m = A.Equator(A.Body.Moon, at, o, true, true);
			out.push({
				t,
				sun: A.Horizon(at, o, s.ra, s.dec, 'normal').altitude,
				moon: A.Horizon(at, o, m.ra, m.dec, 'normal').altitude,
				moonIllum: i % 24 === 0 ? A.Illumination(A.Body.Moon, at).phase_fraction : 0
			});
		}
		return out;
	});

	function colour(alt: number): string {
		if (alt > 6) return '#7fb0e6';
		if (alt > 0) return mix('#f2c38b', '#7fb0e6', alt / 6);
		if (alt > -6) return mix('#3b4f8c', '#f2c38b', (alt + 6) / 6);
		if (alt > -12) return mix('#1c2756', '#3b4f8c', (alt + 12) / 6);
		if (alt > -18) return mix('#0b1130', '#1c2756', (alt + 18) / 6);
		return '#060a1c';
	}
	function mix(a: string, b: string, t: number): string {
		const pa = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16));
		const pb = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16));
		return `rgb(${pa.map((v, i) => Math.round(v + (pb[i] - v) * t)).join(',')})`;
	}

	const gradient = $derived(
		`linear-gradient(90deg, ${samples.map((s, i) => `${colour(s.sun)} ${((i / (samples.length - 1)) * 100).toFixed(2)}%`).join(',')})`
	);

	// Moon-up segments
	const moonBars = $derived.by(() => {
		const bars: { a: number; b: number }[] = [];
		let cur: number | null = null;
		samples.forEach((s, i) => {
			const up = s.moon > 0;
			if (up && cur === null) cur = i;
			if ((!up || i === samples.length - 1) && cur !== null) {
				bars.push({ a: cur / (samples.length - 1), b: i / (samples.length - 1) });
				cur = null;
			}
		});
		return bars;
	});

	const hours = $derived.by(() => {
		const out: { x: number; label: string; major: boolean }[] = [];
		const first = Math.ceil(start / 3600_000) * 3600_000;
		for (let t = first; t <= end; t += 3600_000) {
			const label = hm(t).slice(0, 2);
			out.push({ x: (t - start) / (end - start), label, major: Number(label) % 3 === 0 });
		}
		return out;
	});

	const pos = $derived(Math.min(1, Math.max(0, (now - start) / (end - start))));
	const realPos = $derived((Date.now() - start) / (end - start));

	function scrubTo(clientX: number) {
		if (!el) return;
		const r = el.getBoundingClientRect();
		const f = Math.min(1, Math.max(0, (clientX - r.left) / r.width));
		setSim(start + f * (end - start), 0);
	}

	function down(e: PointerEvent) {
		dragging = true;
		(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
		scrubTo(e.clientX);
	}
	function move(e: PointerEvent) {
		if (dragging) scrubTo(e.clientX);
	}
	function up() {
		dragging = false;
	}

	function key(e: KeyboardEvent) {
		const step = e.shiftKey ? 3600_000 : 600_000;
		if (e.key === 'ArrowRight') setSim(simNow() + step, 0);
		else if (e.key === 'ArrowLeft') setSim(simNow() - step, 0);
		else return;
		e.preventDefault();
	}

	function shift(ms: number) {
		setSim(simNow() + ms, clock.live ? 1 : clock.rate);
	}

	function pickDate() {
		if (!dateInput) return;
		const t = new Date(dateInput).getTime();
		if (!isNaN(t)) setSim(t, 0);
	}

	const rates = [
		{ v: 0, label: 'Pause' },
		{ v: 1, label: '1×' },
		{ v: 60, label: '1 min/s' },
		{ v: 600, label: '10 min/s' },
		{ v: 3600, label: '1 h/s' }
	];

	const offsetLabel = $derived.by(() => {
		if (clock.live) return 'Live';
		const d = now - Date.now();
		const a = Math.abs(d);
		const sign = d >= 0 ? '+' : '−';
		if (a < 90_000) return 'Now';
		if (a < 48 * 3600_000) return `${sign}${(a / 3600_000).toFixed(1)} h`;
		return `${sign}${Math.round(a / 86400_000)} d`;
	});
</script>

<div class="tl">
	<div class="controls">
		<button class="live" class:on={clock.live} onclick={goLive} title="Return to the current time">{offsetLabel}</button>
		<div class="seg" role="group" aria-label="Playback speed">
			{#each rates as r}
				<button class:on={!clock.live && clock.rate === r.v} onclick={() => setRate(r.v)}>{r.label}</button>
			{/each}
		</div>
		<div class="seg" role="group" aria-label="Step time">
			<button onclick={() => shift(-86400_000)} title="Back one day">−1 d</button>
			<button onclick={() => shift(-3600_000)} title="Back one hour">−1 h</button>
			<button onclick={() => shift(3600_000)} title="Forward one hour">+1 h</button>
			<button onclick={() => shift(86400_000)} title="Forward one day">+1 d</button>
		</div>
		<label class="date">
			<span class="sr">Jump to date and time</span>
			<input type="datetime-local" bind:value={dateInput} onchange={pickDate} />
		</label>
	</div>

	<div
		class="ribbon"
		bind:this={el}
		role="slider"
		tabindex="0"
		aria-label="Time of night"
		aria-valuemin={start}
		aria-valuemax={end}
		aria-valuenow={now}
		aria-valuetext={`${day(now)} ${hm(now)}`}
		onpointerdown={down}
		onpointermove={move}
		onpointerup={up}
		onpointercancel={up}
		onkeydown={key}
	>
		<div class="grad" style:background={gradient}></div>
		{#each moonBars as b}
			<div class="moon" style:left="{b.a * 100}%" style:width="{(b.b - b.a) * 100}%" title="Moon above the horizon"></div>
		{/each}
		{#each hours as h}
			<div class="tick" class:major={h.major} style:left="{h.x * 100}%">
				{#if h.major}<span>{h.label}</span>{/if}
			</div>
		{/each}
		{#if realPos >= 0 && realPos <= 1 && !clock.live}
			<div class="real" style:left="{realPos * 100}%" title="Current time"></div>
		{/if}
		<div class="cursor" style:left="{pos * 100}%">
			<div class="flag">{hm(now)}</div>
		</div>
	</div>
	<div class="ends">
		<span>{day(start)} 12:00</span>
		<span class="legend"><i class="m"></i>Moon up</span>
		<span>{day(end)} 12:00</span>
	</div>
</div>

<style>
	.tl {
		background: var(--glass);
		backdrop-filter: blur(14px) saturate(1.3);
		-webkit-backdrop-filter: blur(14px) saturate(1.3);
		border: 1px solid var(--rule);
		border-radius: var(--r-l);
		box-shadow: var(--shadow);
		padding: 10px 14px 8px;
		color: var(--glass-ink);
	}
	.controls {
		display: flex;
		gap: 8px;
		flex-wrap: wrap;
		align-items: center;
		margin-bottom: 26px;
	}
	.live {
		border: 1px solid var(--rule);
		background: var(--surface);
		border-radius: 999px;
		padding: 4px 12px;
		font-weight: 620;
		font-size: 0.85rem;
		min-width: 64px;
	}
	.live.on {
		background: var(--star);
		border-color: var(--star);
		color: #1b2340;
	}
	:global([data-theme='red']) .live.on,
	:global([data-theme='red']) .seg button.on {
		background: var(--accent-soft);
		border-color: var(--ink-2);
		color: var(--ink);
	}
	:global([data-theme='red']) .cursor {
		box-shadow: none;
	}
	:global([data-theme='red']) .flag {
		color: #000;
	}
	.seg {
		display: flex;
		border: 1px solid var(--rule);
		border-radius: 999px;
		overflow: hidden;
		background: var(--surface);
	}
	.seg button {
		border: 0;
		background: none;
		padding: 4px 10px;
		font-size: 0.8rem;
		font-weight: 520;
		color: var(--ink-2);
	}
	.seg button + button {
		border-left: 1px solid var(--rule);
	}
	.seg button.on {
		background: var(--ink);
		color: var(--paper);
	}
	.date input {
		border: 1px solid var(--rule);
		background: var(--surface);
		border-radius: 999px;
		padding: 3px 10px;
		font-size: 0.8rem;
	}
	.sr {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0 0 0 0);
	}
	.ribbon {
		position: relative;
		height: 46px;
		border-radius: 10px;
		cursor: ew-resize;
		touch-action: none;
		overflow: visible;
	}
	.grad {
		position: absolute;
		inset: 0;
		border-radius: 10px;
	}
	:global([data-theme='red']) .grad,
	:global([data-theme='red']) .moon,
	:global([data-theme='red']) .tick span {
		filter: url(#nightvision);
	}
	:global([data-theme='red']) .legend .m {
		background: var(--muted);
	}
	.moon {
		position: absolute;
		bottom: 5px;
		height: 4px;
		border-radius: 3px;
		background: rgba(236, 232, 218, 0.85);
	}
	.tick {
		position: absolute;
		top: 0;
		height: 7px;
		width: 1px;
		background: rgba(255, 255, 255, 0.35);
	}
	.tick.major {
		height: 12px;
		background: rgba(255, 255, 255, 0.6);
	}
	.tick span {
		position: absolute;
		top: 13px;
		left: 3px;
		font-size: 0.7rem;
		font-weight: 600;
		color: rgba(255, 255, 255, 0.85);
		text-shadow: 0 1px 2px rgba(0, 0, 0, 0.4);
	}
	.real {
		position: absolute;
		top: -3px;
		bottom: -3px;
		width: 2px;
		margin-left: -1px;
		background: rgba(255, 255, 255, 0.5);
	}
	.cursor {
		position: absolute;
		top: -6px;
		bottom: -6px;
		width: 3px;
		margin-left: -1.5px;
		background: var(--star);
		border-radius: 2px;
		box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.25);
		pointer-events: none;
	}
	.flag {
		position: absolute;
		bottom: calc(100% + 3px);
		left: 50%;
		transform: translateX(-50%);
		background: var(--star);
		color: #1b2340;
		font-weight: 700;
		font-size: 0.75rem;
		padding: 1px 7px;
		border-radius: 6px;
		white-space: nowrap;
	}
	.ends {
		display: flex;
		justify-content: space-between;
		font-size: 0.75rem;
		color: var(--muted);
		margin-top: 4px;
	}
	.legend {
		display: flex;
		align-items: center;
		gap: 5px;
	}
	.legend .m {
		display: inline-block;
		width: 16px;
		height: 4px;
		border-radius: 2px;
		background: #ccc6b2;
	}
	@media (max-width: 720px) {
		.seg button {
			padding: 4px 7px;
		}
		.date {
			display: none;
		}
	}
</style>
