import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";
import { ApiError } from "#lib/api/client.ts";
import { ListError } from "#lib/core/lists.ts";
import { compile, type Locale, typeSource, validate } from "./catalog.ts";
import { errorText, LANGS, languageName, lineText, offlineText, stepText, sttText, t, timingText, ui } from "./index";
import { match } from "./lang.svelte.ts";

const DIR = join(import.meta.dirname, "..", "..", "..", "..", "locales");
const FILES = readdirSync(DIR).filter((f) => f.endsWith(".json"));
const read = (f: string) => JSON.parse(readFileSync(join(DIR, f), "utf8")) as Locale;
const en = read("en.json");

describe("language files", () => {
	it("are all bundled, English first", () => {
		expect([...LANGS].sort()).toEqual(FILES.map((f) => f.slice(0, -5)).sort());
		expect(LANGS[0]).toBe("en");
	});

	// the generalised key parity test: every file has exactly en.json's keys, placeholders and plural forms
	it.each(FILES)("%s matches en.json", (f) => {
		expect(validate(f.slice(0, -5), read(f), en)).toEqual([]);
	});

	it("messages.gen.ts is up to date (npm run gen:i18n)", () => {
		expect(readFileSync(join(import.meta.dirname, "messages.gen.ts"), "utf8")).toBe(typeSource(en));
	});

	it("validate() finds what a new language file gets wrong", () => {
		const fr = {
			meta: { name: "Français" },
			nav: { history: "Historique", newTalk: "+ Nouvel exposé" },
			setup: { point: "Point {x}", imported: { other: "{count} listes importées." } },
			extra: "?",
		} as unknown as Locale;
		const problems = validate("fr", fr, en).join("\n");
		expect(problems).toContain("nav.earlierTalks: missing");
		expect(problems).toContain("setup.point: placeholders {x} instead of {n}");
		expect(problems).toContain("setup.imported: plural forms missing for fr: one");
		expect(problems).toContain("extra: not in en.json");
		expect(problems).not.toContain("nav.history");
		expect(validate("fr", { ...read("de.json"), meta: { name: "x" } } as Locale, en).join()).toContain(
			"theme.system: same as English",
		);
	});

	it("compile() fills placeholders, picks plurals by language, falls back to English", () => {
		const raw = { setup: { point: "Punkt {n}", imported: { one: "eine", other: "{count} Stück" } } };
		const m = compile("de", raw, en) as typeof t;
		expect(m.setup.point({ n: 3 })).toBe("Punkt 3");
		expect(m.setup.imported({ count: 1 })).toBe("eine");
		expect(m.setup.imported({ count: 5 })).toBe("5 Stück");
		expect(m.setup.addPoint).toBe("+ Add a point");
	});

	it("matches the browser's language to a file", () => {
		expect(match("de-AT", ["en", "de"])).toBe("de");
		expect(match("pt-BR", ["en", "pt", "pt-BR"])).toBe("pt-BR");
		expect(match("fr", ["en", "de"])).toBeNull();
		expect(languageName("de")).toBe("Deutsch");
	});
});

