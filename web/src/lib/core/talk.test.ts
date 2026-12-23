import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Report, ServerMessage, StartConfig } from "#lib/api/types.gen.ts";
import type { AudioStore } from "./audio-store.ts";
import { freshStatus, initialView, Talk, type TalkDeps } from "./talk.ts";

/** A WebSocket we drive by hand: what the page sent, and server messages on demand. */
class FakeSocket {
	static CONNECTING = 0;
	static OPEN = 1;
	static CLOSING = 2;
	static CLOSED = 3;
	static all: FakeSocket[] = [];
	readyState = FakeSocket.CONNECTING;
	bufferedAmount = 0;
	binaryType = "blob";
	sent: (string | ArrayBuffer)[] = [];
	onopen: (() => void) | null = null;
	onmessage: ((ev: { data: string }) => void) | null = null;
	onclose: (() => void) | null = null;
	constructor(readonly url: string) {
		FakeSocket.all.push(this);
	}
	send(d: string | ArrayBuffer) {
		this.sent.push(d);
	}
	close() {
		if (this.readyState === FakeSocket.CLOSED) return;
		this.readyState = FakeSocket.CLOSED;
		this.onclose?.();
	}
	// test side
	open() {
		this.readyState = FakeSocket.OPEN;
		this.onopen?.();
	}
	server(m: ServerMessage) {
		this.onmessage?.({ data: JSON.stringify(m) });
	}
	drop() {
		this.close();
	}
	get texts() {
		return this.sent.filter((d): d is string => typeof d === "string").map((d) => JSON.parse(d));
	}
	get samples() {
		return this.sent.filter((d): d is ArrayBuffer => typeof d !== "string").reduce((a, b) => a + b.byteLength / 2, 0);
	}
}

type MemoryStore = AudioStore & { chunks_: Map<string, ArrayBuffer[]>; dropped: string[]; failing: boolean };

/** IndexedDB stand-in; `failing` makes every write fail like private mode or a full quota. */
function memoryStore(): MemoryStore {
	const chunks_ = new Map<string, ArrayBuffer[]>();
	const dropped: string[] = [];
	const store: MemoryStore = {
		chunks_,
		dropped,
		failing: false,
		putRec: async () => null,
		putChunk: async (key, seq, buf) => {
			if (store.failing) return null;
			const l = chunks_.get(key) ?? [];
			l[seq] = buf;
			chunks_.set(key, l);
			return [key, seq];
		},
		recs: async () => [],
		chunks: async (key) => chunks_.get(key) ?? [],
		drop: async (key) => {
			dropped.push(key);
			return null;
		},
	};
	return store;
}

const cfg: StartConfig = { bullets: ["Kosten", "Risiko"], language: "de", keep_audio: true, mode: "mic" };
const frame = (n = 4000) => new Int16Array(n).buffer;
const ready = (id = "s1"): ServerMessage => ({
	type: "ready",
	bullets: cfg.bullets,
	points: cfg.bullets.map((text, i) => ({ key: `b${i}`, text })),
	session_id: id,
	stt: "ready",
	stt_message: "ready",
});

let store: MemoryStore;
let deps: TalkDeps;
let talks: Talk[] = [];

/** A talk that is disposed after the test, so its 'online' listener does not outlive it. */
function make(): Talk {
	const talk = new Talk(cfg, undefined, deps);
	talks.push(talk);
	return talk;
}

beforeEach(() => {
	vi.useFakeTimers();
	FakeSocket.all = [];
	store = memoryStore();
	deps = { WebSocket: FakeSocket as unknown as typeof WebSocket, url: "ws://test/ws", store };
});
afterEach(() => {
	for (const t of talks) t.dispose();
	talks = [];
	vi.useRealTimers();
});

async function started() {
	const talk = make();
	const p = talk.start();
	const ws = FakeSocket.all[0] as FakeSocket;
	ws.open();
	ws.server({ type: "session", session_id: "s1" });
	ws.server(ready());
	await p;
	return { talk, ws };
}

