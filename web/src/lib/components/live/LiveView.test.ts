import { fireEvent, render } from "@testing-library/svelte";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { initialView, type TalkView } from "#lib/core/talk.ts";
import LiveView from "./LiveView.svelte";

// The transcript box during a talk (#20): it stays the way the speaker left it, newest text on top.

const cfg = { bullets: ["Problem", "Lösung"], language: "de" };

function viewWith(n: number): TalkView {
	const v = initialView(cfg);
	v.phase = "live";
	v.segments = Array.from({ length: n }, (_, i) => ({ start: i * 5, end: i * 5 + 5, text: `Satz ${i + 1}` }));
	v.timing = { stt_s: 1.2, chunk_s: 5, backlog_s: 0, judge_s: 3 + n };
	return v;
}

beforeEach(() => {
	vi.spyOn(window, "scrollTo").mockImplementation(() => {}); // jsdom has none
	localStorage.clear();
});
afterEach(() => localStorage.clear());

it("stays open through every transcript update once the speaker opens it", async () => {
	const { container, rerender } = render(LiveView, { view: viewWith(1) });
	const box = container.querySelector("details.side") as HTMLDetailsElement;
	expect(box.open).toBe(false); // narrow screen: closed at first

	box.open = true;
	await fireEvent(box, new Event("toggle"));
	for (let n = 2; n <= 6; n++) {
		await rerender({ view: viewWith(n) });
		expect(box.open).toBe(true);
	}
	expect(localStorage.getItem("transcriptOpen")).toBe("true");
});

it("stays closed through updates once the speaker closes it, and remembers that", async () => {
	localStorage.setItem("transcriptOpen", "true");
	const { container, rerender } = render(LiveView, { view: viewWith(1) });
	const box = container.querySelector("details.side") as HTMLDetailsElement;
	expect(box.open).toBe(true); // remembered from before (another talk, a reload)

	box.open = false;
	await fireEvent(box, new Event("toggle"));
	for (let n = 2; n <= 4; n++) {
		await rerender({ view: viewWith(n) });
		expect(box.open).toBe(false);
	}
	expect(localStorage.getItem("transcriptOpen")).toBe("false");
});

it("shows the newest sentence first", async () => {
	const { container, rerender } = render(LiveView, { view: viewWith(3) });
	const lines = () => [...container.querySelectorAll("#transcript p")].map((p) => p.textContent);
	expect(lines()).toEqual(["[0:10] Satz 3", "[0:05] Satz 2", "[0:00] Satz 1"]);
	await rerender({ view: viewWith(4) });
	expect(lines()[0]).toBe("[0:15] Satz 4");
	expect(lines()).toHaveLength(4);
});
