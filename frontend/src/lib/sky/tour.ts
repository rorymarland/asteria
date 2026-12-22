// Builds tonight's guided tour: a short, ordered walk through what is really up from here.
import * as A from 'astronomy-engine';
import { api } from '$lib/api';
import { currentPlace, simNow } from '$lib/state.svelte';
import { compass, hm } from '$lib/format';
import { DSO_TYPES } from './catalog';
import { cometState, loadComets, shortName } from './comets';

export interface Stop {
	id: string;
	name: string;
	time: number;
	fov: number;
	where: string;
	text: string;
	/** Worth a look in the eyepiece view. */
	optics: boolean;
}

const BLURB: Record<string, string> = {
	moon: 'Look along the edge between light and dark, where low sunlight throws crater walls into relief. Binoculars are plenty.',
	mercury: 'A quick one: it never strays far from the Sun, so catch it low in the twilight.',
	venus: 'The brightest thing in the night sky after the Moon. A small telescope shows it has phases, just as the Moon does.',
	mars: 'Its steady orange colour gives it away. It is small, so a telescope helps most in the months around opposition.',
	jupiter: 'Hold binoculars still and you can see up to four moons lined up beside it, the ones Galileo followed in 1610.',
	saturn: 'Any telescope at 25× or more shows the rings. To the eye it is a calm, yellowish star that does not twinkle.',
	M31: 'The Andromeda Galaxy, about 2.5 million light years away and the furthest thing most people ever see unaided. Look slightly to one side of it.',
	M42: 'The Orion Nebula: a cloud of gas lit by stars being born inside it, about 1,300 light years away. Visible to the eye as the fuzzy star in Orion’s sword.',
	M45: 'The Pleiades, a young star cluster about 440 light years off. Most people count six stars by eye; binoculars show dozens.',
	M13: 'The Great Hercules Cluster: several hundred thousand old stars packed into a ball about 145 light years across.',
	M44: 'The Beehive, a loose cluster in Cancer that fills a binocular field.',
	M35: 'An open cluster at the feet of Gemini, about as wide as the full Moon.',
	M36: 'One of three clusters strung through Auriga. Sweep on to find M37 and M38 nearby.',
	M37: 'The richest of the three Auriga clusters, with hundreds of faint stars.',
	M38: 'The loosest of the three Auriga clusters.',
	M81: 'Bode’s Galaxy, 12 million light years away. M82 sits in the same low-power field.',
	M82: 'The Cigar Galaxy, seen edge-on and furiously making stars. M81 is right beside it.',
	M57: 'The Ring Nebula: a shell of gas thrown off by a dying star. Needs a telescope and about 50×.',
	M27: 'The Dumbbell Nebula, the easiest planetary nebula to find with binoculars.',
	M33: 'The Triangulum Galaxy. Large but faint, so it needs a dark sky and low power.',
	M15: 'A dense globular cluster more than 12 billion years old.',
	M92: 'A bright globular cluster that sits in the shadow of its neighbour, M13.',
	M34: 'An easy open cluster in Perseus, good in binoculars.',
	M39: 'A large, scattered cluster in Cygnus, made for binoculars.',
	M41: 'An open cluster just below Sirius.',
	M47: 'A bright, coarse cluster in Puppis, next door to the fainter M46.',
	M103: 'A small, neat cluster beside the W of Cassiopeia.',
	M52: 'A rich cluster on the edge of Cassiopeia.'
};
const BY_TYPE: Record<string, string> = {
	oc: 'An open cluster: stars born together from one cloud and slowly drifting apart. Start with binoculars.',
	gc: 'A globular cluster: a tight ball of very old stars orbiting our galaxy. A telescope starts to pick out single stars.',
	pn: 'A planetary nebula: gas shed by a star like the Sun at the end of its life. Small, so use some magnification.'
};

function altAz(ra: number, dec: number, t: number) {
	const p = currentPlace();
	const at = A.MakeTime(new Date(t));
	const v = A.RotateVector(A.Rotation_EQJ_HOR(at, new A.Observer(p.lat, p.lon, p.elevation ?? 0)), A.VectorFromSphere(new A.Spherical(dec, ra, 1), at));
	const h = A.HorizonFromVector(v, 'normal');
	return { alt: h.lat, az: h.lon };
}

const where = (ra: number, dec: number, t: number) => {
	const h = altAz(ra, dec, t);
	return `${Math.round(h.alt)}° up in the ${compass(h.az)}`;
};