describe("Talk", () => {
	it("sends the config first, then audio once the server is ready, then stop", async () => {
		const talk = make();
		const p = talk.start();
		const ws = FakeSocket.all[0] as FakeSocket;
		talk.push(frame()); // recorded before the connection is up: kept, not sent yet
		ws.open();
		expect(ws.texts[0]).toEqual(cfg);
		expect(ws.samples).toBe(0);
		ws.server(ready());
		await p;
		expect(ws.samples).toBe(4000);
		talk.push(frame());
		talk.stop();
		expect(ws.samples).toBe(8000);
		expect(ws.texts.at(-1)).toEqual({ type: "stop" });
		expect(talk.view.phase).toBe("stopping");
	});

	it("keeps every frame in the local store", async () => {
		const { talk } = await started();
		talk.push(frame(100));
		talk.push(frame(200));
		expect(store.chunks_.get(talk.key)?.map((b) => b.byteLength)).toEqual([200, 400]);
	});

	it("after a drop, resumes and resends exactly from what the server acknowledges", async () => {
		const { talk, ws } = await started();
		talk.push(frame(4000));
		talk.push(frame(4000));
		ws.drop();
		// sent but never acknowledged: still counts as buffered
		expect(talk.view.offline).toEqual({ retry_in_s: 1, buffered_s: 0.5 });
		talk.push(frame(4000)); // still recording while offline
		vi.advanceTimersByTime(1000);
		const ws2 = FakeSocket.all[1] as FakeSocket;
		ws2.open();
		expect(ws2.texts[0]).toEqual({ type: "resume", session_id: "s1" });
		ws2.server({ type: "resumed", session_id: "s1", received: 6000, ready: true });
		expect(ws2.samples).toBe(12000 - 6000); // from the middle of the second frame
		expect(talk.view.offline).toBeNull();
		expect(talk.view.phase).toBe("live");
	});

	it("counts the buffered audio and the retry countdown live while offline", async () => {
		const { talk, ws } = await started();
		talk.push(frame(16000));
		ws.server({ type: "tick", received: 16000, stt: "ready", stt_message: "", backlog_s: 0 } as ServerMessage);
		ws.drop(); // the server has 1 s
		for (const wait of [1, 2, 4]) {
			// the server stays away: the next attempts wait 2, 4, then 5 s
			vi.advanceTimersByTime(wait * 1000);
			(FakeSocket.all.at(-1) as FakeSocket).drop();
		}
		expect(talk.view.offline).toEqual({ retry_in_s: 5, buffered_s: 0 });
		for (let s = 0; s < 3; s++) {
			talk.push(frame(16000)); // 1 s of 16 kHz audio while offline
			vi.advanceTimersByTime(1000);
		}
		expect(talk.view.offline).toEqual({ retry_in_s: 2, buffered_s: 3 });
		const back = FakeSocket.all.at(-1) as FakeSocket;
		vi.advanceTimersByTime(2000);
		const ws2 = FakeSocket.all.at(-1) as FakeSocket;
		expect(ws2).not.toBe(back);
		expect(talk.view.offline?.retry_in_s).toBeNull(); // "connecting", not a stuck "0 s"
		ws2.open();
		ws2.server({ type: "resumed", session_id: "s1", received: 16000, ready: true });
		expect(ws2.samples).toBe(48000);
		expect(talk.view.offline).toBeNull();
	});

	it("backs off 1, 2, 4, 5, 5 s while the server stays away", async () => {
		const { talk, ws } = await started();
		ws.drop();
		const waits = [];
		for (let i = 0; i < 5; i++) {
			waits.push(talk.view.offline?.retry_in_s);
			vi.advanceTimersByTime(5000);
			(FakeSocket.all.at(-1) as FakeSocket).drop();
		}
		expect(waits).toEqual([1, 2, 4, 5, 5]);
	});

	it("gives up a socket that hangs while opening (WLAN switch) and tries again", async () => {
		const { talk, ws } = await started();
		ws.drop();
		vi.advanceTimersByTime(1000);
		const hung = FakeSocket.all.at(-1) as FakeSocket; // never opens, never closes
		expect(hung).not.toBe(ws);
		expect(talk.view.offline?.retry_in_s).toBeNull();
		vi.advanceTimersByTime(7000);
		expect(hung.readyState).toBe(FakeSocket.CLOSED);
		expect(talk.view.offline?.retry_in_s).toBeGreaterThan(0); // a countdown again, not 0
		vi.advanceTimersByTime(5000);
		const next = FakeSocket.all.at(-1) as FakeSocket;
		expect(next).not.toBe(hung);
		next.open();
		expect(next.texts[0]).toEqual({ type: "resume", session_id: "s1" });
		next.server({ type: "resumed", session_id: "s1", received: 0, ready: true });
		expect(talk.view.offline).toBeNull();
	});

	it("keeps trying for as long as the server stays away, hung or refused", async () => {
		const { talk, ws } = await started();
		ws.drop();
		for (let i = 0; i < 20; i++) {
			const before = FakeSocket.all.length;
			vi.advanceTimersByTime(12000); // up to 5 s wait + 6 s connect timeout
			expect(FakeSocket.all.length).toBeGreaterThan(before);
			const last = FakeSocket.all.at(-1) as FakeSocket;
			if (i % 2) last.drop(); // refused; otherwise left hanging
		}
		expect(talk.view.phase).toBe("live");
		expect(talk.view.offline).not.toBeNull();
	});

	it("tries at once when the network comes back, also over a hung attempt", async () => {
		const { talk, ws } = await started();
		ws.drop();
		for (let i = 0; i < 3; i++) {
			vi.advanceTimersByTime(5000);
			(FakeSocket.all.at(-1) as FakeSocket).drop();
		}
		vi.advanceTimersByTime(5000);
		const hung = FakeSocket.all.at(-1) as FakeSocket;
		const n = FakeSocket.all.length;
		window.dispatchEvent(new Event("online"));
		expect(FakeSocket.all.length).toBe(n + 1);
		expect(hung.readyState).toBe(FakeSocket.CLOSED);
		const fresh = FakeSocket.all.at(-1) as FakeSocket;
		fresh.open();
		fresh.server({ type: "resumed", session_id: "s1", received: 0, ready: true });
		expect(talk.view.offline).toBeNull();
		expect(talk.view.phase).toBe("live");
		// a late event from the old socket changes nothing
		hung.onclose?.();
		expect(FakeSocket.all.length).toBe(n + 1);
		expect(talk.view.offline).toBeNull();
	});

	it("tries at once when the page becomes visible again, not while online", async () => {
		const { talk, ws } = await started();
		const n = FakeSocket.all.length;
		document.dispatchEvent(new Event("visibilitychange"));
		window.dispatchEvent(new Event("online"));
		expect(FakeSocket.all.length).toBe(n); // connected: nothing to do
		ws.drop();
		document.dispatchEvent(new Event("visibilitychange"));
		expect(FakeSocket.all.length).toBe(n + 1);
		expect(talk.view.offline?.retry_in_s).toBeNull();
	});

	it("closes a connection that went silent (WLAN gone without a close)", async () => {
		const { ws } = await started();
		vi.advanceTimersByTime(9000);
		expect(ws.readyState).toBe(FakeSocket.CLOSED);
	});

	it("waits while the socket's buffer is full", async () => {
		const { talk, ws } = await started();
		ws.bufferedAmount = 3e6;
		talk.push(frame());
		expect(ws.samples).toBe(0);
		ws.bufferedAmount = 0;
		vi.advanceTimersByTime(100);
		expect(ws.samples).toBe(4000);
	});

	it("never reached the server: gives up and stops capture", () => {
		const talk = make();
		const stopCapture = vi.fn();
		talk.onStopCapture = stopCapture;
		talk.start();
		(FakeSocket.all[0] as FakeSocket).drop();
		expect(talk.view.phase).toBe("unreachable");
		expect(stopCapture).toHaveBeenCalled();
	});

	it("unknown session: stops and keeps the audio for evaluate/download", async () => {
		const { talk, ws } = await started();
		talk.push(frame());
		ws.server({ type: "error", code: "unknown_session", message: "gone" });
		expect(talk.view.phase).toBe("lost");
		expect(await talk.audio()).toHaveLength(1);
		expect(store.dropped).toEqual([]);
	});

	it("keeps every transcript line although the server sends only its newest ones", async () => {
		const { talk, ws } = await started();
		const seg = (start: number, text: string) => ({ start, end: start + 2, text });
		const msg = { type: "transcript" as const, stt_s: 1, chunk_s: 5, backlog_s: 0 };
		ws.server({ ...msg, segments: [seg(1, "a"), seg(8, "b")] });
		ws.server({ ...msg, segments: [seg(8, "b2"), seg(12, "c")] });
		expect(talk.view.segments.map((s) => s.text)).toEqual(["a", "b2", "c"]);
	});

	it("applies transcript and status, and finishes with the report", async () => {
		const { talk, ws } = await started();
		ws.server({
			type: "transcript",
			segments: [{ start: 0, end: 2, text: "Hallo" }],
			stt_s: 1.2,
			chunk_s: 5,
			backlog_s: 0,
		});
		ws.server({
			type: "status",
			points: [
				{ key: "b0", text: "Kosten" },
				{ key: "b1", text: "Risiko" },
			],
			status: { b0: { status: "explained", quote: "kostet", at: 3, lag: 1, manual: false } },
			judge_s: 2.5,
		});
		expect(talk.view.status.b0?.status).toBe("explained");
		expect(talk.view.status.b1?.status).toBe("not_addressed");
		expect(talk.view.timing?.judge_s).toBe(2.5);
		ws.server({ type: "tick", received: 4000, stt: "gpu_full", stt_message: "GPU busy", backlog_s: 12 });
		expect(talk.view.stt).toEqual({ state: "gpu_full", message: "GPU busy", backlog_s: 12 });
		const report = {
			id: "s1",
			started: "2026-11-17_10-00-00",
			mode: "mic",
			bullets: cfg.bullets,
			language: "de",
			audio_s: 5,
			status: { b0: { status: "explained" as const, quote: "kostet", at: 3, lag: 1, manual: false } },
			name: "",
			answers: {},
			segments: [{ start: 0, end: 2, text: "Hallo" }],
			judge_runs: [],
			reconnects: [],
			whisper_model: null,
			judge_model: null,
			summary: null,
			summary_state: "pending" as const,
			has_audio: true,
		};
		ws.server({ type: "done", report });
		expect(talk.view.phase).toBe("done");
		expect(talk.view.report?.id).toBe("s1");
		expect(store.dropped).toEqual([talk.key]); // the server has it now
		expect(talk.inMemory).toBe(0);
	});

	it("an hour: only frames the server has not acknowledged stay in memory", async () => {
		const { talk, ws } = await started();
		for (let i = 0; i < 4 * 3600; i++) {
			talk.push(frame()); // 250 ms
			if (i % 8 === 7)
				ws.server({ type: "tick", received: talk.sent - 4000, stt: "ready", stt_message: "", backlog_s: 0 });
		}
		await vi.runOnlyPendingTimersAsync(); // IndexedDB writes complete
		expect(talk.inMemory).toBeLessThanOrEqual(8);
		const all = await talk.audio(); // the rest comes back from IndexedDB, in order
		expect(all).toHaveLength(4 * 3600);
		expect(all.reduce((a, b) => a + b.byteLength, 0)).toBe(4 * 3600 * 8000);
	});

	it("frees nothing that IndexedDB did not store", async () => {
		store.failing = true;
		const { talk, ws } = await started();
		for (let i = 0; i < 20; i++) talk.push(frame());
		ws.server({ type: "tick", received: talk.sent, stt: "ready", stt_message: "", backlog_s: 0 });
		await vi.runOnlyPendingTimersAsync();
		expect(talk.inMemory).toBe(20); // like before: the only copy is in memory
		ws.server({ type: "error", code: "unknown_session", message: "gone" });
		expect(await talk.audio()).toHaveLength(20);
	});

	it("frees nothing the server has not acknowledged", async () => {
		const { talk } = await started();
		for (let i = 0; i < 20; i++) talk.push(frame());
		await vi.runOnlyPendingTimersAsync();
		expect(talk.inMemory).toBe(20);
	});

	it("after a resume, resends correctly although older frames were freed", async () => {
		const { talk, ws } = await started();
		for (let i = 0; i < 10; i++) talk.push(frame());
		ws.server({ type: "tick", received: 20000, stt: "ready", stt_message: "", backlog_s: 0 });
		await vi.runOnlyPendingTimersAsync();
		expect(talk.inMemory).toBe(5);
		ws.drop();
		await vi.advanceTimersByTimeAsync(1000);
		const ws2 = FakeSocket.all[1] as FakeSocket;
		ws2.open();
		ws2.server({ type: "resumed", session_id: "s1", received: 24000, ready: true });
		expect(ws2.samples).toBe(40000 - 24000);
	});

	it("an upload sends everything it has, then stop, as soon as the server is ready", async () => {
		const talk = new Talk({ ...cfg, mode: "upload" }, undefined, deps, [frame(), frame()]);
		talk.sendAllThenStop();
		const p = talk.start();
		const ws = FakeSocket.all[0] as FakeSocket;
		ws.open();
		ws.server(ready());
		await p;
		expect(ws.samples).toBe(8000);
		expect(ws.texts.at(-1)).toEqual({ type: "stop" });
		expect(talk.view.line).toEqual({ kind: "evaluating" });
	});

	it("an override shows at once and is sent, or queued until the connection is back", async () => {
		const { talk, ws } = await started();
		talk.override("b1", "explained");
		expect(talk.view.status.b1).toMatchObject({ status: "explained", manual: true });
		expect(ws.texts.at(-1)).toEqual({ type: "override", key: "b1", status: "explained" });
		ws.drop();
		talk.override("b0", "mentioned");
		talk.override("b1", null);
		expect(talk.view.status.b1).toMatchObject({ status: "explained", manual: false });
		vi.advanceTimersByTime(1100);
		const ws2 = FakeSocket.all[1] as FakeSocket;
		ws2.open();
		expect(ws2.texts).toEqual([{ type: "resume", session_id: "s1" }]);
		ws2.server({ type: "resumed", session_id: "s1", received: 0, ready: true });
		expect(ws2.texts.slice(1)).toEqual([
			{ type: "override", key: "b0", status: "mentioned" },
			{ type: "override", key: "b1", status: null },
		]);
	});

	it("an untick is not a lock: the point shows as fresh and goes back to the judge", async () => {
		const { talk, ws } = await started();
		talk.override("b1", "explained");
		talk.override("b1", "not_addressed");
		expect(talk.view.status.b1).toEqual(freshStatus());
		expect(ws.texts.at(-1)).toEqual({ type: "override", key: "b1", status: "not_addressed" });
	});

	it("an edited point starts over even when set by hand; changed spacing is no edit", async () => {
		const { talk, ws } = await started();
		ws.server({
			type: "status",
			points: [
				{ key: "b0", text: "Kosten sind hoch" },
				{ key: "b1", text: "Risiko" },
			],
			status: {
				b0: { status: "explained", quote: "kostet", at: 3, lag: 1, manual: false },
				b1: { status: "explained", quote: "", at: 4, lag: null, manual: true },
			},
			judge_s: 1,
		});
		talk.setPoints([
			{ key: "b0", text: "  Kosten   sind hoch " },
			{ key: "b1", text: "Risiko anders" },
		]);
		expect(talk.view.status.b0?.status).toBe("explained");
		expect(talk.view.status.b1).toEqual(freshStatus());
		expect(ws.texts.at(-1)).toEqual({
			type: "points",
			points: [
				{ key: "b0", text: "Kosten sind hoch" },
				{ key: "b1", text: "Risiko anders" },
			],
		});
	});

	it("edited points show at once, only the newest list is sent, and the server's keys win", async () => {
		const { talk, ws } = await started();
		ws.server({
			type: "status",
			points: [
				{ key: "b0", text: "Kosten" },
				{ key: "b1", text: "Risiko" },
			],
			status: {
				b0: { status: "explained", quote: "kostet", at: 3, lag: 1, manual: false },
				b1: { status: "mentioned", quote: "Risiko", at: 4, lag: 1, manual: false },
			},
			judge_s: 1,
		});
		ws.drop();
		talk.setPoints([
			{ key: "b0", text: "Kosten" },
			{ key: null, text: "Neu" },
		]);
		talk.setPoints([
			{ key: "b0", text: "Kosten" },
			{ key: "b1", text: "Risiko anders" },
			{ key: null, text: "Neu" },
			{ key: null, text: "  " },
		]);
		expect(talk.view.points.map((p) => p.text)).toEqual(["Kosten", "Risiko anders", "Neu"]);
		expect(talk.view.status.b0?.status).toBe("explained"); // unchanged point keeps its status
		expect(talk.view.status.b1?.status).toBe("not_addressed"); // edited: starts over
		expect(talk.cfg.bullets).toEqual(["Kosten", "Risiko anders", "Neu"]);
		vi.advanceTimersByTime(1100);
		const ws2 = FakeSocket.all[1] as FakeSocket;
		ws2.open();
		ws2.server({ type: "resumed", session_id: "s1", received: 0, ready: true });
		const sent = ws2.texts.filter((m) => m.type === "points");
		expect(sent).toEqual([
			{
				type: "points",
				points: [
					{ key: "b0", text: "Kosten" },
					{ key: "b1", text: "Risiko anders" },
					{ key: null, text: "Neu" },
				],
			},
		]);
		ws2.server({
			type: "status",
			points: [
				{ key: "b0", text: "Kosten" },
				{ key: "b1", text: "Risiko anders" },
				{ key: "b2", text: "Neu" },
			],
			status: {
				b0: { status: "explained", quote: "kostet", at: 3, lag: 1, manual: false },
				b1: { status: "not_addressed", quote: "", at: null, lag: null, manual: false },
				b2: { status: "not_addressed", quote: "", at: null, lag: null, manual: false },
			},
			judge_s: 0,
		});
		expect(talk.view.points.map((p) => p.key)).toEqual(["b0", "b1", "b2"]);
		talk.setPoints([]);
		expect(talk.view.points).toHaveLength(3); // an empty list is never sent
	});
});

