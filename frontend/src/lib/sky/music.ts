// "Listen": the sky as a slow generative piece. A line sweeps the horizon once a minute and every
// bright star it crosses rings. Altitude sets pitch, brightness sets loudness, colour sets how
// bright the tone is, and direction sets where it sits between your ears. Planets are low, long
// notes. The drone underneath follows the live solar wind.

// D dorian without its semitones, so any combination of stars is consonant
const SCALE = [0, 2, 3, 7, 9];
const ROOT = 146.83; // D3

export const PLANET_DEGREE: Record<string, number> = { Moon: -5, Mercury: 3, Venus: 2, Mars: -3, Jupiter: -7, Saturn: -10, Uranus: -12, Neptune: -15 };

function degreeHz(d: number): number {
	const oct = Math.floor(d / SCALE.length);
	return ROOT * 2 ** (oct + SCALE[((d % SCALE.length) + SCALE.length) % SCALE.length] / 12);
}

export class SkyMusic {
	readonly out: GainNode;
	private send: GainNode;
	private droneFilter: BiquadFilterNode;
	private droneGain: GainNode;
	private wobble: OscillatorNode;
	private wobbleDepth: GainNode;
	private live = 0;

	constructor(readonly ctx: BaseAudioContext) {
		const limiter = ctx.createDynamicsCompressor();
		limiter.threshold.value = -14;
		limiter.ratio.value = 8;
		limiter.connect(ctx.destination);
		this.out = ctx.createGain();
		this.out.gain.value = 0;
		this.out.connect(limiter);

		// Reverb from a decaying noise burst, plus a dotted echo feeding into it
		const len = Math.floor(ctx.sampleRate * 4.5);
		const ir = ctx.createBuffer(2, len, ctx.sampleRate);
		for (let c = 0; c < 2; c++) {
			const d = ir.getChannelData(c);
			let lp = 0;
			for (let i = 0; i < len; i++) {
				const u = i / len;
				lp += (Math.random() * 2 - 1 - lp) * (0.55 - 0.45 * u); // darker as it fades
				d[i] = lp * (1 - u) ** 3;
			}
		}
		const verb = ctx.createConvolver();
		verb.buffer = ir;
		const wet = ctx.createGain();
		wet.gain.value = 0.9;
		this.send = ctx.createGain();
		this.send.gain.value = 0.55;
		const echo = ctx.createDelay(2);
		echo.delayTime.value = 0.66;
		const fb = ctx.createGain();
		fb.gain.value = 0.38;
		this.send.connect(verb);
		this.send.connect(echo);
		echo.connect(fb).connect(echo);
		echo.connect(verb);
		verb.connect(wet).connect(this.out);

		// Drone: root and fifth, slightly detuned
		this.droneFilter = ctx.createBiquadFilter();
		this.droneFilter.type = 'lowpass';
		this.droneFilter.frequency.value = 260;
		this.droneFilter.Q.value = 1.5;
		this.droneGain = ctx.createGain();
		this.droneGain.gain.value = 0.05;
		for (const [f, det] of [[ROOT / 2, -5], [ROOT / 2, 6], [ROOT * 0.75, 3], [ROOT / 4, 0]] as const) {
			const o = ctx.createOscillator();
			o.type = 'sawtooth';
			o.frequency.value = f;
			o.detune.value = det;
			o.connect(this.droneFilter);
			o.start();
		}
		this.wobble = ctx.createOscillator();
		this.wobble.frequency.value = 0.07;
		this.wobbleDepth = ctx.createGain();
		this.wobbleDepth.gain.value = 90;
		this.wobble.connect(this.wobbleDepth).connect(this.droneFilter.frequency);
		this.wobble.start();
		this.droneFilter.connect(this.droneGain);
		this.droneGain.connect(this.out);
		this.droneGain.connect(this.send);
	}

	/** Solar wind speed opens the drone's filter; Kp makes it restless. */
	weather(speed: number | null, kp: number | null) {
		const t = this.ctx.currentTime;
		const v = Math.max(0, Math.min(1, ((speed ?? 400) - 280) / 520));
		this.droneFilter.frequency.linearRampToValueAtTime(190 + 620 * v, t + 3);
		const k = Math.max(0, Math.min(9, kp ?? 2));
		this.wobble.frequency.linearRampToValueAtTime(0.05 + k * 0.05, t + 3);
		this.wobbleDepth.gain.linearRampToValueAtTime(50 + k * 45, t + 3);
	}

	fade(to: number, seconds: number) {
		const g = this.out.gain;
		const t = this.ctx.currentTime;
		g.cancelScheduledValues(t);
		g.setValueAtTime(g.value, t);
		g.linearRampToValueAtTime(to, t + seconds);
	}

	star(alt: number, mag: number, bv: number, pan: number, when = this.ctx.currentTime) {
		if (this.live > 28) return;
		const degree = Math.round((alt / 90) * 14) + 2;
		const loud = Math.max(0.025, 0.17 * 10 ** (-0.14 * (mag + 1)));
		const decay = 1.4 + Math.max(0, 3 - mag) * 0.7;
		const cutoff = 5200 - Math.max(-0.3, Math.min(1.9, bv)) * 2100; // blue stars glassy, red ones mellow
		this.tone(degreeHz(degree), loud, 0.006, decay, pan, when, [[1, 1], [2.003, 0.32], [3.99, 0.12]], cutoff);
	}

	planet(name: string, pan: number, when = this.ctx.currentTime) {
		this.tone(degreeHz(PLANET_DEGREE[name] ?? 0), 0.16, 0.5, 6, pan * 0.6, when, [[1, 1], [1.004, 0.8], [2, 0.25]], 900);
	}

	private tone(hz: number, gain: number, attack: number, decay: number, pan: number, when: number, partials: [number, number][], cutoff: number) {
		const { ctx } = this;
		const env = ctx.createGain();
		env.gain.setValueAtTime(0, when);
		env.gain.linearRampToValueAtTime(gain, when + attack);
		env.gain.exponentialRampToValueAtTime(0.0001, when + attack + decay);
		const lp = ctx.createBiquadFilter();
		lp.type = 'lowpass';
		lp.frequency.value = cutoff;
		const p = ctx.createStereoPanner();
		p.pan.value = Math.max(-0.9, Math.min(0.9, pan));
		const stop = when + attack + decay + 0.05;
		let last: OscillatorNode | null = null;
		for (const [ratio, level] of partials) {
			const o = ctx.createOscillator();
			o.frequency.value = hz * ratio;
			const g = ctx.createGain();
			g.gain.value = level;
			o.connect(g).connect(env);
			o.start(when);
			o.stop(stop);
			last = o;
		}
		env.connect(lp).connect(p);
		p.connect(this.out);
		p.connect(this.send);
		this.live++;
		last!.onended = () => {
			this.live--;
			p.disconnect();
		};
	}
}
