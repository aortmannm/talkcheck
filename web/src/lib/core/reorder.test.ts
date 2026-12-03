import { describe, expect, it } from "vitest";
import { dropIndex, edgeScroll, moveItem } from "./reorder";

describe("drag reorder", () => {
	const mids = [20, 70, 120, 170]; // four rows, 50 px apart

	it("stays in place near its own slot", () => {
		expect(dropIndex(mids, 1, 70)).toBe(1);
		expect(dropIndex(mids, 1, 90)).toBe(1);
		expect(dropIndex(mids, 1, 25)).toBe(1);
	});

	it("moves past a neighbour once the card's centre crosses its middle", () => {
		expect(dropIndex(mids, 1, 15)).toBe(0);
		expect(dropIndex(mids, 1, 125)).toBe(2);
		expect(dropIndex(mids, 0, 500)).toBe(3);
		expect(dropIndex(mids, 3, -40)).toBe(0);
	});

	it("moves items and ignores no-ops and bad indices", () => {
		const a = ["a", "b", "c", "d"];
		expect(moveItem(a, 3, 0)).toBe(true);
		expect(a).toEqual(["d", "a", "b", "c"]);
		expect(moveItem(a, 0, 2)).toBe(true);
		expect(a).toEqual(["a", "b", "d", "c"]);
		expect(moveItem(a, 1, 1)).toBe(false);
		expect(moveItem(a, 0, 4)).toBe(false);
		expect(moveItem(a, -1, 0)).toBe(false);
		expect(a).toEqual(["a", "b", "d", "c"]);
	});

	it("scrolls only near the viewport edges, faster closer to them", () => {
		expect(edgeScroll(300, 800)).toBe(0);
		expect(edgeScroll(30, 800)).toBeLessThan(0);
		expect(edgeScroll(0, 800)).toBe(-14);
		expect(edgeScroll(790, 800)).toBeGreaterThan(0);
		expect(edgeScroll(10, 800)).toBeLessThan(edgeScroll(50, 800));
	});
});