describe("typed answers", () => {
	const typing = async () => {
		const talk = new Talk({ ...cfg }, undefined, deps);
		talks.push(talk);
		const p = talk.start();
		const ws = FakeSocket.all[0] as FakeSocket;
		ws.open();
		ws.server({ type: "session", session_id: "s1" });
		ws.server(ready());
		await p;
		return { talk, ws };
	};
	const report = (answers: Record<string, string>) =>
		({ id: "s1", bullets: cfg.bullets, answers, status: {}, segments: [], audio_s: 9 }) as unknown as Report;

	it("tick the point when begun, not again after an untick", async () => {
		const { talk, ws } = await typing();
		talk.answer("b1", "S");
		expect(talk.view.status.b1).toMatchObject({ status: "explained", manual: true });
		talk.override("b1", "not_addressed");
		talk.answer("b1", "Se");
		expect(talk.view.status.b1?.status).toBe("not_addressed");
		expect(ws.texts.slice(1)).toEqual([
			{ type: "override", key: "b1", status: "explained" },
			{ type: "answer", key: "b1", text: "S" },
			{ type: "override", key: "b1", status: "not_addressed" },
			{ type: "answer", key: "b1", text: "Se" },
		]);
		expect(talk.cfg.answers).toEqual({ b1: "Se" }); // for evaluating the browser's copy
	});

	it("are all sent again after a reconnect", async () => {
		const { talk, ws } = await typing();
		talk.answer("b0", "one");
		ws.drop();
		talk.answer("b0", "one two");
		await vi.advanceTimersByTimeAsync(1100);
		const ws2 = FakeSocket.all[1] as FakeSocket;
		ws2.open();
		ws2.server({ type: "resumed", session_id: "s1", received: 0, ready: true });
		expect(ws2.texts.filter((m) => m.type === "answer")).toEqual([{ type: "answer", key: "b0", text: "one two" }]);
	});

	it("typed while the talk finishes are handed over once it is saved", async () => {
		const { talk, ws } = await typing();
		const late = vi.fn();
		talk.onLateAnswer = late;
		talk.answer("b0", "kept");
		talk.stop();
		talk.answer("b1", "typed late");
		ws.server({ type: "done", report: report({ b0: "kept" }) });
		expect(late.mock.calls).toEqual([["b1", "typed late"]]);
	});

	it("from the browser's copy are shown, with their points ticked", () => {
		const v = initialView({ ...cfg, answers: { b1: "yes" } });
		expect(v.answers).toEqual({ b1: "yes" });
		expect([v.status.b0?.status, v.status.b1?.status]).toEqual(["not_addressed", "explained"]);
	});
});
