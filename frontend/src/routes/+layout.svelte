<script lang="ts">
	import '../app.css';
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { api } from '$lib/api';
	import { app, prefs, savePrefs, currentPlace, toggleNightVision, type Theme } from '$lib/state.svelte';

	let { children } = $props();

	const links = [
		{ href: '/', label: 'Sky' },
		{ href: '/tonight', label: 'Tonight' },
		{ href: '/events', label: 'Events' },
		{ href: '/observing', label: 'Observing' },
		{ href: '/comets', label: 'Comets' },
		{ href: '/satellites', label: 'Satellites' },
		{ href: '/space-weather', label: 'Space weather' },
		{ href: '/spaceflight', label: 'Spaceflight' },
		{ href: '/gallery', label: 'Images' }
	];

	let placeOpen = $state(false);

	onMount(async () => {
		savePrefs();
		try {
			const [config, places] = await Promise.all([api('/api/config'), api('/api/locations')]);
			app.config = config;
			app.places = places;
		} catch {
			/* offline: defaults stay in place */
		}
	});

	function setTheme(t: Theme) {
		if (t === 'red') {
			if (prefs.theme !== 'red') toggleNightVision();
			return;
		}
		prefs.theme = t;
		savePrefs();
	}

	// Luminance -> red only, scaled by the night-vision brightness setting
	const nvMatrix = $derived.by(() => {
		const k = prefs.nightBrightness;
		return `${0.2126 * k} ${0.7152 * k} ${0.0722 * k} 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0`;
	});

	function keys(e: KeyboardEvent) {
		if ((e.target as HTMLElement).closest('input, select, textarea')) return;
		if (e.key === 'n' || e.key === 'N') toggleNightVision();
	}

	function choose(id: string) {
		prefs.placeId = id;
		savePrefs();
		placeOpen = false;
	}

	const isSky = $derived(page.url.pathname === '/');
	const place = $derived(app.places.length ? currentPlace() : null);
</script>

<svelte:window onkeydown={keys} />

<svg class="defs" aria-hidden="true" width="0" height="0">
	<filter id="nightvision" color-interpolation-filters="sRGB">
		<feColorMatrix type="matrix" values={nvMatrix} />
	</filter>
</svg>

