// Finds and highlights matches in a part of the page without changing its DOM (CSS Custom
// Highlight API; a browser without it still jumps to the matches).
//
// Searched is the text inside [data-find="<where>"], except links, buttons and [data-nofind].
// A text field there is one match as a whole. [data-at] gives the time of a transcript line.

import { ranges } from "./search.ts";

export type Stop = { range: Range; where: string; at: number | null; field: HTMLTextAreaElement | null };

const BLOCK = "p,li,td,h3,div";

export function collect(root: HTMLElement, words: string[]): Stop[] {
	const stops: Stop[] = [];
	if (!words.length) return stops;
	for (const box of root.querySelectorAll<HTMLElement>("[data-find]")) {
		const where = box.dataset.find ?? "";
		const nodes: { node: Text; start: number }[] = [];
		let text = "";
		let block: Element | null | undefined;
		const walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
		while (walk.nextNode()) {
			const node = walk.currentNode as Text;
			const el = node.parentElement;
			if (!el || el.closest("a,button,textarea,[data-nofind]")) continue;
			const b = el.closest(BLOCK);
			if (b !== block) text += " "; // paragraphs do not run into each other, phrases may span them
			block = b;
			nodes.push({ node, start: text.length });
			text += node.data;
		}
		let n = 0;
		for (const [a, e] of ranges(text, words)) {
			while (n + 1 < nodes.length && (nodes[n + 1]?.start ?? 0) <= a) n++;
			let m = n;
			while (m + 1 < nodes.length && (nodes[m + 1]?.start ?? 0) < e) m++;
			const first = nodes[n];
			const last = nodes[m];
			if (!first || !last) continue;
			const range = document.createRange();
			range.setStart(first.node, Math.min(a - first.start, first.node.length));
			range.setEnd(last.node, Math.min(e - last.start, last.node.length));
			const at = first.node.parentElement?.closest<HTMLElement>("[data-at]")?.dataset.at;
			stops.push({ range, where, at: at === undefined ? null : Number(at), field: null });
		}
		for (const field of box.querySelectorAll("textarea")) {
			if (!ranges(field.value, words).length) continue;
			const range = document.createRange();
			range.selectNode(field);
			stops.push({ range, where: "answer", at: null, field });
		}
	}
	return stops.sort((a, b) => a.range.compareBoundaryPoints(Range.START_TO_START, b.range));
}

/** Highlight all matches, the current one stronger. An empty list clears everything. */
export function paint(root: HTMLElement, stops: Stop[], current: Stop | undefined): void {
	for (const f of root.querySelectorAll("textarea[data-hit]")) f.removeAttribute("data-hit");
	for (const s of stops) s.field?.setAttribute("data-hit", s === current ? "current" : "");
	if (typeof CSS === "undefined" || !("highlights" in CSS)) return;
	const text = stops.filter((s) => !s.field);
	CSS.highlights.set("find", new Highlight(...text.filter((s) => s !== current).map((s) => s.range)));
	CSS.highlights.set("find-current", new Highlight(...text.filter((s) => s === current).map((s) => s.range)));
}

export function scrollTo(stop: Stop): void {
	const el = stop.field ?? stop.range.startContainer.parentElement;
	el?.scrollIntoView({ block: "center" });
}
