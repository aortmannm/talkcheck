// A running talk: audio in -> local buffer (memory + IndexedDB) -> WebSocket, with resume
// after a dropped connection. No UI and no framework: it only updates a plain `TalkView`
// object (the Svelte layer passes in a reactive one) and calls back when capture must stop.
// Protocol: app/talkcheck/protocol.py, types in #lib/api/types.gen.

import type {
	Answer,
	ErrorMsg,
	Override,
	Point,
	PointEdit,
	PointStatus,
	Report,
	Segment,
	ServerMessage,
	SetPoints,
	StartConfig,
} from "#lib/api/types.gen.ts";
import { type AudioStore, audioStore } from "./audio-store";
import { SR, type StatusName } from "./format";

export type Phase = "connecting" | "live" | "stopping" | "done" | "lost" | "unreachable";

/** The line under the checklist. The UI turns it into text (and later a translation). */
export type Line =
	| { kind: "connecting" }
	| { kind: "sending" }
	| { kind: "listening" }
	| { kind: "evaluating" }
	| { kind: "catching_up"; behind_s: number }
	| { kind: "playing"; at_s: number; of_s: number; speed: number }
	| { kind: "finishing"; offline: boolean }
	| { kind: "finishing_progress"; server_s: number; total_s: number }
	| { kind: "error"; code: ErrorMsg["code"]; message: string }
	| { kind: "stopped" }
	| { kind: "done"; audio_s: number }
	| { kind: "nothing_recorded" };

export interface TalkView {
	phase: Phase;
	mode: string;
	/** The points in order; `key` links each to its entry in `status`. */
	points: Point[];
	sessionId: string | null;
	ready: boolean;
	line: Line;
	status: Record<string, PointStatus>;
	/** What the speaker typed, by point key. Only this page writes answers: the server never overrides them. */
	answers: Record<string, string>;
	segments: Segment[];
	timing: { stt_s: number; chunk_s: number; backlog_s: number; judge_s: number | null } | null;
	stt: { state: string; message: string; backlog_s: number };
	/** Set while the connection is down: seconds to the next attempt, or null while one is under way. */
	offline: { retry_in_s: number | null; buffered_s: number } | null;
	/** Audio recorded so far, in seconds. */
	recorded_s: number;
	report: Report | null;
}

export const freshStatus = (): PointStatus => ({
	status: "not_addressed",
	quote: "",
	at: null,
	lag: null,
	manual: false,
});

/** A tap on a point: unticked ↔ ticked, set by hand. */
export const tapped = (s: StatusName): StatusName => (s === "explained" ? "not_addressed" : "explained");

/** An answer typed into an empty field ticks its point: the question was clearly asked. */
export const beginsAnswer = (before: string | undefined, after: string, status: StatusName): boolean =>
	!before?.trim() && !!after.trim() && status !== "explained";

/** The server sends only its newest segments (a few); the view keeps the whole talk. Incoming
 *  segments replace what the view has from their first start on, so a corrected one is not doubled. */
export function mergeSegments(have: Segment[], incoming: Segment[]): Segment[] {
	const from = incoming[0]?.start;
	if (from === undefined) return have;
	return [...have.filter((s) => s.start < from), ...incoming];
}

export function initialView(cfg: StartConfig): TalkView {
	const status: Record<string, PointStatus> = {};
	const points = cfg.bullets.map((text, i) => ({ key: `b${i}`, text }));
	const answers: Record<string, string> = {};
	for (const p of points) {
		const text = cfg.answers?.[p.key]; // re-sent from the browser's copy
		status[p.key] = text ? { ...freshStatus(), status: "explained", manual: true } : freshStatus();
		if (text) answers[p.key] = text;
	}
	return {
		phase: "connecting",
		mode: cfg.mode ?? "mic",
		points,
		sessionId: null,
		ready: false,
		line: { kind: "connecting" },
		status,
		answers,
		segments: [],
		timing: null,
		stt: { state: "ready", message: "", backlog_s: 0 },
		offline: null,
		recorded_s: 0,
		report: null,
	};
}

export interface TalkDeps {
	WebSocket: typeof WebSocket;
	url: string;
	store: AudioStore;
}

export function defaultDeps(): TalkDeps {
	return {
		WebSocket,
		url: `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`,
		store: audioStore,
	};
}

