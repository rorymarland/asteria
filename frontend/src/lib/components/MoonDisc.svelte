<script lang="ts">
	// Moon phase drawn from the phase angle (0 new, 180 full). Waxing lit on the right (northern hemisphere).
	let { phase = 0, size = 96, illum = null }: { phase: number; size?: number; illum?: number | null } = $props();
	const k = $derived(illum ?? (1 - Math.cos((phase * Math.PI) / 180)) / 2);
	const waxing = $derived(phase < 180);
	const r = $derived(size / 2 - 1);
	const tx = $derived((2 * k - 1) * r);
	// lit limb semicircle + terminator ellipse
	const d = $derived.by(() => {
		const c = size / 2;
		const s = waxing ? 1 : 0;
		const top = `${c},${c - r}`;
		const bottom = `${c},${c + r}`;
		const ex = Math.abs(tx);
		const sweep2 = waxing ? (tx > 0 ? 1 : 0) : tx > 0 ? 0 : 1;
		return `M${top} A${r},${r} 0 0 ${s} ${bottom} A${ex},${r} 0 0 ${sweep2} ${top}Z`;
	});
</script>

<svg width={size} height={size} viewBox="0 0 {size} {size}" role="img" aria-label="Moon {Math.round(k * 100)}% illuminated">
	<defs>
		<radialGradient id="mg" cx="45%" cy="40%" r="70%">
			<stop offset="0%" stop-color="#f6f3e8" />
			<stop offset="100%" stop-color="#cfc9b6" />
		</radialGradient>
	</defs>
	<circle cx={size / 2} cy={size / 2} r={r} fill="#2a2f3d" />
	<path {d} fill="url(#mg)" />
	<circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgba(0,0,0,0.15)" />
</svg>