export async function buildTour(): Promise<{ stops: Stop[]; start: number }> {
	const [night, comets, passes] = await Promise.all([
		api('/api/tonight', {}, true),
		loadComets().catch(() => []),
		api('/api/satellites/passes', { days: 2 }, true).catch(() => ({ passes: [] }))
	]);
	const now = simNow();
	const dusk = Date.parse(night.twilight.nautical.dusk ?? night.sunset ?? '') || now;
	const dawn = Date.parse(night.twilight.nautical.dawn ?? night.sunrise ?? '') || now + 8 * 3600_000;
	const start = now > dusk && now < dawn ? now : dusk;
	const MIN = 60_000;

	/** As soon as it is comfortably up, otherwise at its best. */
	const pick = (ra: number, dec: number, best: string | null, low: number): number | null => {
		if (!best) return null; // never clears the local horizon in darkness
		for (const want of [low, low * 0.6]) for (let t = start; t <= dawn; t += 10 * MIN) if (altAz(ra, dec, t).alt >= want) return t;
		const b = Date.parse(best);
		return b >= start && b <= dawn ? b : null;
	};

	const raw: (Omit<Stop, 'where'> & { ra: number; dec: number })[] = [];
	const add = (id: string, name: string, ra: number, dec: number, best: string | null, fov: number, text: string, low = 20) => {
		const time = pick(ra, dec, best, low);
		if (time !== null) raw.push({ id, name, ra, dec, time, fov, text, optics: true });
	};

	if (night.moon.illumination > 0.03) {
		// the Moon moves half its own width an hour, so use a clear daytime-free moment from its curve
		const c = night.curves;
		let bi = -1;
		c.times.forEach((t: string, i: number) => {
			const tt = Date.parse(t);
			if (tt >= start && tt <= dawn && c.moon[i] > 10 && (bi < 0 || c.moon[i] > c.moon[bi])) bi = i;
		});
		if (bi >= 0) add('moon', 'The Moon', night.moon.ra, night.moon.dec, c.times[bi], 12, `${night.moon.phase_name}, ${Math.round(night.moon.illumination * 100)}% lit. ${night.moon.illumination > 0.93 ? 'This close to full it is bright and nearly shadowless: look for the dark lava seas and the rays splashed out from Tycho in the south.' : BLURB.moon}`, 15);
	}
	for (const p of night.planets) if (p.visible && p.mag < 3) add(p.id, p.name, p.ra, p.dec, p.best_time, 14, BLURB[p.id] ?? '', 20);

	// Up to five deep-sky stops, no more than two of any one type
	const count: Record<string, number> = {};
	let deep = 0;
	for (const d of night.targets) {
		if (deep >= 5) break;
		if ((count[d.type] ?? 0) >= 2) continue;
		const before = raw.length;
		add(d.id, d.name ? `${d.name} (${d.id})` : d.id, d.ra, d.dec, d.best_time, 22, BLURB[d.id] ?? BY_TYPE[d.type] ?? `${DSO_TYPES[d.type] ?? 'A deep-sky object'}, magnitude ${d.mag}.`, 30);
		if (raw.length > before) {
			deep++;
			count[d.type] = (count[d.type] ?? 0) + 1;
		}
	}
	const comet = comets.find((c) => c.mag < 12 && c.best_time);
	if (comet) {
		const st = cometState(comet, A.MakeTime(new Date(start)));
		add(comet.id, `Comet ${shortName(comet.name)}`, st.ra, st.dec, comet.best_time, 20, `Predicted near magnitude ${comet.mag.toFixed(0)}, so it takes ${comet.mag < 9 ? 'binoculars' : 'a decent telescope'} and a dark sky. The tail always points away from the Sun.`, 20);
	}

	raw.sort((a, b) => a.time - b.time);
	const stops: Stop[] = [];
	let clock = start;
	for (const r of raw) {
		clock = Math.max(clock, r.time);
		stops.push({ id: r.id, name: r.name, time: clock, fov: r.fov, text: r.text, optics: r.optics, where: where(r.ra, r.dec, clock) });
		clock += 6 * MIN;
	}
	const iss = passes.passes.find((p: any) => p.norad === 25544 && p.visible && Date.parse(p.seen?.top.time ?? p.max.time) > start && Date.parse(p.rise.time) < dawn);
	if (iss) {
		const top = iss.seen?.top ?? iss.max;
		stops.push({
			id: 'sat:25544',
			name: 'International Space Station',
			time: Date.parse(top.time),
			fov: 80,
			optics: false,
			where: `${Math.round(top.alt)}° up in the ${compass(top.az)}`,
			text: `A bright, steady light crossing the sky in a few minutes, starting ${hm(iss.seen?.from.time ?? iss.rise.time)} in the ${compass(iss.seen?.from.az ?? iss.rise.az)}${iss.seen?.enters_shadow ? ` and fading out at ${hm(iss.seen.until.time)} as it flies into Earth's shadow` : ''}.`
		});
	}
	stops.sort((a, b) => a.time - b.time);
	return { stops, start };
}
