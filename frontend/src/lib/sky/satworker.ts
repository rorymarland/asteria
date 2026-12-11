/// <reference lib="webworker" />
// Propagates satellites off the main thread with SGP4 (satellite.js).
import * as sat from 'satellite.js';

interface Tle {
	name: string;
	norad: number;
	l1: string;
	l2: string;
	group: string;
}

let recs: { rec: sat.SatRec; norad: number }[] = [];
const RE = 6378.137;

self.onmessage = (e: MessageEvent) => {
	const msg = e.data;
	if (msg.type === 'load') {
		recs = [];
		for (const t of msg.tles as Tle[]) {
			try {
				const rec = sat.twoline2satrec(t.l1, t.l2);
				recs.push({ rec, norad: t.norad });
			} catch {
				/* skip malformed */
			}
		}
		return;
	}
	if (msg.type === 'propagate') {
		const { time, lat, lon, elev, sun, track } = msg as {
			time: number;
			lat: number;
			lon: number;
			elev: number;
			sun: [number, number, number];
			track?: number;
		};
		const date = new Date(time);
		const gmst = sat.gstime(date);
		const obs = { latitude: lat * (Math.PI / 180), longitude: lon * (Math.PI / 180), height: elev / 1000 };
		// out: az, alt, range, sunlit, lat, lon, height per satellite
		const out = new Float32Array(recs.length * 7);
		for (let i = 0; i < recs.length; i++) {
			const o = i * 7;
			out[o + 1] = -99;
			const pv = sat.propagate(recs[i].rec, date);
			const p = pv.position;
			if (!p || typeof p === 'boolean') continue;
			const ecf = sat.eciToEcf(p, gmst);
			const look = sat.ecfToLookAngles(obs, ecf);
			const gd = sat.eciToGeodetic(p, gmst);
			out[o] = (look.azimuth * 180) / Math.PI;
			out[o + 1] = (look.elevation * 180) / Math.PI;
			out[o + 2] = look.rangeSat;
			// Cylindrical Earth-shadow test using the Sun's direction (unit vector, equatorial)
			const d = p.x * sun[0] + p.y * sun[1] + p.z * sun[2];
			let lit = 1;
			if (d < 0) {
				const px = p.x - d * sun[0];
				const py = p.y - d * sun[1];
				const pz = p.z - d * sun[2];
				if (Math.sqrt(px * px + py * py + pz * pz) < RE) lit = 0;
			}
			out[o + 3] = lit;
			out[o + 4] = (gd.latitude * 180) / Math.PI;
			out[o + 5] = (gd.longitude * 180) / Math.PI;
			out[o + 6] = gd.height;
		}
		let trackPts: number[] | null = null;
		if (track !== undefined) {
			const idx = recs.findIndex((r) => r.norad === track);
			if (idx >= 0) {
				trackPts = [];
				for (let m = -10; m <= 20; m += 0.5) {
					const d = new Date(time + m * 60000);
					const pv = sat.propagate(recs[idx].rec, d);
					const p = pv.position;
					if (!p || typeof p === 'boolean') continue;
					const g = sat.gstime(d);
					const look = sat.ecfToLookAngles(obs, sat.eciToEcf(p, g));
					const gd = sat.eciToGeodetic(p, g);
					trackPts.push(
						(look.azimuth * 180) / Math.PI,
						(look.elevation * 180) / Math.PI,
						m,
						(gd.latitude * 180) / Math.PI,
						(gd.longitude * 180) / Math.PI
					);
				}
			}
		}
		(self as unknown as Worker).postMessage({ type: 'positions', time, data: out, track: trackPts }, [out.buffer]);
	}
};