<header class="bar" class:over={isSky}>
	<a class="brand" href="/" aria-label="Asteria home">
		<svg viewBox="0 0 64 64" width="26" height="26" aria-hidden="true">
			<path d="M32 6l5.2 15.8L53 27l-15.8 5.2L32 48l-5.2-15.8L11 27l15.8-5.2z" fill="var(--star)" />
			<circle cx="49" cy="49" r="3.2" fill="currentColor" />
			<circle cx="16" cy="51" r="2.2" fill="currentColor" />
		</svg>
		<span>Asteria</span>
	</a>
	<nav aria-label="Main">
		{#each links as l}
			<a href={l.href} aria-current={page.url.pathname === l.href ? 'page' : undefined}>{l.label}</a>
		{/each}
	</nav>
	<div class="tools">
		<div class="place">
			<button class="place-btn" onclick={() => (placeOpen = !placeOpen)} aria-expanded={placeOpen}>
				<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"
					><path d="M12 2a7 7 0 0 0-7 7c0 5 7 13 7 13s7-8 7-13a7 7 0 0 0-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5z" fill="currentColor" /></svg
				>
				{place?.name ?? '…'}
			</button>
			{#if placeOpen}
				<div class="menu" role="menu">
					{#each app.places as p}
						<button role="menuitem" class:on={p.id === prefs.placeId} onclick={() => choose(p.id)}>
							<span>{p.name}</span>
							<small>{p.lat.toFixed(2)}°, {p.lon.toFixed(2)}°</small>
						</button>
					{/each}
					<a href="/settings" onclick={() => (placeOpen = false)}>Manage places</a>
				</div>
			{/if}
		</div>
		<div class="theme" role="group" aria-label="Theme">
			<button class:on={prefs.theme === 'light'} onclick={() => setTheme('light')} title="Light" aria-label="Light theme">
				<svg viewBox="0 0 24 24" width="15" height="15"><circle cx="12" cy="12" r="4.5" fill="currentColor" /><g stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></g></svg>
			</button>
			<button class:on={prefs.theme === 'dark'} onclick={() => setTheme('dark')} title="Dark" aria-label="Dark theme">
				<svg viewBox="0 0 24 24" width="15" height="15"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" fill="currentColor" /></svg>
			</button>
			<button class:on={prefs.theme === 'red'} onclick={() => setTheme('red')} title="Night vision, red light only (N)" aria-label="Night vision red mode">
				<svg viewBox="0 0 24 24" width="15" height="15"><circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="2" /><circle cx="12" cy="12" r="3.5" fill="var(--nv-dot, #e0412f)" /></svg>
			</button>
		</div>
		<a class="gear" href="/settings" aria-label="Settings and data sources">
			<svg viewBox="0 0 24 24" width="17" height="17"><path d="M19.4 13a7.5 7.5 0 0 0 0-2l2-1.6-2-3.4-2.4 1a7 7 0 0 0-1.7-1L15 3.5h-4L10.6 6a7 7 0 0 0-1.7 1l-2.4-1-2 3.4L4.6 11a7.5 7.5 0 0 0 0 2l-2 1.6 2 3.4 2.4-1a7 7 0 0 0 1.7 1l.4 2.5h4l.4-2.5a7 7 0 0 0 1.7-1l2.4 1 2-3.4zM12 15.5a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7z" fill="currentColor" /></svg>
		</a>
	</div>
</header>

<nav class="tabs" aria-label="Sections">
	{#each links.slice(0, 4) as l}
		<a href={l.href} aria-current={page.url.pathname === l.href ? 'page' : undefined}>{l.label}</a>
	{/each}
	<a href="/more" aria-current={['/comets', '/satellites', '/space-weather', '/spaceflight', '/gallery', '/settings', '/more'].includes(page.url.pathname) ? 'page' : undefined}>More</a>
</nav>

{@render children()}

<style>
	.defs {
		position: absolute;
		width: 0;
		height: 0;
	}
	.bar {
		position: fixed;
		top: 0;
		left: 0;
		right: 0;
		z-index: 50;
		display: flex;
		align-items: center;
		gap: 22px;
		padding: 10px 18px;
		padding-top: max(10px, env(safe-area-inset-top));
		background: var(--glass);
		backdrop-filter: blur(14px) saturate(1.3);
		-webkit-backdrop-filter: blur(14px) saturate(1.3);
		border-bottom: 1px solid var(--rule);
		color: var(--glass-ink);
	}
	.bar.over {
		left: 12px;
		right: 12px;
		top: calc(12px + env(safe-area-inset-top));
		padding-top: 10px;
		border: 1px solid var(--rule);
		border-radius: var(--r-l);
		box-shadow: var(--shadow);
	}
	.brand {
		display: flex;
		align-items: center;
		gap: 8px;
		text-decoration: none;
		color: var(--ink);
		font-stretch: 125%;
		font-weight: 700;
		font-size: 1.1rem;
		letter-spacing: 0.01em;
	}
	nav {
		display: flex;
		gap: 2px;
		flex: 1;
		overflow-x: auto;
		scrollbar-width: none;
	}
	nav a {
		text-decoration: none;
		color: var(--ink-2);
		padding: 6px 11px;
		border-radius: 999px;
		font-weight: 520;
		font-size: 0.92rem;
		white-space: nowrap;
	}
	nav a:hover {
		background: var(--accent-soft);
		color: var(--ink);
	}
	nav a[aria-current='page'] {
		color: var(--ink);
		background: var(--accent-soft);
		box-shadow: inset 0 -2px 0 var(--star);
	}
	.tools {
		display: flex;
		gap: 10px;
		align-items: center;
		margin-left: auto;
	}
	.place {
		position: relative;
	}
	.place-btn {
		display: flex;
		align-items: center;
		gap: 6px;
		border: 1px solid var(--rule);
		background: var(--surface);
		border-radius: 999px;
		padding: 5px 12px 5px 9px;
		font-weight: 560;
		font-size: 0.9rem;
	}
	.menu {
		position: absolute;
		right: 0;
		top: calc(100% + 8px);
		background: var(--surface);
		border: 1px solid var(--rule);
		border-radius: var(--r-m);
		box-shadow: var(--shadow);
		min-width: 230px;
		padding: 6px;
		display: flex;
		flex-direction: column;
	}
	.menu button,
	.menu a {
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		text-align: left;
		border: 0;
		background: none;
		padding: 8px 10px;
		border-radius: var(--r-s);
		text-decoration: none;
		color: var(--ink);
	}
	.menu button:hover,
	.menu a:hover {
		background: var(--accent-soft);
	}
	.menu button.on {
		box-shadow: inset 3px 0 0 var(--star);
	}
	.menu small {
		color: var(--muted);
	}
	.menu a {
		color: var(--accent);
		border-top: 1px solid var(--rule);
		border-radius: 0;
		margin-top: 4px;
	}
	.theme {
		display: flex;
		border: 1px solid var(--rule);
		border-radius: 999px;
		padding: 2px;
		background: var(--surface);
	}
	.theme button {
		border: 0;
		background: none;
		border-radius: 999px;
		width: 30px;
		height: 26px;
		display: grid;
		place-items: center;
		color: var(--muted);
	}
	.theme button.on {
		background: var(--ink);
		color: var(--paper);
	}
	:global([data-theme='red']) .theme button.on {
		background: var(--accent-soft);
		color: var(--ink);
	}
	:global([data-theme='red']) nav a[aria-current='page'],
	:global([data-theme='red']) .tabs a[aria-current='page'] {
		box-shadow: inset 0 -2px 0 var(--ink-2);
	}
	.gear {
		color: var(--ink-2);
		display: grid;
		place-items: center;
		width: 32px;
		height: 32px;
		border-radius: 50%;
	}
	.gear:hover {
		background: var(--accent-soft);
	}
	.tabs {
		display: none;
	}
	@media (max-width: 900px) {
		.bar nav {
			display: none;
		}
		.bar {
			gap: 10px;
			padding: 8px 12px;
			padding-top: max(8px, env(safe-area-inset-top));
		}
		.bar.over {
			left: 8px;
			right: 8px;
			top: calc(8px + env(safe-area-inset-top));
			padding-top: 8px;
		}
		.tabs {
			display: flex;
			position: fixed;
			z-index: 50;
			bottom: 0;
			left: 0;
			right: 0;
			justify-content: space-around;
			background: var(--glass);
			backdrop-filter: blur(14px);
			-webkit-backdrop-filter: blur(14px);
			border-top: 1px solid var(--rule);
			padding: 6px 4px max(6px, env(safe-area-inset-bottom));
		}
		.tabs a {
			flex: 1;
			text-align: center;
			text-decoration: none;
			color: var(--muted);
			font-size: 0.78rem;
			font-weight: 560;
			padding: 6px 2px;
			border-radius: var(--r-s);
		}
		.tabs a[aria-current='page'] {
			color: var(--ink);
			box-shadow: inset 0 2px 0 var(--star);
		}
		.gear {
			display: none;
		}
	}
	@media (max-width: 480px) {
		.brand span {
			display: none;
		}
	}
</style>
