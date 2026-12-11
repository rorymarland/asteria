import { tz } from './state.svelte';

const cache = new Map<string, Intl.DateTimeFormat>();
function fmt(opts: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
	const key = JSON.stringify(opts) + tz();
	let f = cache.get(key);
	if (!f) {
		f = new Intl.DateTimeFormat('en-GB', { timeZone: tz(), hourCycle: 'h23', ...opts });
		cache.set(key, f);
	}
	return f;
}

const toDate = (t: string | number | Date) => (t instanceof Date ? t : new Date(t));

export function hm(t: string | number | Date | null | undefined): string {
	if (t === null || t === undefined) return '—';
	return fmt({ hour: '2-digit', minute: '2-digit' }).format(toDate(t));
}

export function hms(t: string | number | Date): string {
	return fmt({ hour: '2-digit', minute: '2-digit', second: '2-digit' }).format(toDate(t));
}

export function day(t: string | number | Date): string {
	return fmt({ weekday: 'short', day: 'numeric', month: 'short' }).format(toDate(t));
}

export function dayLong(t: string | number | Date): string {
	return fmt({ weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(toDate(t));
}

export function dayHm(t: string | number | Date | null | undefined): string {
	if (!t) return '—';
	return `${day(t)}, ${hm(t)}`;
}

export function monthYear(t: string | number | Date): string {
	return fmt({ month: 'long', year: 'numeric' }).format(toDate(t));
}

export function localDateKey(t: string | number | Date): string {
	const p = fmt({ year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(toDate(t));
	const g = (k: string) => p.find((x) => x.type === k)?.value;
	return `${g('year')}-${g('month')}-${g('day')}`;
}

export function relative(t: string | number | Date, now = Date.now()): string {
	const d = toDate(t).getTime() - now;
	const a = Math.abs(d);
	const s = d >= 0 ? 'in ' : '';
	const e = d < 0 ? ' ago' : '';
	if (a < 60_000) return d >= 0 ? 'now' : 'just now';
	if (a < 3_600_000) return `${s}${Math.round(a / 60_000)} min${e}`;
	if (a < 48 * 3_600_000) {
		const h = Math.floor(a / 3_600_000);
		const m = Math.round((a % 3_600_000) / 60_000);
		return `${s}${h} h${m ? ` ${m} min` : ''}${e}`;
	}
	return `${s}${Math.round(a / 86_400_000)} days${e}`;
}

export function compass(az: number): string {
	const pts = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];
	return pts[Math.round((((az % 360) + 360) % 360) / 22.5) % 16];
}

export function deg(v: number | null | undefined, dp = 0): string {
	return v === null || v === undefined ? '—' : `${v.toFixed(dp)}°`;
}

export function raStr(raDeg: number): string {
	const h = (((raDeg / 15) % 24) + 24) % 24;
	const hh = Math.floor(h);
	const mm = Math.floor((h - hh) * 60);
	const ss = Math.round(((h - hh) * 60 - mm) * 60);
	return `${hh}h ${String(mm).padStart(2, '0')}m ${String(ss).padStart(2, '0')}s`;
}

export function decStr(dec: number): string {
	const s = dec < 0 ? '−' : '+';
	const a = Math.abs(dec);
	const d = Math.floor(a);
	const m = Math.floor((a - d) * 60);
	const sec = Math.round(((a - d) * 60 - m) * 60);
	return `${s}${d}° ${String(m).padStart(2, '0')}′ ${String(sec).padStart(2, '0')}″`;
}

export function km(v: number | null | undefined): string {
	if (v === null || v === undefined) return '—';
	if (v > 1e9) return `${(v / 1e9).toFixed(2)} billion km`;
	if (v > 1e6) return `${(v / 1e6).toFixed(1)} million km`;
	return `${Math.round(v).toLocaleString('en-GB')} km`;
}

export function age(epochSeconds: number | null | undefined): string {
	if (!epochSeconds) return 'never';
	return relative(epochSeconds * 1000);
}
