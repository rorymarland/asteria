<script lang="ts">
	// What a target looks like through real optics: true field, true scale, live.
	import { onMount } from 'svelte';
	import * as A from 'astronomy-engine';
	import { SkyRenderer, type Picked } from '$lib/sky/engine';
	import { loadFullCatalog } from '$lib/sky/catalog';
	import { galilean } from '$lib/sky/discs';
	import { cometStore } from '$lib/sky/comets';
	import { prefs, savePrefs, simNow, currentPlace, type Layers, type Scope } from '$lib/state.svelte';

	let { target, onclose }: { target: Picked; onclose: () => void } = $props();

	let canvas: HTMLCanvasElement | undefined = $state();
	let box: HTMLDivElement | undefined = $state();
	let custom = $state(false);
	let note = $state('');
	let gone = $state(false);
	let sky: SkyRenderer | null = null;

	const PRESETS: { name: string; scope: Scope }[] = [
		{ name: '10×50 binoculars', scope: { kind: 'binoculars', power: 10, aperture: 50, eyepiece: 25, afov: 65, flip: 'none' } },
		{ name: '70 mm refractor', scope: { kind: 'telescope', power: 700, aperture: 70, eyepiece: 25, afov: 50, flip: 'mirror' } },
		{ name: '130 mm Newtonian', scope: { kind: 'telescope', power: 650, aperture: 130, eyepiece: 25, afov: 52, flip: 'rotate' } },
		{ name: '8″ Schmidt–Cassegrain', scope: { kind: 'telescope', power: 2032, aperture: 203, eyepiece: 25, afov: 52, flip: 'mirror' } }
	];
	const s = $derived(prefs.scope);
	const same = (a: Scope, b: Scope) => a.kind === b.kind && a.power === b.power && a.aperture === b.aperture;

	const magn = $derived(Math.max(1, s.kind === 'binoculars' ? s.power : s.power / Math.max(2, s.eyepiece)));
	const field = $derived(Math.min(60, s.afov / magn));
	const pupil = $derived(s.aperture / magn);
	const drift = $derived((field * 4) / Math.max(0.05, Math.cos(((target.dec ?? 0) * Math.PI) / 180)));
	const tooMuch = $derived(magn > s.aperture * 2);

	const LAYERS = Object.fromEntries(Object.keys(prefs.layers).map((k) => [k, ['dso', 'planets', 'comets'].includes(k)])) as unknown as Layers;

	function set(patch: Partial<Scope>) {
		prefs.scope = { ...prefs.scope, ...patch };
		savePrefs();
	}

	function draw() {
		if (!sky || !box) return;
		const size = box.clientWidth;
		if (!size) return;
		if (sky.w !== size) sky.resize(size, size);
		const p = currentPlace();
		sky.obs = { lat: p.lat, lon: p.lon, elevation: p.elevation ?? 0, bortle: p.bortle ?? 5 };
		sky.nightVision = prefs.theme === 'red' ? prefs.nightBrightness : 0;
		sky.time = new Date(simNow());
		// binoculars show about mag 9-10, any telescope more, but the catalogue stops near mag 8.5
		sky.eyepiece = { limit: Math.min(8.6, 2 + 5 * Math.log10(s.aperture)) };
		sky.view.fov = field;
		sky.render(); // first pass places everything for this moment
		const at = sky.locate(target);
		if (!at) return;
		gone = at.alt < 0;
		sky.view.az = at.az;
		sky.view.alt = Math.max(-89, Math.min(89, at.alt));
		sky.render();
		note = describe(sky);
	}

	function describe(k: SkyRenderer): string {
		const b = k.bodies.find((x) => x.name.toLowerCase() === target.id);
		if (!b) return target.kind === 'dso' ? 'The glow is drawn at the right size and rough brightness. Your eye sees galaxies and nebulae as grey, never in photo colours.' : '';
		const t = A.MakeTime(k.time);
		if (b.name === 'Jupiter') {
			const m = galilean(k.projEqj, b, t, Math.atan(69911 / (b.dist * 149597870.7)) * k.scale);
			const reach = ((field / 2) * 3600) / (((Math.atan(71492 / (b.dist * 149597870.7)) * 180) / Math.PI) * 3600); // in planet radii
			const wide = m.filter((x) => Math.abs(x.east) > reach * 0.93).map((x) => x.name);
			const seen = m.filter((x) => !x.transit && !wide.includes(x.name)).sort((x, y) => x.east - y.east);
			const west = seen.filter((x) => x.east < 0).map((x) => x.name);
			const east = seen.filter((x) => x.east >= 0).map((x) => x.name);
			const cross = m.filter((x) => x.transit).map((x) => x.name);
			const hid = ['Io', 'Europa', 'Ganymede', 'Callisto'].filter((n) => !m.some((x) => x.name === n));
			return [
				west.length ? `West of Jupiter, furthest first: ${west.join(', ')}.` : '',
				east.length ? `East, nearest first: ${east.join(', ')}.` : '',
				cross.length ? `Crossing the disc: ${cross.join(', ')}.` : '',
				wide.length ? `Outside this field: ${wide.join(', ')}.` : '',
				hid.length ? `Behind the planet: ${hid.join(', ')}.` : ''
			].filter(Boolean).join(' ');
		}
		if (b.name === 'Saturn') {
			const tilt = Math.abs(A.Illumination(A.Body.Saturn, t).ring_tilt ?? 0);
			return `The rings are open by ${tilt.toFixed(1)}°${tilt < 5 ? ', close to edge-on' : ''}.`;
		}
		if (b.name === 'Moon') return `${Math.round(b.illum * 100)}% lit. ${b.illum > 0.93 ? 'Near full there are few shadows, so look for the dark seas and the bright rays around Tycho and Copernicus.' : 'Craters stand out best along the line between light and dark.'}`;
		if (['Mercury', 'Venus', 'Mars'].includes(b.name)) return `${Math.round(b.illum * 100)}% of the disc is lit.`;
		return `A tiny disc only ${(((Math.atan((b.name === 'Uranus' ? 25362 : 24622) / (b.dist * 149597870.7)) * 180) / Math.PI) * 7200).toFixed(1)}″ across.`;
	}

	onMount(() => {
		sky = new SkyRenderer(canvas!);
		sky.layers = LAYERS;
		sky.comets = cometStore.rows;
		loadFullCatalog().then((c) => {
			if (!sky) return;
			sky.cat = c;
			draw();
		});
		draw();
		const timer = setInterval(draw, 500);
		const ro = new ResizeObserver(draw);
		ro.observe(box!);
		return () => {
			clearInterval(timer);
			ro.disconnect();
			sky = null;
		};
	});

	$effect(() => {
		field;
		target.id;
		s.aperture;
		draw();
	});
