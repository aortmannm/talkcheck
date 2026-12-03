// AudioWorklet: microphone -> Int16 frames of 250 ms (4000 samples at 16 kHz).
// Loaded with `audioWorklet.addModule`; runs on the audio thread, so no imports.

declare class AudioWorkletProcessor {
	readonly port: MessagePort;
}
declare function registerProcessor(
	name: string,
	ctor: new (options?: { processorOptions?: { inRate?: number } }) => AudioWorkletProcessor,
): void;

const FRAME = 4000;
const SR = 16000;

/**
 * Takes the microphone at the context's rate. Normally that is 16 kHz already; Firefox cannot
 * connect a microphone to a 16 kHz context, so there it runs at the device rate (e.g. 48 kHz)
 * and each output sample is the mean of the input samples in its 1/16000 s (a box filter, so
 * the higher frequencies do not fold back into speech).
 */
class Capture extends AudioWorkletProcessor {
	private readonly step: number;
	private out = new Float32Array(FRAME);
	private n = 0;
	private sum = 0;
	private cnt = 0;
	private seen = 0; // input samples so far
	private edge: number; // input position where the current output sample ends

	constructor(options?: { processorOptions?: { inRate?: number } }) {
		super();
		this.step = Math.max(1, (options?.processorOptions?.inRate ?? SR) / SR);
		this.edge = this.step;
	}

	process(inputs: Float32Array[][]): boolean {
		const ch = inputs[0]?.[0];
		if (!ch) return true;
		for (let i = 0; i < ch.length; i++) {
			this.sum += ch[i] ?? 0;
			this.cnt++;
			this.seen++;
			if (this.seen >= this.edge) {
				this.out[this.n++] = this.sum / this.cnt;
				this.sum = 0;
				this.cnt = 0;
				this.edge += this.step;
				if (this.n === FRAME) this.flush();
			}
		}
		return true;
	}

	private flush(): void {
		const pcm = new Int16Array(FRAME);
		for (let i = 0; i < FRAME; i++) pcm[i] = Math.max(-1, Math.min(1, this.out[i] ?? 0)) * 32767;
		this.port.postMessage(pcm.buffer, [pcm.buffer]);
		this.n = 0;
	}
}

registerProcessor("capture", Capture);