const MAX_BUFFERED = 2e6; // bytes queued in the socket before we wait
const SILENT_MS = 8000; // a connection without a message for this long is dead (WLAN gone)
// A socket still opening after this long is given up: after a WLAN switch the phone can
// leave it hanging for minutes without open or close.
const CONNECT_MS = 6000;

const EMPTY = new ArrayBuffer(0);

export class Talk {
	readonly key = `${Date.now()}`;
	/**
	 * Recorded frames. A frame the server has acknowledged *and* IndexedDB has stored is
	 * replaced by EMPTY (the first `freed` ones), so a long talk does not pile up in memory;
	 * `audio()` reads those back from IndexedDB. If IndexedDB fails, nothing is freed.
	 */
	private chunks: ArrayBuffer[] = [];
	private readonly starts: number[] = [];
	private readonly stored: boolean[] = [];
	/** Frames at the start of `chunks` that are only in IndexedDB now. */
	freed = 0;
	/** Samples recorded / sent / acknowledged by the server. */
	total = 0;
	sent = 0;
	acked = 0;
	stopping = false;
	finished = false;
	private stopSent = false;
	private retry = 0;
	/** When the next reconnect attempt is due (ms), while offline. */
	private retryAt = 0;
	private lastMsg = 0;
	/** When the current socket was created (ms). */
	private connectAt = 0;
	private retryTimer: ReturnType<typeof setTimeout> | undefined;
	private ws: WebSocket | null = null;
	/** The speaker's own changes, waiting for a connection (sent after `ready`/`resumed`). */
	private control: (Override | SetPoints | Answer)[] = [];
	private resolveReady: (() => void) | null = null;
	private watchdog: ReturnType<typeof setInterval> | undefined;
	/** Called when the microphone or file feed has to stop (done, lost, unreachable). */
	onStopCapture: () => void = () => {};
	/** Called after `done` for an answer (by its key in the report) the saved report does not have yet. */
	onLateAnswer: (key: string, text: string) => void = () => {};

	constructor(
		readonly cfg: StartConfig,
		readonly view: TalkView = initialView(cfg),
		private readonly deps: TalkDeps = defaultDeps(),
		chunks: ArrayBuffer[] = [],
	) {
		deps.store.putRec({ key: this.key, cfg, at: new Date().toISOString(), id: null });
		for (const c of chunks) this.add(c);
	}

	get id(): string | null {
		return this.view.sessionId;
	}

	/** Connect; resolves when the server wants audio. */
	start(): Promise<void> {
		const ready = new Promise<void>((r) => {
			this.resolveReady = r;
		});
		this.watchdog = setInterval(() => {
			const ws = this.ws;
			const now = Date.now();
			if (ws?.readyState === this.deps.WebSocket.OPEN && now - this.lastMsg > SILENT_MS) this.drop(ws);
			else if (ws?.readyState === this.deps.WebSocket.CONNECTING && now - this.connectAt > CONNECT_MS) this.drop(ws);
			this.updateOffline();
		}, 1000);
		globalThis.addEventListener?.("online", this.retryNow);
		globalThis.document?.addEventListener("visibilitychange", this.onVisible);
		this.connect();
		return ready;
	}

	/** The network is back (or the page visible again): if we are offline, try at once. */
	retryNow = (): void => {
		if (this.finished || !this.view.offline) return;
		// a socket opened on the old network may hang: start over on the new one
		if (this.ws) this.abandon(this.ws);
		clearTimeout(this.retryTimer);
		this.retry = 0;
		this.connect();
	};

	private onVisible = (): void => {
		if (globalThis.document?.visibilityState === "visible") this.retryNow();
	};

	/** New audio (Int16 PCM, 16 kHz) from the microphone or a file. */
	push(buf: ArrayBuffer): void {
		if (this.finished || this.stopping) return;
		this.add(buf);
		this.flush();
	}

	/** No more audio: send the rest, then ask the server to finish. */
	stop(): void {
		if (this.finished || this.stopping) return;
		this.onStopCapture();
		this.stopping = true;
		this.view.phase = "stopping";
		this.view.line = { kind: "finishing", offline: !(this.ws && this.view.ready) };
		this.flush();
	}

