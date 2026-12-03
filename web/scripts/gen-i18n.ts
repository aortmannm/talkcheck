// Checks every language file in locales/ against locales/en.json and generates
// src/lib/i18n/messages.gen.ts (the typed keys of `t`) from en.json.
//   npm run gen:i18n            check, then write the file
//   npm run gen:i18n -- --check check, and exit 1 if the file is out of date (CI, build)
// Adding a language is adding locales/<code>.json; this script says what is missing.
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { type Locale, typeSource, validate } from "../src/lib/i18n/catalog.ts";

const dir = new URL("../../locales/", import.meta.url);
const read = (f: string) => JSON.parse(readFileSync(new URL(f, dir), "utf8")) as Locale;
const en = read("en.json");

let failed = false;
for (const f of readdirSync(dir)
	.filter((f) => f.endsWith(".json"))
	.sort()) {
	const problems = validate(f.slice(0, -5), read(f), en);
	for (const p of problems) console.error(`locales/${f}: ${p}`);
	failed ||= problems.length > 0;
}
if (failed) process.exit(1);

const out = new URL("../src/lib/i18n/messages.gen.ts", import.meta.url);
const ts = typeSource(en);
if (process.argv.includes("--check")) {
	let old = "";
	try {
		old = readFileSync(out, "utf8");
	} catch {}
	if (old !== ts) {
		console.error("web/src/lib/i18n/messages.gen.ts is out of date: run npm run gen:i18n in web/");
		process.exit(1);
	}
} else {
	writeFileSync(out, ts);
	console.log("wrote web/src/lib/i18n/messages.gen.ts");
}
