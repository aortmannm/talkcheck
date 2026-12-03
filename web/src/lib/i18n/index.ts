// The UI's texts in the chosen language (`ui.lang`), from locales/<lang>.json. `t` reads
// through to the current language, so components that use `t.x.y` follow a switch without
// a reload. Texts with placeholders are functions: `t.setup.point({ n: 3 })`.
// The keys and their parameters are typed from locales/en.json (messages.gen.ts).

import { ApiError, type ApiErrorCode } from "#lib/api/client.ts";
import type { ErrorMsg, SummaryStatus } from "#lib/api/types.gen.ts";
import type { StatusName } from "#lib/core/format.ts";
import { fmt } from "#lib/core/format.ts";
import { ListError, type ListErrorCode } from "#lib/core/lists.ts";
import type { Line } from "#lib/core/talk.ts";
import { compile } from "./catalog.ts";
import { ui } from "./lang.svelte.ts";
import { LANGS, LOCALES } from "./locales.ts";
import type { Messages } from "./messages.gen.ts";

export type { Messages };
export { LANGS, ui };

// Codes the code looks texts up by: one without a text in en.json is a type error here.
type Has<T, K extends PropertyKey> = [K] extends [keyof T] ? true : never;
true satisfies Has<Messages["status"], StatusName>;
true satisfies Has<Messages["errors"]["ws"], NonNullable<ErrorMsg["code"]>>;
true satisfies Has<Messages["errors"]["api"], ApiErrorCode>;
true satisfies Has<Messages["errors"]["lists"], ListErrorCode>;
true satisfies Has<Messages["summary"]["step"], NonNullable<SummaryStatus["step"]>>;
true satisfies Has<Messages["live"]["line"], Exclude<Line["kind"], "connecting">>;

const en = LOCALES.en ?? { meta: { name: "English" } };
const compiled = new Map<string, Messages>();

/** The texts of a language (English for one that has no file). */
export function messages(lang: string): Messages {
	let m = compiled.get(lang);
	if (!m) {
		m = compile(lang, LOCALES[lang] ?? en, en) as Messages;
		compiled.set(lang, m);
	}
	return m;
}

export const t: Messages = new Proxy({} as Messages, {
	get: (_, key) => Reflect.get(messages(ui.lang), key),
});

/** A language's name in itself ("Deutsch"), for the language switch. */
export function languageName(lang: string): string {
	return LOCALES[lang]?.meta.name ?? lang;
}

/** A text from a group by a key that comes from outside (a browser error name, a server value). */
export function lookup<T extends object>(group: T, key: string | number | null | undefined): string | undefined {
	const v = key === null || key === undefined ? undefined : (group as Record<string, unknown>)[String(key)];
	return typeof v === "string" ? v : undefined;
}

/** A failure as text in the UI language: API errors, list imports, the microphone, the network. */
export function errorText(e: unknown): string {
	if (e instanceof ApiError) {
		return (
			lookup(t.errors.api, e.code) ??
			(e.status === 404 ? t.errors.api.not_found : t.errors.server({ status: e.status }))
		);
	}
	if (e instanceof ListError) return t.errors.lists[e.code];
	if (e instanceof TypeError) return t.errors.network; // fetch() without an answer
	const err = e as { name?: string; message?: string } | null;
	return lookup(t.errors.mic, err?.name) ?? err?.message ?? String(e);
}

/** What speech recognition is doing, from the state it reports (its message is English). */
export function sttText(state: string, message: string): string {
	switch (state) {
		case "connecting":
		case "loading":
		case "unloaded":
		case "gpu_full":
		case "unreachable":
			return t.stt[state];
		default:
			return state === "error" && message ? t.stt.errorDetail({ detail: message }) : t.stt.error;
	}
}

/** The status line under the live checklist. */
export function lineText(l: Line): string {
	const line = t.live.line;
	switch (l.kind) {
		case "connecting":
			return "";
		case "sending":
		case "listening":
		case "evaluating":
		case "stopped":
		case "nothing_recorded":
			return line[l.kind];
		case "catching_up":
			return line.catching_up({ behind: fmt(l.behind_s) });
		case "playing":
			return line.playing({ at: fmt(l.at_s), of: fmt(l.of_s), speed: l.speed });
		case "finishing":
			return l.offline ? line.finishing_offline : line.finishing;
		case "finishing_progress":
			return line.finishing_progress({ server: fmt(l.server_s), total: fmt(l.total_s) });
		case "error":
			return line.error({ message: lookup(t.errors.ws, l.code) ?? l.message });
		case "done":
			return line.done({ audio: fmt(l.audio_s) });
	}
}

/** What the summary is doing, from the step the server reports. */
export function stepText(step: SummaryStatus["step"], part: number | null, parts: number | null): string {
	const s = t.summary.step;
	switch (step) {
		case "paused":
		case "writing":
			return s[step];
		case "notes":
			return s.notes({ part: part ?? "?", parts: parts ?? "?" });
		default:
			return s.waiting;
	}
}

/** The offline banner during a talk. */
export function offlineText(recording: boolean, buffered: string, wait: number | null): string {
	const retry = wait === null ? t.live.retryNow : t.live.retryIn({ s: wait });
	return (recording ? t.live.offlineRecording : t.live.offline)({ buffered, retry });
}

/** How long speech recognition and the judge took for the last piece. */
export function timingText(x: { stt_s: number; chunk_s: number; backlog_s: number; judge_s: number | null }): string {
	const p = { stt: x.stt_s, chunk: x.chunk_s, backlog: x.backlog_s };
	return x.judge_s ? t.live.timingJudge({ ...p, judge: x.judge_s }) : t.live.timing(p);
}
