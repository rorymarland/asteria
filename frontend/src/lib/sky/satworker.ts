/// <reference lib="webworker" />
// Propagates satellites off the main thread with SGP4 (satellite.js).
import * as sat from 'satellite.js';

interface Sat {
	name: string;
	norad: number;
	/** epoch, mean motion, eccentricity, inclination, node, arg. perigee, mean anomaly, B*, ndot, nddot */
	el: [string, number, number, number, number, number, number, number, number, number];
	group: string;
}

// One slot per satellite sent, null if unusable, so results always line up with the caller's list
let recs: (sat.SatRec | null)[] = [];
let ids: number[] = [];
let version = 0;
const RE = 6378.137;

function build(s: Sat): sat.SatRec | null {
	try {
		const [EPOCH, MEAN_MOTION, ECCENTRICITY, INCLINATION, RA_OF_ASC_NODE, ARG_OF_PERICENTER, MEAN_ANOMALY, BSTAR, MEAN_MOTION_DOT, MEAN_MOTION_DDOT] = s.el;
		const rec = sat.json2satrec({
			OBJECT_NAME: s.name,
			OBJECT_ID: '',
			EPOCH,
			MEAN_MOTION,
			ECCENTRICITY,
			INCLINATION,
			RA_OF_ASC_NODE,
			ARG_OF_PERICENTER,
			MEAN_ANOMALY,
			EPHEMERIS_TYPE: 0,
			CLASSIFICATION_TYPE: 'U',
			NORAD_CAT_ID: s.norad,
			ELEMENT_SET_NO: 0,
			REV_AT_EPOCH: 0,
			BSTAR,
			MEAN_MOTION_DOT,
			MEAN_MOTION_DDOT
		} as sat.OMMJsonObject);
		return rec.error ? null : rec;
	} catch {
		return null;
	}
}

self.onmessage = (e: MessageEvent) => {
	const msg = e.data;
	if (msg.type === 'load') {
		const list = msg.sats as Sat[];
		recs = list.map(build);
		ids = list.map((s) => s.norad);
		version = msg.version ?? 0;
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
			const rec = recs[i];
			if (!rec) continue;
			const p = sat.propagate(rec, date)?.position;
			if (!p || typeof p === 'boolean' || !Number.isFinite(p.x)) continue;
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
		const rec = track !== undefined ? recs[ids.indexOf(track)] : null;
		if (rec) {
			trackPts = [];
			for (let m = -10; m <= 20; m += 0.5) {
				const d = new Date(time + m * 60000);
				const p = sat.propagate(rec, d)?.position;
				if (!p || typeof p === 'boolean') continue;
				const g = sat.gstime(d);
				const look = sat.ecfToLookAngles(obs, sat.eciToEcf(p, g));
				const gd = sat.eciToGeodetic(p, g);
				trackPts.push((look.azimuth * 180) / Math.PI, (look.elevation * 180) / Math.PI, m, (gd.latitude * 180) / Math.PI, (gd.longitude * 180) / Math.PI);
			}
		}
		(self as unknown as Worker).postMessage({ type: 'positions', time, version, data: out, track: trackPts }, [out.buffer]);
	}
};