	/** Everything is already there (re-sent from the browser's copy): send it all, then stop. */
	sendAllThenStop(): void {
		this.stopping = true;
		this.view.line = { kind: "sending" };
	}

	/** The speaker sets a point by hand (`null` = back to the judge). Shown at once, sent
	 * now or after the next reconnect; the server's next `status` confirms it. An untick
	 * (`not_addressed`) is not a lock: the judge may tick the point again from what is said
	 * after it. */
	override(key: string, status: StatusName | null): void {
		if (this.finished || this.stopping) return;
		const cur = this.view.status[key];
		if (!cur) return;
		if (status === null) cur.manual = false;
		else if (status === "not_addressed") this.view.status[key] = freshStatus();
		else this.view.status[key] = { ...cur, status, at: this.view.recorded_s, lag: null, manual: true };
		this.queue({ type: "override", key, status });
	}

	/** The new list of points (key null = new point). Shown at once; the server assigns keys. */
	setPoints(points: PointEdit[]): void {
		if (this.finished || this.stopping) return;
		const clean = points
			.map((p) => ({ key: p.key ?? null, text: p.text.trim().replace(/\s+/g, " ") }))
			.filter((p) => p.text);
		if (!clean.length) return;
		const v = this.view;
		const status: Record<string, PointStatus> = {};
		v.points = clean.map((p, i) => {
			const key = p.key ?? `new${Date.now()}_${i}`; // until the server answers
			const old = p.key ? v.status[p.key] : undefined;
			// changed wording starts over, also when set by hand (the server does the same)
			const same = p.key && v.points.find((x) => x.key === p.key)?.text === p.text;
			status[key] = old && same ? old : freshStatus();
			return { key, text: p.text };
		});
		v.status = status;
		// an evaluation of the browser's copy after a lost session uses the current list
		this.cfg.bullets = clean.map((p) => p.text);
		this.remember();
		// replaces an earlier, unsent list
		this.control = this.control.filter((m) => m.type !== "points");
		this.queue({ type: "points", points: clean });
	}

	/** The speaker types an answer: `text` is all of it so far. Sent at every change, so nothing
	 * typed is lost; what is typed while the talk finishes is saved after `done`. */
	answer(key: string, text: string): void {
		const v = this.view;
		const cur = v.status[key];
		if (!cur || v.phase === "done") return;
		if (beginsAnswer(v.answers[key], text, cur.status)) this.override(key, "explained");
		v.answers[key] = text;
		this.remember();
		if (this.finished || this.stopping) return;
		this.control = this.control.filter((m) => m.type !== "answer" || m.key !== key);
		this.queue({ type: "answer", key, text });
	}

	/** Keep points and answers in IndexedDB, for evaluating the browser's copy later. */
	private remember(): void {
		const { points, answers } = this.view;
		const typed = points.flatMap((p, i) => (answers[p.key]?.trim() ? [[`b${i}`, answers[p.key]]] : []));
		if (typed.length || this.cfg.answers) this.cfg.answers = Object.fromEntries(typed);
		this.deps.store.putRec({ key: this.key, cfg: this.cfg, at: new Date().toISOString(), id: this.id });
	}

	private queue(m: Override | SetPoints | Answer): void {
		this.control.push(m);
		this.sendControl();
	}

	private sendControl(): void {
		const ws = this.ws;
		if (!ws || ws.readyState !== this.deps.WebSocket.OPEN || !this.view.ready) return;
		for (const m of this.control) ws.send(JSON.stringify(m));
		this.control = [];
	}

	/** All audio of this talk, in order: freed frames from IndexedDB, the rest from memory. */
	async audio(): Promise<ArrayBuffer[]> {
		const kept = this.chunks.slice(this.freed);
		if (!this.freed) return kept;
		const stored = (await this.deps.store.chunks(this.key)) ?? [];
		if (stored.length < this.freed) throw new Error("the browser's copy of this talk is incomplete");
		return [...stored.slice(0, this.freed), ...kept];
	}

	/** Frames still held in memory (for tests and diagnostics). */
	get inMemory(): number {
		return this.chunks.length - this.freed;
	}

	dispose(): void {
		this.stopTimers();
		const ws = this.ws;
		this.ws = null;
		ws?.close();
	}