describe("UI language", () => {
	it("switches every text at once and remembers the choice", () => {
		ui.set("de");
		expect(t.bar.start).toBe("Start");
		expect(t.live.editPoints).toBe("✎ Punkte bearbeiten");
		expect(t.live.missed({ count: 1 })).toBe("1 Punkt nicht vollständig behandelt");
		expect(t.live.missed({ count: 2 })).toBe("2 Punkte nicht vollständig behandelt");
		expect(localStorage.getItem("ui_lang")).toBe("de");
		expect(document.documentElement.lang).toBe("de");
		ui.set("xx"); // no such file: ignored
		expect(ui.lang).toBe("de");
		ui.set("en");
		expect(t.live.editPoints).toBe("✎ Edit points");
	});

	it("translates what the server and the browser only say in English", () => {
		ui.set("de");
		expect(lineText({ kind: "error", code: "judge_unreachable", message: "judge model not reachable: x" })).toBe(
			"⚠ Das Prüfmodell (Ollama) ist nicht erreichbar.",
		);
		expect(lineText({ kind: "error", code: null, message: "something new" })).toBe("⚠ something new");
		expect(lineText({ kind: "playing", at_s: 5, of_s: 65, speed: 4 })).toBe("spiele Aufnahme 0:05 / 1:05 mit 4×");
		expect(lineText({ kind: "connecting" })).toBe("");
		expect(sttText("gpu_full", "GPU memory is full (7 GB) …")).toMatch(/^Der GPU-Speicher ist voll/);
		expect(sttText("error", "CUDA broke")).toBe("Die Spracherkennung funktioniert nicht (CUDA broke).");
		expect(errorText(new ApiError("This session does not exist", 404, "not_found"))).toBe(
			"Diese Sitzung gibt es nicht (mehr).",
		);
		expect(errorText(new ApiError("Not Found", 404))).toBe("Diese Sitzung gibt es nicht (mehr).");
		expect(errorText(new ApiError("Internal Server Error", 500))).toBe(
			"Der Server hat mit einem Fehler geantwortet (500).",
		);
		expect(errorText(new ListError("no_points"))).toBe("keine Punkte in dieser Datei");
		expect(errorText(new TypeError("Failed to fetch"))).toBe("Der Server ist nicht erreichbar.");
		expect(errorText(new DOMException("Permission denied", "NotAllowedError"))).toMatch(/^Zugriff verweigert/);
		expect(stepText("notes", 2, 3)).toBe("Notizen zu Teil 2 von 3");
		expect(offlineText(true, "0:12", 3)).toBe(
			"Offline – die Aufnahme läuft weiter, 0:12 zwischengespeichert. Neuer Versuch in 3 s.",
		);
		ui.set("en");
		expect(stepText("paused", null, null)).toBe("paused while a talk is running");
		expect(offlineText(false, "0:12", null)).toBe("Offline – 0:12 buffered. Connecting to the server now.");
		expect(timingText({ stt_s: 1, chunk_s: 5, backlog_s: 0, judge_s: null })).toBe(
			"speech-to-text: 1s for 5s of audio · backlog 0s",
		);
	});
});

// Text written straight into a component instead of going through `t`. Pragmatic: it looks at
// text between tags and at the attributes people read, after dropping {expressions}.
const SRC = join(import.meta.dirname, "..", "..");
const BRAND = ["talk", "check", "talkcheck", "talkcheck ·"];

function svelteFiles(dir: string): string[] {
	return readdirSync(dir, { withFileTypes: true }).flatMap((d) =>
		d.isDirectory() ? svelteFiles(join(dir, d.name)) : d.name.endsWith(".svelte") ? [join(dir, d.name)] : [],
	);
}

function hardcoded(source: string): string[] {
	let s = source
		.replace(/<script[\s\S]*?<\/script>/g, "")
		.replace(/<style[\s\S]*?<\/style>/g, "")
		.replace(/<!--[\s\S]*?-->/g, "")
		.replace(/`[^`]*`/g, "``"); // template strings inside {…}: their own braces would confuse the next step
	// innermost first; the stand-in has no braces, so the enclosing {…} is found next round
	for (let i = 0; i < 6; i++) s = s.replace(/\{[^{}]*\}/g, "⟨⟩");
	const found: string[] = [];
	for (const m of s.matchAll(/>([^<>]*)</g)) {
		const text = (m[1] ?? "").replace(/⟨⟩/g, " ").trim();
		if (/\p{L}{2,}/u.test(text) && !BRAND.includes(text)) found.push(text);
	}
	for (const m of s.matchAll(/\b(aria-label|title|placeholder|alt|label)="([^"]*)"/g)) {
		if (/\p{L}{2,}/u.test((m[2] ?? "").replace(/⟨⟩/g, ""))) found.push(m[0]);
	}
	return found;
}

describe("components", () => {
	it("hardcoded() finds text outside {expressions}", () => {
		expect(hardcoded(`<p>Hello</p><b title="Info">{t.x}</b><i aria-label={t.y}>✎ {n}</i>`)).toEqual([
			"Hello",
			'title="Info"',
		]);
	});

	it("show no text that bypasses the translation", () => {
		const found = svelteFiles(SRC).flatMap((f) =>
			hardcoded(readFileSync(f, "utf8")).map((x) => `${relative(SRC, f)}: ${x}`),
		);
		expect(found).toEqual([]);
	});
});
