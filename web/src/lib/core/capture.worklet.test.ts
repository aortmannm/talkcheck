import { beforeAll, describe, expect, it } from "vitest";

type Ctor = new (options?: {
	processorOptions?: { inRate?: number };
}) => {
	process(inputs: Float32Array[][]): boolean;
};
let Capture: Ctor;

beforeAll(async () => {
	// the worklet's globals, as the audio thread provides them
	const g = globalThis as Record<string, unknown>;
	g.AudioWorkletProcessor = class {
		port = {
			posted: [] as ArrayBuffer[],
			postMessage(b: ArrayBuffer) {
				this.posted.push(b);
			},
		};
	};
	g.registerProcessor = (_name: string, ctor: Ctor) => {
		Capture = ctor;
	};
	await import("./capture.worklet.ts");
});

function run(inRate: number, seconds: number, f: (t: number) => number) {
	const p = new Capture({ processorOptions: { inRate } });
	const n = Math.round(inRate * seconds);
	for (let i = 0; i < n; i += 128) {
		const block = new Float32Array(Math.min(128, n - i)).map((_, j) => f((i + j) / inRate));
		p.process([[block]]);
	}
	const posted = (p as unknown as { port: { posted: ArrayBuffer[] } }).port.posted;
	return posted.map((b) => new Int16Array(b));
}

describe("capture worklet", () => {
	it("sends 250 ms frames at 16 kHz unchanged", () => {
		const frames = run(16000, 1, () => 0.5);
		expect(frames).toHaveLength(4);
		expect(frames.every((f) => f.length === 4000 && f.every((x) => x === 16383))).toBe(true);
	});

	it("brings 48 kHz and 44.1 kHz down to 16 kHz, keeping the speech band", () => {
		for (const rate of [48000, 44100]) {
			const frames = run(rate, 1, (t) => Math.sin(2 * Math.PI * 440 * t) * 0.5);
			expect(frames).toHaveLength(4); // 1 s of audio = 16000 samples
			const all = Int16Array.from(frames.flatMap((f) => [...f]));
			const peak = Math.max(...all.map(Math.abs));
			expect(peak).toBeGreaterThan(15000); // 440 Hz passes the box filter nearly unchanged
		}
	});

	it("damps what is above 8 kHz instead of folding it into speech", () => {
		const frames = run(48000, 0.5, (t) => Math.sin(2 * Math.PI * 16000 * t) * 0.5);
		const all = Int16Array.from(frames.flatMap((f) => [...f]));
		expect(Math.max(...all.map(Math.abs))).toBeLessThan(1000);
	});
});