</script>

<svelte:window onkeydown={(e) => e.key === 'Escape' && onclose()} />

<div class="ep" role="dialog" aria-label="{target.name} through the eyepiece">
	<div class="head">
		<h2>{target.name}</h2>
		<button class="x" onclick={onclose} aria-label="Close eyepiece view">×</button>
	</div>
	<div class="tube">
		<div class="view" bind:this={box} style:transform={s.flip === 'mirror' ? 'scaleX(-1)' : s.flip === 'rotate' ? 'rotate(180deg)' : 'none'}>
			<canvas bind:this={canvas} aria-label="Simulated view"></canvas>
		</div>
	</div>
	<div class="side">
		{#if gone}<p class="warn">Below your horizon at this time. Move the timeline to when it's up.</p>{/if}
		{#if note}<p>{note}</p>{/if}
		<dl>
			<dt>Magnification</dt><dd>{magn.toFixed(0)}×</dd>
			<dt>Field of view</dt><dd>{field >= 1 ? `${field.toFixed(1)}°` : `${(field * 60).toFixed(0)}′`}</dd>
			<dt>Exit pupil</dt><dd>{pupil.toFixed(1)} mm</dd>
			<dt>Drifts across in</dt><dd>{drift >= 1 ? `${drift.toFixed(drift < 10 ? 1 : 0)} min` : `${(drift * 60).toFixed(0)} s`}</dd>
		</dl>
		{#if tooMuch}<p class="warn">That's past the useful limit of about {s.aperture * 2}× for {s.aperture} mm: bigger, but dim and soft.</p>{/if}
		<div class="chips">
			{#each PRESETS as p}
				<button class="chip" class:on={!custom && same(s, p.scope)} onclick={() => ((custom = false), set(p.scope))}>{p.name}</button>
			{/each}
			<button class="chip" class:on={custom || !PRESETS.some((p) => same(s, p.scope))} onclick={() => (custom = !custom)}>My own</button>
		</div>
		{#if s.kind === 'telescope'}
			<div class="chips" role="group" aria-label="Eyepiece">
				{#each [32, 25, 15, 10, 6] as mm}
					<button class="chip" class:on={s.eyepiece === mm} onclick={() => set({ eyepiece: mm })}>{mm} mm</button>
				{/each}
			</div>
		{/if}
		{#if custom}
			<div class="form">
				<label>Type
					<select value={s.kind} onchange={(e) => set(e.currentTarget.value === 'binoculars' ? { kind: 'binoculars', power: 10, flip: 'none' } : { kind: 'telescope', power: 1000 })}>
						<option value="binoculars">Binoculars</option><option value="telescope">Telescope</option>
					</select>
				</label>
				<label>{s.kind === 'binoculars' ? 'Power' : 'Focal length, mm'}<input type="number" min="2" max="6000" value={s.power} onchange={(e) => set({ power: Math.max(2, +e.currentTarget.value || 10) })} /></label>
				<label>Aperture, mm<input type="number" min="15" max="1000" value={s.aperture} onchange={(e) => set({ aperture: Math.max(15, +e.currentTarget.value || 50) })} /></label>
				{#if s.kind === 'telescope'}<label>Eyepiece, mm<input type="number" min="2" max="60" value={s.eyepiece} onchange={(e) => set({ eyepiece: Math.max(2, +e.currentTarget.value || 25) })} /></label>{/if}
				<label>Eyepiece field, °<input type="number" min="30" max="110" value={s.afov} onchange={(e) => set({ afov: Math.min(110, Math.max(30, +e.currentTarget.value || 52)) })} /></label>
				<label>Image
					<select value={s.flip} onchange={(e) => set({ flip: e.currentTarget.value as Scope['flip'] })}>
						<option value="none">Upright</option><option value="mirror">Mirrored (star diagonal)</option><option value="rotate">Upside down (Newtonian)</option>
					</select>
				</label>
			</div>
		{/if}
	</div>
</div>

<style>
	.ep {
		position: absolute;
		inset: calc(84px + env(safe-area-inset-top)) 16px 16px;
		z-index: 6;
		background: var(--glass);
		backdrop-filter: blur(18px);
		-webkit-backdrop-filter: blur(18px);
		border: 1px solid var(--rule);
		border-radius: var(--r-l);
		box-shadow: var(--shadow);
		color: var(--glass-ink);
		display: grid;
		grid-template-columns: minmax(0, 1fr) 320px;
		grid-template-rows: auto minmax(0, 1fr);
		overflow: hidden;
	}
	.head {
		grid-column: 2;
		display: flex;
		align-items: flex-start;
		gap: 10px;
		padding: 18px 16px 4px 0;
	}
	.head h2 {
		margin: 0;
		flex: 1;
		font-size: 1.4rem;
	}
	.x {
		border: 0;
		background: var(--surface);
		border-radius: 50%;
		width: 34px;
		height: 34px;
		font-size: 1.3rem;
		line-height: 1;
	}
	.tube {
		grid-column: 1;
		grid-row: 1 / 3;
		display: grid;
		place-items: center;
		padding: 20px;
		min-height: 0;
		container-type: size;
	}
	.view {
		width: min(100cqw, 100cqh);
		aspect-ratio: 1;
		border-radius: 50%;
		overflow: hidden;
		background: #04060d;
		box-shadow: 0 0 0 10px #0a0d16, 0 0 0 11px var(--rule);
		position: relative;
	}
	.view::after {
		content: '';
		position: absolute;
		inset: 0;
		border-radius: 50%;
		box-shadow: inset 0 0 28px 8px rgba(0, 0, 0, 0.85);
	}
	:global([data-theme='red']) .view {
		background: #000;
		box-shadow: 0 0 0 10px #140000, 0 0 0 11px var(--rule);
	}
	canvas {
		display: block;
	}
	.side {
		grid-column: 2;
		padding: 6px 18px 18px 0;
		overflow-y: auto;
		font-size: 0.93rem;
	}
	.side p {
		margin: 0 0 12px;
		line-height: 1.5;
	}
	.warn {
		color: var(--warn);
	}
	dl {
		display: grid;
		grid-template-columns: 1fr auto;
		gap: 6px 12px;
		margin: 0 0 14px;
	}
	dt {
		color: var(--muted);
	}
	dd {
		margin: 0;
		font-weight: 560;
	}
	.chips {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		margin-bottom: 12px;
	}
	.form {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 10px;
	}
	.form label {
		display: flex;
		flex-direction: column;
		gap: 4px;
		font-size: 0.84rem;
		color: var(--muted);
	}
	.form input,
	.form select {
		width: 100%;
		border: 1px solid var(--rule);
		background: var(--surface);
		color: var(--ink);
		border-radius: var(--r-s);
		padding: 7px 8px;
	}
	@media (max-width: 900px) {
		.ep {
			inset: calc(62px + env(safe-area-inset-top)) 8px calc(64px + env(safe-area-inset-bottom));
			grid-template-columns: minmax(0, 1fr);
			grid-template-rows: auto minmax(0, 1fr) minmax(0, 40%);
		}
		.head,
		.tube,
		.side {
			grid-column: 1;
		}
		.head {
			padding: 12px 12px 0 16px;
		}
		.head h2 {
			font-size: 1.15rem;
		}
		.tube {
			grid-row: 2;
			padding: 14px;
		}
		.side {
			padding: 6px 16px 14px;
		}
	}
</style>
