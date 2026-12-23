// Marks the matches of a search in a text. Reads a query like the server (app/talkcheck/search.py);
// tests/search_cases.json checks both.

/** Lower case without accents: "Größe" -> "grosse". */
export function fold(s: string): string {
	return s.toLowerCase().replace(/ß/g, "ss").normalize("NFKD").replace(/\p{M}/gu, "");
}

/** The folded words and "phrases" of a query. A single letter is ignored: it is a word being typed. */
export function terms(query: string): string[] {
	const out: string[] = [];
	for (const m of query.replace(/[„“”«»]/g, '"').matchAll(/"([^"]*)"|([^\s"]+)/g)) {
		const t = fold(m[1] || m[2] || "")
			.trim()
			.replace(/\s+/g, " ");
		if ((t.length > 1 || /^\d$/.test(t)) && !out.includes(t)) out.push(t);
	}
	return out;
}

/** Where the words occur, as [start, end) in reading order; overlapping matches become one. */
export function ranges(text: string, words: string[]): [number, number][] {
	let folded = "";
	const from: number[] = []; // index in `text` of each folded character
	let i = 0;
	for (const c of text) {
		// a run of white space counts as one space
		const f = /\s/.test(c) ? (folded.endsWith(" ") ? "" : " ") : fold(c);
		for (let k = 0; k < f.length; k++) from.push(i);
		folded += f;
		i += c.length;
	}
	from.push(text.length);
	const found: [number, number][] = [];
	for (const w of words) {
		for (let p = folded.indexOf(w); p >= 0; p = folded.indexOf(w, p + w.length)) {
			let e = p + w.length;
			while (e < folded.length && from[e] === from[e - 1]) e++; // the whole letter, also half an "ß"
			found.push([from[p] ?? 0, from[e] ?? text.length]);
		}
	}
	found.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
	const out: [number, number][] = [];
	for (const r of found) {
		const last = out.at(-1);
		if (last && r[0] < last[1]) last[1] = Math.max(last[1], r[1]);
		else out.push(r);
	}
	return out;
}

export type Part = { text: string; hit: boolean };

/** The text cut into matches and the rest. */
export function parts(text: string, words: string[]): Part[] {
	const out: Part[] = [];
	let at = 0;
	for (const [a, b] of ranges(text, words)) {
		if (a > at) out.push({ text: text.slice(at, a), hit: false });
		out.push({ text: text.slice(a, b), hit: true });
		at = b;
	}
	if (at < text.length) out.push({ text: text.slice(at), hit: false });
	return out;
}
