<script lang="ts">
	// Small, dependency-free time-series chart (lines, bars, bands, thresholds).
	import { hm, day } from '$lib/format';

	export interface Series {
		name: string;
		colour: string;
		points: [number, number | null][]; // [epoch ms, value]
		kind?: 'line' | 'area' | 'bar';
		width?: number;
		dash?: string;
		barColour?: (v: number) => string;
	}
	export interface Band {
		from: number;
		to: number;
		colour: string;
		label?: string;
	}

	let {
		series = [],
		height = 200,
		yMin,
		yMax,
		log = false,
		bands = [],
		hlines = [],
		now = null,
		yLabel = '',
		yTicks,
		yFormat = (v: number) => String(Math.round(v)),
		xDays = false
	}: {
		series: Series[];
		height?: number;
		yMin?: number;
		yMax?: number;
		log?: boolean;
		bands?: Band[];
		hlines?: { y: number; label?: string; colour?: string }[];
		now?: number | null;
		yLabel?: string;
		yTicks?: number[];
		yFormat?: (v: number) => string;
		xDays?: boolean;
	} = $props();

	let width = $state(600);
	const pad = { l: 44, r: 12, t: 12, b: 26 };

	const all = $derived(series.flatMap((s) => s.points.filter((p) => p[1] !== null) as [number, number][]));
	const x0 = $derived(all.length ? Math.min(...all.map((p) => p[0]), ...bands.map((b) => b.from)) : 0);
	const x1 = $derived(all.length ? Math.max(...all.map((p) => p[0]), ...bands.map((b) => b.to)) : 1);
	const lo = $derived(yMin ?? (all.length ? Math.min(...all.map((p) => p[1])) : 0));
	const hi = $derived(yMax ?? (all.length ? Math.max(...all.map((p) => p[1])) : 1));

	const tf = (v: number) => (log ? Math.log10(Math.max(v, 1e-12)) : v);
	const X = (t: number) => pad.l + ((t - x0) / (x1 - x0 || 1)) * (width - pad.l - pad.r);
	const Y = (v: number) => {
		const a = tf(lo),
			b = tf(hi);
		return pad.t + (1 - (tf(v) - a) / (b - a || 1)) * (height - pad.t - pad.b);
	};

	// Typical spacing between points; a jump of more than 4x that is a data gap
	function gapLimit(pts: [number, number | null][]): number {
		if (pts.length < 3) return Infinity;
		const d = pts.slice(1).map((p, i) => p[0] - pts[i][0]).sort((a, b) => a - b);
		return d[Math.floor(d.length / 2)] * 4;
	}

	function path(pts: [number, number | null][], area = false): string {
		let d = '';
		let pen = false;
		let firstX = 0;
		let lastX = 0;
		let lastT = -Infinity;
		const gap = gapLimit(pts);
		for (const [t, v] of pts) {
			if (v === null || isNaN(v)) {
				pen = false;
				continue;
			}
			if (pen && t - lastT > gap) {
				if (area) d += `L${lastX},${Y(lo)}L${firstX},${Y(lo)}Z`;
				pen = false;
			}
			lastT = t;
			const x = X(t),
				y = Y(Math.min(Math.max(v, lo), hi));
			if (!pen) firstX = x;
			d += `${pen ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`;
			lastX = x;
			pen = true;
		}
		if (area && d) d += `L${lastX},${Y(lo)}L${firstX},${Y(lo)}Z`;
		return d;
	}

	const ticks = $derived.by(() => {
		if (yTicks) return yTicks;
		if (log) {
			const out = [];
			for (let e = Math.ceil(Math.log10(lo)); e <= Math.floor(Math.log10(hi)); e++) out.push(10 ** e);
			return out;
		}
		const n = 4;
		const step = (hi - lo) / n;
		return Array.from({ length: n + 1 }, (_, i) => lo + i * step);
	});

	// Pick the smallest tick step that leaves ~80 px per label
	const H = 3600_000;
	const STEPS = [H, 3 * H, 6 * H, 12 * H, 24 * H, 48 * H, 7 * 24 * H, 30 * 24 * H, 91 * 24 * H, 182 * 24 * H, 365 * 24 * H];
	const xticks = $derived.by(() => {
		const span = x1 - x0;
		if (!span) return [];
		const maxLabels = Math.max(2, Math.floor((width - pad.l - pad.r) / 80));
		const step = STEPS.find((st) => span / st <= maxLabels) ?? STEPS[STEPS.length - 1];
		const out: number[] = [];
		if (step >= 30 * 24 * H) {
			const d = new Date(x0);
			d.setUTCDate(1);
			d.setUTCHours(0, 0, 0, 0);
			const months = Math.round(step / (30 * 24 * H));
			while (d.getTime() <= x1) {
				if (d.getTime() >= x0 && d.getUTCMonth() % months === 0) out.push(d.getTime());
				d.setUTCMonth(d.getUTCMonth() + 1);
			}
			return out;
		}
		for (let t = Math.ceil(x0 / step) * step; t <= x1; t += step) out.push(t);
		return out;
	});
	const tickLabel = (t: number) => {
		const span = x1 - x0;
		if (span > 500 * 24 * H && new Date(t).getUTCMonth() === 0) return String(new Date(t).getUTCFullYear());
		if (span > 120 * 24 * H) return new Intl.DateTimeFormat('en-GB', { month: 'short', year: 'numeric' }).format(new Date(t));
		if (xDays || span > 2 * 24 * H) return day(t);
		return hm(t);
	};

	const barW = $derived.by(() => {
		const b = series.find((s) => s.kind === 'bar');
		if (!b || b.points.length < 2) return 6;
		return Math.max(2, ((width - pad.l - pad.r) / b.points.length) * 0.8);
	});

	let hover: number | null = $state(null);
	function move(e: PointerEvent) {
		const r = (e.currentTarget as SVGElement).getBoundingClientRect();
		const x = e.clientX - r.left;
		if (x < pad.l || x > width - pad.r) return (hover = null);
		hover = x0 + ((x - pad.l) / (width - pad.l - pad.r)) * (x1 - x0);
	}
	const hoverVals = $derived.by(() => {
		if (hover === null) return [];
		return series.map((s) => {
			let best: [number, number | null] | null = null;
			for (const p of s.points) if (!best || Math.abs(p[0] - hover!) < Math.abs(best[0] - hover!)) best = p;
			return { name: s.name, colour: s.colour, v: best?.[1] ?? null };
		});
	});
