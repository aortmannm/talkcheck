// Every language file in locales/ (repository root), bundled: the app works offline, and
// adding locales/<code>.json adds the language. English comes first, the rest by code.

import type { Locale } from "./catalog.ts";

const files = import.meta.glob<Locale>("../../../../locales/*.json", { eager: true, import: "default" });

export const LOCALES: Record<string, Locale> = Object.fromEntries(
	Object.entries(files).map(([path, locale]) => [path.replace(/^.*\/|\.json$/g, ""), locale]),
);

export const LANGS: string[] = Object.keys(LOCALES).sort((a, b) =>
	a === "en" ? -1 : b === "en" ? 1 : a.localeCompare(b),
);
