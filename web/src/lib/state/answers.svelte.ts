// Answers typed after a talk, on its page or in the history: shown at once, saved a moment
// later, tried again while the server is away.

import { ApiError, api } from "#lib/api/client.ts";
import type { Report } from "#lib/api/types.gen.ts";
import { beginsAnswer } from "#lib/core/talk.ts";
import { errorText } from "#lib/i18n/index.ts";
import { history } from "./history.svelte.ts";

const DELAY_MS = 400;
const RETRY_MS = 3000;

interface Pending {
	id: string;
	key: string;
	text: string;
	timer?: ReturnType<typeof setTimeout>;
	saving?: boolean;
}

class Answers {
	/** Why the last save failed; empty once it worked. */
	error = $state("");
	private readonly pending = new Map<string, Pending>();

	constructor() {
		// closing the page: send what is still waiting
		globalThis.addEventListener?.("pagehide", () => {
			for (const p of this.pending.values()) api.answer(p.id, p.key, p.text).catch(() => {});
		});
	}

	/** Change an answer in `report` (reactive) and save it. */
	set(report: Report, key: string, text: string) {
		const st = report.status[key];
		if (!st) return;
		if (beginsAnswer(report.answers[key], text, st.status)) {
			report.status[key] = { ...st, status: "explained", at: null, lag: null, manual: true };
		}
		report.answers[key] = text;
		const slot = `${report.id} ${key}`;
		const p = this.pending.get(slot) ?? { id: report.id, key, text };
		p.text = text;
		this.pending.set(slot, p);
		if (!p.saving) this.later(slot, p, DELAY_MS);
	}

	private later(slot: string, p: Pending, ms: number) {
		clearTimeout(p.timer);
		p.timer = setTimeout(() => this.save(slot, p), ms);
	}

	/** One request per answer at a time, so an older text never lands after a newer one. */
	private async save(slot: string, p: Pending) {
		const text = p.text;
		p.saving = true;
		let wait = 0;
		try {
			await api.answer(p.id, p.key, text);
			this.error = "";
		} catch (e) {
			this.error = errorText(e);
			// deleted meanwhile (or refused): trying again cannot help
			if (!(e instanceof ApiError && e.status < 500)) wait = RETRY_MS;
		}
		p.saving = false;
		if (wait || p.text !== text) this.later(slot, p, wait);
		else {
			this.pending.delete(slot);
			history.changed();
		}
	}
}

export const answers = new Answers();
