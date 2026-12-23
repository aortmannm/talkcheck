import { afterEach, expect, test } from "vitest";
import cases from "../../../../tests/search_cases.json";
import { collect } from "./find.ts";
import { parts, terms } from "./search.ts";

test.each(cases.terms as [string, string[]][])("terms of %j", (query, expected) => {
	expect(terms(query)).toEqual(expected);
});

test.each(cases.marks as [string, string, string[]][])("marks in %j for %j", (text, query, expected) => {
	const p = parts(text, terms(query));
	expect(p.filter((x) => x.hit).map((x) => x.text)).toEqual(expected);
	expect(p.map((x) => x.text).join("")).toBe(text);
});

afterEach(() => {
	document.body.innerHTML = "";
});

test("finds matches across lines, not in links or labels, and in text fields", () => {
	document.body.innerHTML = `
		<table><tbody><tr><td data-find="point">Preis<textarea></textarea></td><td>Preis</td></tr></tbody></table>
		<div data-find="summary"><h3 data-nofind>Preis</h3><p>Der <b>Pre</b>is</p><button>Preis</button></div>
		<div data-find="transcript"><p data-at="0"><a>Preis</a> Wir reden</p><p data-at="5.5">über den Preis</p></div>`;
	const field = document.querySelector("textarea") as HTMLTextAreaElement;
	field.value = "Der Preis: 5 Euro";
	const found = (q: string) =>
		collect(document.body, terms(q)).map((s) => [s.where, s.field ? "field" : s.range.toString(), s.at]);
	expect(found("preis")).toEqual([
		["point", "Preis", null],
		["answer", "field", null],
		["summary", "Preis", null],
		["transcript", "Preis", 5.5],
	]);
	expect(collect(document.body, terms('"reden über"')).map((s) => s.at)).toEqual([0]);
	expect(found("")).toEqual([]);
});