</script>

<div class="chart" bind:clientWidth={width}>
	{#if !all.length}
		<div class="nodata" style:height="{height}px">No data yet</div>
	{:else}
		<svg {width} {height} role="img" aria-label={yLabel || 'Chart'} onpointermove={move} onpointerleave={() => (hover = null)}>
			{#each bands as b}
				<rect x={X(b.from)} y={pad.t} width={Math.max(0, X(b.to) - X(b.from))} height={height - pad.t - pad.b} fill={b.colour} />
			{/each}
			{#each ticks as t}
				<line x1={pad.l} x2={width - pad.r} y1={Y(t)} y2={Y(t)} class="grid" />
				<text x={pad.l - 6} y={Y(t) + 4} text-anchor="end" class="ax">{yFormat(t)}</text>
			{/each}
			{#each xticks as t}
				<line x1={X(t)} x2={X(t)} y1={height - pad.b} y2={height - pad.b + 4} class="axl" />
				<text x={X(t)} y={height - 8} text-anchor="middle" class="ax">{tickLabel(t)}</text>
			{/each}
			{#each hlines as h}
				<line x1={pad.l} x2={width - pad.r} y1={Y(h.y)} y2={Y(h.y)} stroke={h.colour ?? 'var(--warn)'} stroke-dasharray="4 4" />
				{#if h.label}<text x={width - pad.r - 4} y={Y(h.y) - 4} text-anchor="end" class="ax" fill={h.colour ?? 'var(--warn)'}>{h.label}</text>{/if}
			{/each}
			{#each series as s}
				{#if s.kind === 'bar'}
					{#each s.points as [t, v]}
						{#if v !== null}
							<rect x={X(t) - barW / 2} y={Y(v)} width={barW} height={Math.max(0, Y(lo) - Y(v))} fill={s.barColour ? s.barColour(v) : s.colour} rx="2" />
						{/if}
					{/each}
				{:else}
					{#if s.kind === 'area'}<path d={path(s.points, true)} fill={s.colour} opacity="0.18" />{/if}
					<path d={path(s.points)} fill="none" stroke={s.colour} stroke-width={s.width ?? 2} stroke-dasharray={s.dash} stroke-linejoin="round" />
				{/if}
			{/each}
			{#if now !== null && now >= x0 && now <= x1}
				<line x1={X(now)} x2={X(now)} y1={pad.t} y2={height - pad.b} stroke="var(--star)" stroke-width="2" />
			{/if}
			{#if hover !== null}
				<line x1={X(hover)} x2={X(hover)} y1={pad.t} y2={height - pad.b} stroke="var(--muted)" stroke-dasharray="2 3" />
			{/if}
			<text x="4" y="12" class="ax">{yLabel}</text>
		</svg>
		{#if hover !== null}
			<div class="tip">
				<strong>{xDays ? day(hover) : `${day(hover)} ${hm(hover)}`}</strong>
				{#each hoverVals as h}
					<span><i style:background={h.colour}></i>{h.name}: {h.v === null ? '—' : yFormat(h.v)}</span>
				{/each}
			</div>
		{/if}
	{/if}
</div>

<style>
	.chart {
		position: relative;
		width: 100%;
	}
	svg {
		display: block;
		overflow: visible;
	}
	.grid {
		stroke: var(--rule);
		stroke-width: 1;
	}
	.axl {
		stroke: var(--muted);
	}
	.ax {
		fill: var(--muted);
		font-size: 11px;
		font-family: var(--font);
	}
	.nodata {
		display: grid;
		place-items: center;
		color: var(--muted);
		border: 1px dashed var(--rule);
		border-radius: var(--r-s);
	}
	.tip {
		position: absolute;
		top: 4px;
		right: 8px;
		background: var(--surface);
		border: 1px solid var(--rule);
		border-radius: var(--r-s);
		padding: 6px 10px;
		font-size: 0.8rem;
		display: flex;
		flex-direction: column;
		box-shadow: var(--shadow);
		pointer-events: none;
	}
	.tip i {
		display: inline-block;
		width: 8px;
		height: 8px;
		border-radius: 50%;
		margin-right: 5px;
	}
</style>
