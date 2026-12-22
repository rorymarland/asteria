// Phone orientation -> where the back of the phone points.
const D = Math.PI / 180;

/** Direction of the rear camera from W3C alpha/beta/gamma, with alpha measured from true-ish north. */
export function cameraDirection(alpha: number, beta: number, gamma: number): { az: number; alt: number } {
	const a = alpha * D,
		b = beta * D,
		g = gamma * D;
	// third column of Rz(alpha) Rx(beta) Ry(gamma) is the screen normal; the camera looks the other way
	const e = -(Math.cos(a) * Math.sin(g) + Math.sin(a) * Math.sin(b) * Math.cos(g));
	const n = -(Math.sin(a) * Math.sin(g) - Math.cos(a) * Math.sin(b) * Math.cos(g));
	const u = -Math.cos(b) * Math.cos(g);
	return { az: (Math.atan2(e, n) / D + 360) % 360, alt: Math.asin(Math.max(-1, Math.min(1, u))) / D };
}

const wrap = (d: number) => ((d + 540) % 360) - 180;

/**
 * Turns a stream of orientation events into a steady view direction. iPhones give alpha from an
 * arbitrary zero plus a separate compass heading that is only trustworthy while the phone is
 * tilted below upright, so the offset between the two is learnt then and held as you look up.
 */
export class Pointer {
	private offset: number | null = null;
	private view: { az: number; alt: number } | null = null;

	update(ev: { alpha: number | null; beta: number | null; gamma: number | null; heading?: number | null; absolute?: boolean }) {
		if (ev.alpha === null || ev.beta === null || ev.gamma === null) return null;
		if (ev.absolute) this.offset = 0;
		else if (ev.heading !== null && ev.heading !== undefined && ev.heading >= 0 && (Math.abs(ev.beta) < 70 || this.offset === null)) {
			const want = wrap(360 - ev.heading - ev.alpha);
			this.offset = this.offset === null ? want : this.offset + wrap(want - this.offset) * 0.05;
		}
		const d = cameraDirection(ev.alpha + (this.offset ?? 0), ev.beta, ev.gamma);
		if (!this.view) this.view = d;
		else {
			// light smoothing: steady in the hand, but no visible lag on a real sweep
			const move = Math.hypot(wrap(d.az - this.view.az) * Math.cos(d.alt * D), d.alt - this.view.alt);
			const k = move > 6 ? 0.6 : 0.22;
			this.view = { az: (this.view.az + wrap(d.az - this.view.az) * k + 360) % 360, alt: this.view.alt + (d.alt - this.view.alt) * k };
		}
		return this.view;
	}
}
