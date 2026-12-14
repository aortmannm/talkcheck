// Saved point lists as a file: export all lists as JSON, import JSON or plain text (one
// point per line). Pure functions, so they are easy to test; the UI does the file picking.
// The lists themselves live on the server (state/lists.svelte.ts).

import { splitPoints } from "./format";

export interface SavedList {
	name: string;
	points: string[];
	/** Planned length of the talk in minutes, if set. */
	target_min?: number | null;
}

const FORMAT = "talkcheck-lists";

/** Only the list's own fields: the server's `id` and `updated` stay out of the file. */
export function exportLists(lists: SavedList[]): string {
	const plain = lists.map(({ name, points, target_min }) => ({ name, points, target_min: target_min ?? null }));
	return `${JSON.stringify({ format: FORMAT, version: 1, lists: plain }, null, 2)}\n`;
}

/** A target length from a file or an input: a positive number of minutes, else null. */
export function cleanTarget(v: unknown): number | null {
	const n = typeof v === "string" ? Number.parseFloat(v.replace(",", ".")) : typeof v === "number" ? v : Number.NaN;
	return Number.isFinite(n) && n > 0 ? Math.min(600, Math.round(n * 10) / 10) : null;
}

function clean(l: unknown): SavedList | null {
	if (!l || typeof l !== "object") return null;
	const o = l as Record<string, unknown>;
	const name = typeof o.name === "string" ? o.name.trim().slice(0, 60) : "";
	const points = Array.isArray(o.points)
		? o.points.filter((p): p is string => typeof p === "string").map((p) => p.replace(/\s+/g, " ").trim())
		: [];
	const pts = points.filter(Boolean);
	if (!name || !pts.length) return null;
	return { name, points: pts, target_min: cleanTarget(o.target_min) };
}

/** The usable lists in something read from a file or from old browser storage. */
export function cleanLists(raw: unknown): SavedList[] {
	return (Array.isArray(raw) ? raw : []).map(clean).filter((l): l is SavedList => l !== null);
}

/**
 * The lists in a file. JSON: our export, a bare array of lists, or one list. Anything else is
 * read as text, one point per line ("- " and "1." are dropped), named after the file.
 * Throws if nothing usable is in it.
 */
export type ListErrorCode = "invalid_json" | "no_lists" | "no_points";

/** Why a file could not be imported; the UI translates `code`. */
export class ListError extends Error {
	constructor(readonly code: ListErrorCode) {
		super(code);
	}
}

export function parseLists(text: string, fileName = "list"): SavedList[] {
	const trimmed = text.trim();
	if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
		let data: unknown;
		try {
			data = JSON.parse(trimmed);
		} catch {
			throw new ListError("invalid_json");
		}
		const raw = Array.isArray(data) ? data : ((data as { lists?: unknown }).lists ?? [data]);
		const lists = cleanLists(raw);
		if (!lists.length) throw new ListError("no_lists");
		return lists;
	}
	const points = splitPoints(text);
	if (!points.length) throw new ListError("no_points");
	const name =
		fileName
			.replace(/\.[^.]*$/, "")
			.trim()
			.slice(0, 60) || "list";
	return [{ name, points, target_min: null }];
}

/** The name "Save as list" offers: the list these points came from or were last saved as, else
 * the start of the first point (up to a colon, comma or full stop), else nothing. */
export function defaultListName(active: { name: string } | null | undefined, points: string[]): string {
	if (active?.name) return active.name;
	return (points[0] ?? "").split(/[:,.]/)[0]?.trim().slice(0, 30) ?? "";
}

/** Whether a saved list holds exactly these points and this target: "Update" has nothing to do.
 * Points are compared the way the server keeps them (whitespace collapsed, empty ones dropped). */
export function sameAsSaved(saved: SavedList, points: string[], target_min: number | null | undefined): boolean {
	const pts = points.map((p) => p.replace(/\s+/g, " ").trim()).filter(Boolean);
	return (
		saved.points.length === pts.length &&
		saved.points.every((p, i) => p === pts[i]) &&
		(saved.target_min ?? null) === (target_min ?? null)
	);
}

export type TimerLevel = "none" | "ok" | "warn" | "over";

/** How the timer looks: amber from 80 % of the target, red over it. */
export function timerLevel(elapsed_s: number, target_min: number | null | undefined): TimerLevel {
	if (!target_min) return "none";
	const f = elapsed_s / (target_min * 60);
	return f > 1 ? "over" : f >= 0.8 ? "warn" : "ok";
}
