// The current talk, for the UI: wraps the framework-free `Talk` with a reactive view.

import type { PointEdit, StartConfig } from "#lib/api/types.gen.ts";
import { captureMicrophone, feed } from "#lib/core/capture.ts";
import type { StatusName } from "#lib/core/format.ts";
import { initialView, Talk, type TalkView } from "#lib/core/talk.ts";
import { answers } from "./answers.svelte.ts";

class TalkController {
	view = $state<TalkView | null>(null);
	talk: Talk | null = null;

	private begin(cfg: StartConfig, chunks: ArrayBuffer[] = []): Talk {
		this.talk?.dispose();
		const view = $state(initialView(cfg));
		this.view = view;
		const talk = new Talk(cfg, view, undefined, chunks);
		talk.onLateAnswer = (key, text) => this.answer(key, text);
		this.talk = talk;
		return talk;
	}

	/** A live talk from the microphone stream the start screen opened. */
	async startMic(cfg: StartConfig, stream: MediaStream, ctx?: AudioContext) {
		const talk = this.begin({ ...cfg, mode: "mic" });
		talk.onStopCapture = () => {
			for (const tr of stream.getTracks()) tr.stop();
		};
		await talk.start();
		if (talk.finished) {
			ctx?.close().catch(() => {});
			return;
		}
		const stop = await captureMicrophone(stream, (buf) => talk.push(buf), ctx);
		talk.onStopCapture = stop;
		if (talk.finished || talk.stopping) stop();
	}

	/** Rehearse: play a decoded recording into a talk at `speed` × real time. */
	async startFile(cfg: StartConfig, pcm: Float32Array, speed: number) {
		const talk = this.begin({ ...cfg, mode: "file" });
		await talk.start();
		const of = pcm.length / 16000;
		talk.onStopCapture = feed(
			pcm,
			speed,
			(buf, at) => {
				talk.push(buf);
				talk.playing(at, of, speed);
			},
			() => talk.stop(),
		);
	}

	/** Evaluate audio that is already complete (from this browser's copy). */
	upload(cfg: StartConfig, chunks: ArrayBuffer[]) {
		const talk = this.begin({ ...cfg, mode: "upload" }, chunks);
		talk.sendAllThenStop();
		return talk.start();
	}

	stop() {
		this.talk?.stop();
	}

	/** The speaker ticks, unticks or sets a point by hand; `null` hands it back to the judge. */
	override(key: string, status: StatusName | null) {
		this.talk?.override(key, status);
	}

	/** The answer typed for a point, during the talk or after it. */
	answer(key: string, text: string) {
		const v = this.view;
		if (!v?.report) return this.talk?.answer(key, text);
		answers.set(v.report, key, text);
		v.answers[key] = text;
		const st = v.report.status[key];
		if (st) v.status[key] = st;
	}

	/** Points added, changed or removed during the talk. */
	setPoints(points: PointEdit[]) {
		this.talk?.setPoints(points);
	}
}

export const talk = new TalkController();
