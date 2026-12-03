import { SR } from "./format";

/** 16 kHz mono Int16 chunks as a WAV file. */
export function wavBlob(chunks: ArrayBuffer[]): Blob {
	const n = chunks.reduce((a, c) => a + c.byteLength, 0);
	const h = new DataView(new ArrayBuffer(44));
	const s = (o: number, t: string) => {
		for (let i = 0; i < t.length; i++) h.setUint8(o + i, t.charCodeAt(i));
	};
	s(0, "RIFF");
	h.setUint32(4, 36 + n, true);
	s(8, "WAVEfmt ");
	h.setUint32(16, 16, true);
	h.setUint16(20, 1, true); // PCM
	h.setUint16(22, 1, true); // mono
	h.setUint32(24, SR, true);
	h.setUint32(28, SR * 2, true);
	h.setUint16(32, 2, true);
	h.setUint16(34, 16, true);
	s(36, "data");
	h.setUint32(40, n, true);
	return new Blob([h, ...chunks], { type: "audio/wav" });
}

export function download(blob: Blob, name: string): void {
	const a = document.createElement("a");
	a.href = URL.createObjectURL(blob);
	a.download = name;
	a.click();
	setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}

/** Float samples in [-1, 1] as Int16 PCM. */
export function toInt16(f: Float32Array): ArrayBuffer {
	const out = new Int16Array(f.length);
	for (let i = 0; i < f.length; i++) out[i] = Math.max(-1, Math.min(1, f[i] ?? 0)) * 32767;
	return out.buffer;
}