	// ------------------------------------------------------------ internals
	private add(buf: ArrayBuffer): void {
		const seq = this.chunks.length;
		this.deps.store.putChunk(this.key, seq, buf).then((ok) => {
			if (ok === null) return; // not stored: this frame (and all after it) stay in memory
			this.stored[seq] = true;
			this.free();
		});
		this.starts.push(this.total);
		this.chunks.push(buf);
		this.total += buf.byteLength / 2;
		this.view.recorded_s = this.total / SR;
		this.updateOffline();
	}

	/** Keep the offline banner current: audio the server has not confirmed, and the countdown. */
	private updateOffline(): void {
		if (!this.view.offline) return;
		this.view.offline = {
			retry_in_s: this.ws ? null : Math.max(0, Math.ceil((this.retryAt - Date.now()) / 1000)),
			buffered_s: (this.total - this.acked) / SR,
		};
	}

	/** The server has everything up to `samples`. */
	private ack(samples: number): void {
		this.acked = Math.max(this.acked, samples);
		this.free();
	}

	/** Drop frames from memory that are both acknowledged and stored, oldest first. */
	private free(): void {
		while (
			this.freed < this.chunks.length &&
			this.stored[this.freed] &&
			(this.starts[this.freed + 1] ?? this.total) <= this.acked
		) {
			this.chunks[this.freed] = EMPTY;
			this.freed++;
		}
	}

	/** Send what the server does not have yet. */
	private flush = (): void => {
		const ws = this.ws;
		if (!ws || ws.readyState !== this.deps.WebSocket.OPEN || !this.view.ready) return;
		while (this.sent < this.total) {
			if (ws.bufferedAmount > MAX_BUFFERED) {
				setTimeout(this.flush, 100);
				return;
			}
			let i = this.starts.length - 1;
			while ((this.starts[i] ?? 0) > this.sent) i--; // usually the last chunk
			const off = this.sent - (this.starts[i] ?? 0);
			const chunk = this.chunks[i] as ArrayBuffer;
			const buf = off ? chunk.slice(off * 2) : chunk;
			ws.send(buf);
			this.sent += buf.byteLength / 2;
		}
		if (this.stopping && !this.stopSent) {
			ws.send(JSON.stringify({ type: "stop" }));
			this.stopSent = true;
		}
	};

	private connect(): void {
		clearTimeout(this.retryTimer);
		const my = new this.deps.WebSocket(this.deps.url);
		this.ws = my;
		this.connectAt = Date.now();
		my.binaryType = "arraybuffer";
		this.updateOffline();
		my.onopen = () => {
			this.lastMsg = Date.now();
			my.send(JSON.stringify(this.id ? { type: "resume", session_id: this.id } : this.cfg));
		};
		my.onmessage = (ev) => {
			if (this.ws !== my) return;
			this.lastMsg = Date.now();
			this.handle(JSON.parse(ev.data as string) as ServerMessage);
		};
		my.onclose = () => this.drop(my);
	}

	/** Detach a socket: no more events from it, closed without waiting for its handshake. */
	private abandon(my: WebSocket): void {
		my.onopen = null;
		my.onmessage = null;
		my.onclose = null;
		if (this.ws === my) {
			this.ws = null;
			this.view.ready = false;
		}
		try {
			my.close();
		} catch {
			// already closed
		}
	}

	/** This socket is dead (closed, silent or never opened): schedule the next attempt. A
	 * dead socket's own close can take minutes on a phone, so we do not wait for it. */
	private drop(my: WebSocket): void {
		if (this.ws !== my) return;
		this.abandon(my);
		if (!this.finished) this.reconnectLater();
	}

	private reconnectLater(): void {
		if (!this.id) {
			// never got a session id: the server never had it
			this.end("unreachable");
			return;
		}
		const wait = Math.min(5, 2 ** this.retry++);
		this.retryAt = Date.now() + wait * 1000;
		// not total - sent: what went into a dying socket may never have arrived, and resume
		// resends from what the server acknowledged
		this.view.offline = { retry_in_s: wait, buffered_s: (this.total - this.acked) / SR };
		clearTimeout(this.retryTimer);
		this.retryTimer = setTimeout(() => {
			if (!this.finished && !this.ws) this.connect();
		}, wait * 1000);
	}

