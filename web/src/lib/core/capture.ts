// Microphone and recordings as 16 kHz Int16 PCM, plus the screen wake lock.

import workletUrl from "./capture.worklet.ts?worker&url";
import { SR } from "./format";
import { toInt16 } from "./wav";

export function micConstraints(deviceId: string): MediaStreamConstraints {
	return {
		audio: {
			deviceId: deviceId ? { exact: deviceId } : undefined,
			channelCount: 1,
			echoCancellation: true,
			noiseSuppression: true,
			autoGainControl: true,
		},
	};
}

/**
 * Phones list their one built-in mic several times ("Speakerphone", "Headset earpiece"):
 * a choice only makes sense when something else is connected (headset, Bluetooth, USB).
 */
export function onlyBuiltInMics(devices: Pick<MediaDeviceInfo, "label">[], coarsePointer: boolean): boolean {
	const builtIn = /speakerphone|earpiece|iphone|ipad|built-?in|front|back|bottom|top|^$/i;
	return coarsePointer && devices.every((d) => builtIn.test(d.label));
}

export async function listMicrophones(): Promise<MediaDeviceInfo[]> {
	return (await navigator.mediaDevices.enumerateDevices()).filter(
		(d) => d.kind === "audioinput" && d.deviceId && d.deviceId !== "default",
	);
}

/** Level of a stream in percent (-60 … -10 dB), reported every animation frame. */
export function levelMeter(stream: MediaStream, onLevel: (percent: number) => void): () => void {
	const ctx = new AudioContext();
	const an = ctx.createAnalyser();
	an.fftSize = 1024;
	ctx.createMediaStreamSource(stream).connect(an);
	const buf = new Float32Array(an.fftSize);
	let raf = 0;
	const tick = () => {
		an.getFloatTimeDomainData(buf);
		let s = 0;
		for (const v of buf) s += v * v;
		const db = 20 * Math.log10(Math.sqrt(s / buf.length) + 1e-9);
		onLevel(Math.max(0, Math.min(100, ((db + 60) / 50) * 100)));
		raf = requestAnimationFrame(tick);
	};
	tick();
	return () => {
		cancelAnimationFrame(raf);
		ctx.close().catch(() => {});
		onLevel(0);
	};
}

/** Keep the screen on while recording; a phone may stop the microphone when it locks. */
export function wakeLock(): () => void {
	let lock: WakeLockSentinel | null = null;
	let alive = true;
	const take = async () => {
		try {
			if (alive && "wakeLock" in navigator) lock = await navigator.wakeLock.request("screen");
		} catch {}
	};
	const onVisible = () => {
		if (document.visibilityState === "visible") take();
	};
	take();
	document.addEventListener("visibilitychange", onVisible);
	return () => {
		alive = false;
		document.removeEventListener("visibilitychange", onVisible);
		lock?.release().catch(() => {});
	};
}

/** Microphone stream -> `onFrame` every 250 ms. Returns a function that stops it all. */
/**
 * The context the microphone will run in. Create it inside the Start click: Firefox (and
 * Safari) keep a context created later, after the WebSocket is up, suspended for good.
 */
export function captureContext(): AudioContext {
	const ctx = new AudioContext({ sampleRate: SR });
	ctx.resume().catch(() => {});
	return ctx;
}

export async function captureMicrophone(
	stream: MediaStream,
	onFrame: (pcm: ArrayBuffer) => void,
	context?: AudioContext,
): Promise<() => void> {
	const release = wakeLock();
	let ctx = context ?? new AudioContext({ sampleRate: SR });
	let source: MediaStreamAudioSourceNode;
	try {
		source = ctx.createMediaStreamSource(stream);
	} catch {
		// Firefox: "Connecting AudioNodes from AudioContexts with different sample-rate is
		// currently not supported". Run at the device's rate; the worklet brings it to 16 kHz.
		await ctx.close().catch(() => {});
		ctx = new AudioContext();
		source = ctx.createMediaStreamSource(stream);
	}
	await ctx.audioWorklet.addModule(workletUrl);
	const node = new AudioWorkletNode(ctx, "capture", { processorOptions: { inRate: ctx.sampleRate } });
	node.port.onmessage = (e: MessageEvent<ArrayBuffer>) => onFrame(e.data);
	source.connect(node);
	// Firefox (and Safari) start a context created outside a click as "suspended": the talk
	// starts after the WebSocket is up, so ask for it to run (the Start click allows it).
	if (ctx.state === "suspended") ctx.resume().catch(() => {}); // not awaited: it may wait for a gesture
	return () => {
		for (const t of stream.getTracks()) t.stop();
		ctx.close().catch(() => {});
		release();
	};
}

/** Any audio or video file -> 16 kHz mono float samples. Throws if the browser cannot decode it. */
export async function decodeFile(file: Blob): Promise<Float32Array> {
	const tmp = new AudioContext();
	let decoded: AudioBuffer;
	try {
		decoded = await tmp.decodeAudioData(await file.arrayBuffer());
	} finally {
		tmp.close();
	}
	const off = new OfflineAudioContext(1, Math.ceil(decoded.duration * SR), SR);
	const src = off.createBufferSource();
	src.buffer = decoded;
	src.connect(off.destination);
	src.start();
	return (await off.startRendering()).getChannelData(0);
}

/**
 * Feed decoded samples in 250 ms frames at `speed` × real time. Returns a stop function;
 * `onEnd` runs when everything was fed (not after stop()).
 */
export function feed(
	pcm: Float32Array,
	speed: number,
	onFrame: (buf: ArrayBuffer, at_s: number) => void,
	onEnd: () => void,
): () => void {
	const step = SR / 4;
	let stopped = false;
	(async () => {
		for (let i = 0; i < pcm.length && !stopped; i += step) {
			onFrame(toInt16(pcm.subarray(i, i + step)), i / SR);
			await new Promise((r) => setTimeout(r, 250 / speed));
		}
		if (!stopped) onEnd();
	})();
	return () => {
		stopped = true;
	};
}
