// The UI texts as data: one JSON file per language in `locales/` at the repository root,
// `en.json` is the reference. Framework-free, so the generator script (Node) and the app
// (Vite) share it.
//
// A leaf is either
//   - a string, with `{name}` placeholders: "Point {n}" becomes `(p: { n }) => string`;
//   - a plural: an object whose keys are CLDR plural categories (`one`, `other`, …), picked
//     by the `count` parameter with Intl.PluralRules: { "one": "1 list", "other": "{count} lists" }.
// Every other object is a group of keys. `meta` (the language's own name, `sameAsEnglish`)
// is not a text.

export type Raw = { [key: string]: string | Raw };
export type Params = Record<string, string | number>;

const CATEGORIES = ["zero", "one", "two", "few", "many", "other"];
const PLACEHOLDER = /\{(\w+)\}/g;

export interface Meta {
	/** the language's name in itself, shown by the language switch */
	name: string;
	/** keys whose text is the same as in English on purpose (names, symbols, loan words) */
	sameAsEnglish?: string[];
}

export interface Locale extends Raw {
	meta: Meta & Raw;
}

export function isPlural(v: unknown): v is Record<string, string> {
	if (!v || typeof v !== "object") return false;
	const keys = Object.keys(v);
	return keys.includes("other") && keys.every((k) => CATEGORIES.includes(k));
}

export function placeholders(s: string): string[] {
	return [...new Set([...s.matchAll(PLACEHOLDER)].map((m) => m[1] as string))];
}

export function format(s: string, params: Params): string {
	return s.replace(PLACEHOLDER, (all, name: string) => (name in params ? String(params[name]) : all));
}

type Leaf = string | Record<string, string>;

/** Every text by key path ("setup.point"), without `meta`. */
export function leaves(raw: Raw, prefix = ""): Map<string, Leaf> {
	const out = new Map<string, Leaf>();
	for (const [k, v] of Object.entries(raw)) {
		if (!prefix && k === "meta") continue;
		if (typeof v === "string" || isPlural(v)) out.set(prefix + k, v);
		else if (v && typeof v === "object") for (const [kk, vv] of leaves(v, `${prefix}${k}.`)) out.set(kk, vv);
		else out.set(prefix + k, v as unknown as string); // a number, null, …: validate() reports it
	}
	return out;
}

function paramsOf(v: Leaf): string[] {
	const all = typeof v === "string" ? placeholders(v) : Object.values(v).flatMap((s) => placeholders(String(s)));
	return [...new Set(all)].filter((p) => !isPlural(v) || p !== "count").sort();
}

/** What is wrong with a language file compared to English; empty when it is fine. */
export function validate(lang: string, locale: Locale, en: Locale): string[] {
	const problems: string[] = [];
	if (typeof locale.meta?.name !== "string" || !locale.meta.name.trim()) problems.push("meta.name is missing");
	const ref = leaves(en);
	const own = leaves(locale);
	const same = new Set(locale.meta?.sameAsEnglish ?? []);
	let needed: string[] = ["other"];
	try {
		needed = new Intl.PluralRules(lang).resolvedOptions().pluralCategories;
	} catch {
		problems.push(`"${lang}" is not a language code Intl knows (file name must be one, e.g. fr, pt-BR)`);
	}
	for (const [key, want] of ref) {
		const got = own.get(key);
		if (got === undefined) {
			problems.push(`${key}: missing`);
			continue;
		}
		if (isPlural(want) !== isPlural(got) || (typeof got !== "string" && !isPlural(got))) {
			problems.push(`${key}: must be ${isPlural(want) ? "a plural object" : "a string"}, like in en.json`);
			continue;
		}
		const texts = typeof got === "string" ? [got] : Object.values(got);
		if (texts.some((s) => typeof s !== "string" || !s.trim())) problems.push(`${key}: empty text`);
		const a = paramsOf(want).join(", ");
		const b = paramsOf(got).join(", ");
		if (a !== b) problems.push(`${key}: placeholders {${b}} instead of {${a}}`);
		if (isPlural(got)) {
			const missing = needed.filter((c) => !(c in got));
			if (missing.length) problems.push(`${key}: plural forms missing for ${lang}: ${missing.join(", ")}`);
		}
		if (lang !== "en" && JSON.stringify(got) === JSON.stringify(want) && !same.has(key))
			problems.push(`${key}: same as English (translate it, or list it in meta.sameAsEnglish)`);
	}
	for (const key of own.keys()) if (!ref.has(key)) problems.push(`${key}: not in en.json`);
	for (const key of same) if (!ref.has(key)) problems.push(`meta.sameAsEnglish: ${key} is not in en.json`);
	return problems;
}

/** The texts of a language as the object `t` serves: placeholders become functions,
 *  a key missing in the language falls back to English. */
export function compile(lang: string, raw: Raw, en: Raw): unknown {
	let rules: Intl.PluralRules | undefined;
	const plural = (n: number) => {
		rules ??= new Intl.PluralRules(lang);
		return rules.select(n);
	};
	const walk = (own: Raw | undefined, ref: Raw): Record<string, unknown> => {
		const out: Record<string, unknown> = {};
		for (const [k, want] of Object.entries(ref)) {
			const got = own?.[k];
			if (isPlural(want)) {
				const forms = isPlural(got) ? got : want;
				out[k] = (p: Params & { count: number }) => format(forms[plural(p.count)] ?? forms.other ?? "", p);
			} else if (typeof want === "string") {
				const text = typeof got === "string" ? got : want;
				out[k] = placeholders(want).length ? (p: Params) => format(text, p) : text;
			} else {
				out[k] = walk(got && typeof got === "object" ? got : undefined, want);
			}
		}
		return out;
	};
	const { meta: _, ...texts } = en;
	return walk(raw, texts as Raw);
}

/** TypeScript for the `Messages` interface, from en.json: keys, and each function's parameters. */
export function typeSource(en: Raw): string {
	const key = (k: string) => (/^[A-Za-z_$][\w$]*$/.test(k) ? k : JSON.stringify(k));
	const walk = (o: Raw, depth: number): string => {
		const pad = "\t".repeat(depth);
		const lines = Object.entries(o).map(([k, v]) => {
			if (isPlural(v)) {
				const ps = paramsOf(v).map((p) => `${key(p)}: string | number`);
				return `${pad}${key(k)}: (p: { ${["count: number", ...ps].join("; ")} }) => string;`;
			}
			if (typeof v === "string") {
				const ps = placeholders(v).map((p) => `${key(p)}: string | number`);
				return ps.length ? `${pad}${key(k)}: (p: { ${ps.join("; ")} }) => string;` : `${pad}${key(k)}: string;`;
			}
			return `${pad}${key(k)}: {\n${walk(v, depth + 1)}\n${pad}};`;
		});
		return lines.join("\n");
	};
	const { meta: _, ...texts } = en;
	return `${[
		"// Generated by web/scripts/gen-i18n.ts from locales/en.json. Do not edit:",
		"// change locales/en.json and run `npm run gen:i18n` in web/.",
		"",
		"export interface Messages {",
		walk(texts as Raw, 1),
		"}",
	].join("\n")}\n`;
}