	private online(ready: boolean): void {
		this.retry = 0;
		this.view.offline = null;
		this.view.ready = ready;
		if (!this.stopping) this.view.phase = "live";
		if (ready && this.resolveReady) {
			this.resolveReady();
			this.resolveReady = null;
		}
	}

	handle(m: ServerMessage): void {
		const v = this.view;
		switch (m.type) {
			case "session":
				v.sessionId = m.session_id;
				this.deps.store.putRec({ key: this.key, cfg: this.cfg, at: new Date().toISOString(), id: m.session_id });
				break;
			case "ready":
				v.sessionId = m.session_id;
				v.stt = { state: m.stt, message: m.stt_message, backlog_s: 0 };
				this.online(true);
				v.line = { kind: v.mode === "upload" ? "evaluating" : "listening" };
				this.sendControl();
				this.flush();
				break;
			case "resumed":
				this.sent = m.received;
				this.ack(m.received);
				this.stopSent = false;
				this.online(m.ready);
				// what went into the dying socket may be lost: every answer again (the server keeps the last)
				this.control = this.control.filter((c) => c.type !== "answer");
				for (const [key, text] of Object.entries(v.answers)) this.control.push({ type: "answer", key, text });
				this.sendControl();
				this.flush();
				break;
			case "tick":
				this.ack(m.received);
				v.stt = { state: m.stt, message: m.stt_message, backlog_s: m.backlog_s };
				if (this.stopping) v.line = { kind: "finishing_progress", server_s: m.received / SR, total_s: this.total / SR };
				break;
			case "error":
				if (m.code === "unknown_session") this.lost();
				else v.line = { kind: "error", code: m.code, message: m.message };
				break;
			case "transcript":
				v.segments = mergeSegments(v.segments, m.segments);
				v.timing = { stt_s: m.stt_s, chunk_s: m.chunk_s, backlog_s: m.backlog_s, judge_s: null };
				if (m.backlog_s > 15) v.line = { kind: "catching_up", behind_s: m.backlog_s };
				else if (v.ready && !this.stopping) v.line = { kind: "listening" };
				break;
			case "status":
				// the server's list is the truth, unless the speaker has changes it has not seen yet
				if (!this.control.length) {
					v.points = m.points;
					v.status = Object.fromEntries(m.points.map((p) => [p.key, m.status[p.key] ?? freshStatus()]));
				}
				if (m.judge_s && v.timing) v.timing.judge_s = m.judge_s;
				break;
			case "done":
				this.done(m.report);
				break;
		}
	}

	/** Playback of a file reports its position here. */
	playing(at_s: number, of_s: number, speed: number): void {
		if (this.view.ready && !this.stopping) this.view.line = { kind: "playing", at_s, of_s, speed };
	}

	private end(phase: Phase): void {
		this.finished = true;
		this.onStopCapture();
		this.view.phase = phase;
		this.view.offline = null;
		this.stopTimers();
	}

	private stopTimers(): void {
		clearInterval(this.watchdog);
		clearTimeout(this.retryTimer);
		globalThis.removeEventListener?.("online", this.retryNow);
		globalThis.document?.removeEventListener("visibilitychange", this.onVisible);
	}

	/** The server lost the session (restart): the audio stays here for evaluate/download. */
	private lost(): void {
		if (this.finished) return;
		this.end("lost");
		this.view.line = { kind: "stopped" };
	}

	private done(report: Report | null): void {
		this.end("done");
		this.deps.store.drop(this.key);
		this.dispose();
		this.chunks = []; // the server has saved it: nothing to resend or download from here
		this.freed = 0;
		this.view.report = report;
		if (!report) {
			this.view.line = { kind: "nothing_recorded" };
			return;
		}
		const typed = this.view.points.map((p) => ({ text: p.text, answer: this.view.answers[p.key]?.trim() ?? "" }));
		this.view.points = report.bullets.map((text, i) => ({ key: `b${i}`, text }));
		this.view.status = report.status as Record<string, PointStatus>;
		this.view.answers = { ...report.answers } as Record<string, string>;
		this.view.segments = report.segments;
		this.view.line = { kind: "done", audio_s: report.audio_s };
		report.bullets.forEach((text, i) => {
			const mine = typed[i];
			if (mine?.text === text && mine.answer !== (report.answers[`b${i}`] ?? ""))
				this.onLateAnswer(`b${i}`, mine.answer);
		});
	}
}
