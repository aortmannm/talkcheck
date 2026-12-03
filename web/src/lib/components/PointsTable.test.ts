import { render, screen } from "@testing-library/svelte";
import { expect, it } from "vitest";
import type { Report } from "#lib/api/types.gen.ts";
import PointsTable from "./PointsTable.svelte";

it("shows every point with its result, time, lag and quote, and escapes them", () => {
	const report = {
		bullets: ["Kosten <b>5 Tage</b>", "Risiko"],
		status: {
			b0: { status: "explained", quote: "fünf Personentage", at: 75, lag: 6.5 },
			b1: { status: "not_addressed", quote: "", at: null, lag: null },
		},
	} as unknown as Report;
	render(PointsTable, { report });
	expect(screen.getByText("Kosten <b>5 Tage</b>")).toBeTruthy();
	expect(screen.getByText(/covered at 1:15 \(tick 6.5s after the sentence\)/)).toBeTruthy();
	expect(screen.getByText("fünf Personentage").tagName).toBe("I");
	expect(screen.getByText("not covered")).toBeTruthy();
});
