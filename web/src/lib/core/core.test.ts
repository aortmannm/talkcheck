import { describe, expect, it } from "vitest";
import { audioStore } from "./audio-store.ts";
import { onlyBuiltInMics } from "./capture.ts";
import { fmt, md, splitPoints, when } from "./format.ts";
import { toInt16, wavBlob } from "./wav.ts";

describe("format", () => {
	it("fmt", () => {
		expect([fmt(0), fmt(59.6), fmt(61), fmt(null)]).toEqual(["0:00", "1:00", "1:01", "0:00"]);
	});
	it("md escapes HTML and knows headings, bullets, bold", () => {
		expect(md("## Summary\n- **a** <script>\n- b\ntext")).toBe(
			"<h3>Summary</h3><ul><li><b>a</b> &lt;script&gt;</li><li>b</li></ul><p>text</p>",
		);
	});
	it("when shows the UTC start in local time", () => {
		const d = new Date(Date.UTC(2026, 10, 16, 20, 28, 22));
		const p = (n: number) => String(n).padStart(2, "0");
		expect(when("2026-11-16_20-28-22")).toBe(
			`${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:22`,
		);
		expect(when("odd")).toBe("odd");
	});
	it("splitPoints drops list markers and empty lines", () => {
		expect(splitPoints("- Three: third\n2. Four: fourth\n\n• Five")).toEqual(["Three: third", "Four: fourth", "Five"]);
	});
});

describe("microphones", () => {
	const phone = [{ label: "Speakerphone" }, { label: "Headset earpiece" }];
	it("a phone's built-in mic needs no picker", () => {
		expect(onlyBuiltInMics(phone, true)).toBe(true);
	});
	it("a headset or a desktop does", () => {
		expect(onlyBuiltInMics([...phone, { label: "Headset (Bluetooth)" }], true)).toBe(false);
		expect(onlyBuiltInMics(phone, false)).toBe(false);
	});
});

describe("wav", () => {
	it("writes a 16 kHz mono header and the samples", async () => {
		const blob = wavBlob([new Int16Array([1, 2]).buffer, new Int16Array([3]).buffer]);
		const v = new DataView(await blob.arrayBuffer());
		expect(blob.size).toBe(44 + 6);
		expect(v.getUint32(24, true)).toBe(16000);
		expect(v.getUint16(22, true)).toBe(1);
		expect(v.getUint32(40, true)).toBe(6);
		expect(v.getInt16(44 + 4, true)).toBe(3);
	});
	it("clips floats into Int16", () => {
		expect([...new Int16Array(toInt16(new Float32Array([0, 1, -2, 0.5])))]).toEqual([0, 32767, -32767, 16383]);
	});
});

describe("audioStore (IndexedDB)", () => {
	it("keeps recordings and their chunks in order until dropped", async () => {
		const cfg = { bullets: ["x"], language: "de", keep_audio: true, mode: "mic" };
		await audioStore.putRec({ key: "k1", cfg, at: "now", id: null });
		await audioStore.putChunk("k1", 0, new Int16Array([1]).buffer);
		await audioStore.putChunk("k1", 1, new Int16Array([2, 3]).buffer);
		await audioStore.putChunk("k2", 0, new Int16Array([9]).buffer);
		expect((await audioStore.recs())?.map((r) => r.key)).toEqual(["k1"]);
		expect((await audioStore.chunks("k1"))?.map((b) => b.byteLength)).toEqual([2, 4]);
		await audioStore.drop("k1");
		expect(await audioStore.recs()).toEqual([]);
		expect(await audioStore.chunks("k1")).toEqual([]);
		expect(await audioStore.chunks("k2")).toHaveLength(1);
	});
});
