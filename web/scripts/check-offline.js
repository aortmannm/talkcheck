// Fails the build if it would make the browser contact another host: the app must work
// on a LAN without internet. URLs inside strings that are never fetched (XML namespaces,
// links in Svelte's error messages) are allowed.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const ALLOWED = [/^http:\/\/www\.w3\.org\//, /^https:\/\/svelte\.dev\/e\//];
const root = new URL("../build/", import.meta.url).pathname;
/** @type {string[]} */
const bad = [];

/** @param {string} dir */
function walk(dir) {
	for (const name of readdirSync(dir)) {
		const p = join(dir, name);
		if (statSync(p).isDirectory()) walk(p);
		else if (/\.(html|js|css|json|svg|webmanifest)$/.test(name)) {
			for (const m of readFileSync(p, "utf8").matchAll(/(?:https?:)?\/\/[a-z0-9.-]+\.[a-z]{2,}[^\s"'`)<>]*/gi)) {
				const url = m[0].startsWith("//") ? `https:${m[0]}` : m[0];
				if (!ALLOWED.some((a) => a.test(url))) bad.push(`${p.slice(root.length)}: ${url}`);
			}
		}
	}
}

walk(root);
if (bad.length) {
	console.error("The build refers to external hosts (the app must work offline on a LAN):");
	for (const b of [...new Set(bad)]) console.error(`  ${b}`);
	process.exit(1);
}
console.log("build: no external URLs");
