import { describe, expect, it } from "vitest";
import { cleanLists, cleanTarget, defaultListName, exportLists, parseLists, sameAsSaved, timerLevel } from "./lists";

describe("point lists as files", () => {
	it("round-trips an export", () => {
		const lists = [
			{ name: "Demo", points: ["A: one", "B: two"], target_min: 10 },
			{ name: "Other", points: ["C"], target_min: null },
		];
		expect(parseLists(exportLists(lists))).toEqual(lists);
	});

	it("reads plain text, one point per line, named after the file", () => {
		expect(parseLists("- Kosten: 5 Tage\n\n2. Risiko\r\n• Nächster Schritt\n", "Quartal.txt")).toEqual([
			{ name: "Quartal", points: ["Kosten: 5 Tage", "Risiko", "Nächster Schritt"], target_min: null },
		]);
	});

	it("accepts a bare array or a single list, and drops what is unusable", () => {
		expect(
			parseLists('[{"name":"A","points":["x"," ", 3]},{"name":"","points":["y"]},{"name":"B","points":[]}]'),
		).toEqual([{ name: "A", points: ["x"], target_min: null }]);
		expect(parseLists('{"name":"One","points":["p"],"target_min":"7,5"}')).toEqual([
			{ name: "One", points: ["p"], target_min: 7.5 },
		]);
	});

	it("says why a file is useless", () => {
		expect(() => parseLists("{nope")).toThrow("invalid_json");
		expect(() => parseLists('{"lists":[]}')).toThrow("no_lists");
		expect(() => parseLists("\n \n")).toThrow("no_points");
	});

	it("exports only the list's own fields, not the server's id", () => {
		const text = exportLists([{ id: "a1", updated: "x", name: "N", points: ["p"], target_min: 5 } as never]);
		expect(JSON.parse(text).lists).toEqual([{ name: "N", points: ["p"], target_min: 5 }]);
	});

	it("cleans lists from old browser storage and drops broken ones", () => {
		expect(cleanLists([{ name: " A ", points: [" x  y ", ""] }, { name: "", points: ["p"] }, 3, null])).toEqual([
			{ name: "A", points: ["x y"], target_min: null },
		]);
		expect(cleanLists("nope")).toEqual([]);
	});
});

describe("timer", () => {
	it("is amber from 80 % and red over the target", () => {
		expect(timerLevel(100, null)).toBe("none");
		expect(timerLevel(7 * 60, 10)).toBe("ok");
		expect(timerLevel(8 * 60, 10)).toBe("warn");
		expect(timerLevel(10 * 60, 10)).toBe("warn");
		expect(timerLevel(10 * 60 + 1, 10)).toBe("over");
	});

	it("cleans a typed target", () => {
		expect(cleanTarget("12")).toBe(12);
		expect(cleanTarget("2,25")).toBe(2.3);
		expect(cleanTarget("")).toBeNull();
		expect(cleanTarget(-3)).toBeNull();
		expect(cleanTarget(9999)).toBe(600);
	});
});

describe("the active saved list", () => {
	it("offers the loaded or last saved list's name, else the start of the first point", () => {
		expect(defaultListName({ name: "Quartal" }, ["Kosten: 5 Tage", "Risiko"])).toBe("Quartal");
		expect(defaultListName(undefined, ["Kosten: 5 Tage", "Risiko"])).toBe("Kosten");
		expect(defaultListName(null, [`${"a".repeat(40)}, b`])).toBe("a".repeat(30));
		expect(defaultListName(null, [])).toBe("");
	});

	it("knows when there is nothing to update", () => {
		const saved = { name: "Q", points: ["a b", "c"], target_min: 10 };
		expect(sameAsSaved(saved, ["a  b ", "", "c"], 10)).toBe(true); // compared as the server keeps them
		expect(sameAsSaved(saved, ["a b", "c"], null)).toBe(false);
		expect(sameAsSaved(saved, ["c", "a b"], 10)).toBe(false);
		expect(sameAsSaved({ ...saved, target_min: null }, ["a b", "c"], undefined)).toBe(true);
	});
});
