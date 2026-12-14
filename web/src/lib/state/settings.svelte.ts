// What the browser remembers between visits (localStorage). Keys are the same as in the
// first version of the app, so existing points survive the update. Saved lists are on the
// server (state/lists.svelte.ts); an old "lists" key moves there once.

import { cleanTarget } from "#lib/core/lists.ts";
import { storage } from "#lib/core/storage.ts";

export type Theme = "system" | "light" | "dark";

function initialPoints(): string[] {
	const saved = storage.get<string[] | null>("points", null);
	if (saved) return saved;
	// older versions kept a plain textarea
	return (storage.raw("bullets") ?? "")
		.split("\n")
		.map((s) => s.trim())
		.filter(Boolean);
}

class Settings {
	points = $state<string[]>(initialPoints());
	lang = $state<string>(storage.raw("lang") || "de");
	mic = $state<string>(storage.raw("mic") || "");
	theme = $state<Theme>((storage.raw("theme") as Theme | null) || "system");
	/** Planned length of the talk in minutes; null = no target, the timer only counts. */
	targetMin = $state<number | null>(cleanTarget(storage.get<unknown>("target_min", null)));
	/** The saved list these points were loaded from or last saved as (its server id), so
	 * "Update" can save back to it and "Save as list" can offer its name; null = none. */
	listId = $state<string | null>(storage.raw("list_id") || null);

	/** The points as sent to the server: trimmed, no empty ones. */
	get bullets(): string[] {
		return this.points.map((s) => s.trim()).filter(Boolean);
	}

	setPoints(points: string[]) {
		this.points = points;
		storage.set("points", points);
		if (!points.some((p) => p.trim())) this.setListId(null); // all points gone: a new, unsaved list
	}
	setListId(id: string | null) {
		this.listId = id;
		if (id) storage.setRaw("list_id", id);
		else storage.remove("list_id");
	}
	savePoints() {
		storage.set("points", this.points);
	}
	setTarget(min: unknown) {
		this.targetMin = cleanTarget(min);
		if (this.targetMin) storage.set("target_min", this.targetMin);
		else storage.remove("target_min");
	}
	setLang(lang: string) {
		this.lang = lang;
		storage.setRaw("lang", lang);
	}
	setMic(id: string) {
		this.mic = id;
		if (id) storage.setRaw("mic", id);
		else storage.remove("mic");
	}
	setTheme(theme: Theme) {
		this.theme = theme;
		if (theme === "system") {
			storage.remove("theme");
			delete document.documentElement.dataset.theme;
		} else {
			storage.setRaw("theme", theme);
			document.documentElement.dataset.theme = theme;
		}
	}
}

export const settings = new Settings();
