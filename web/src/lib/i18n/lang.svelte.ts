// The app's own language (not the talk's): a choice remembered in this browser, else the
// first of the browser's languages that has a file in locales/, else English. Reactive, so
// switching changes every text at once.

import { storage } from "#lib/core/storage.ts";
import { LANGS } from "./locales.ts";

/** "de-AT" → "de-AT" if there is such a file, else "de"; null if neither. */
export function match(tag: string, langs: readonly string[] = LANGS): string | null {
	const lower = tag.toLowerCase();
	return (
		langs.find((l) => l.toLowerCase() === lower) ?? langs.find((l) => l.toLowerCase() === lower.split("-")[0]) ?? null
	);
}

function initial(): string {
	const saved = storage.raw("ui_lang");
	if (saved && LANGS.includes(saved)) return saved;
	const langs = typeof navigator === "undefined" ? [] : (navigator.languages ?? [navigator.language]);
	for (const tag of langs) {
		const m = tag && match(tag);
		if (m) return m;
	}
	return "en";
}

class Ui {
	lang = $state<string>(initial());

	set(lang: string) {
		if (!LANGS.includes(lang)) return;
		this.lang = lang;
		storage.setRaw("ui_lang", lang);
		if (typeof document !== "undefined") document.documentElement.lang = lang;
	}

	/** The language after the current one, for the switch in the header. */
	get next(): string {
		return LANGS[(LANGS.indexOf(this.lang) + 1) % LANGS.length] ?? "en";
	}
}

export const ui = new Ui();
