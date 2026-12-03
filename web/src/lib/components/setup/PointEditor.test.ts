import { fireEvent, render } from "@testing-library/svelte";
import { beforeEach, expect, it } from "vitest";
import { settings } from "#lib/state/settings.svelte.ts";
import PointEditor from "./PointEditor.svelte";

// The add field: Enter and Tab (with text) add the point and keep the focus there for the next one.

beforeEach(() => {
	localStorage.clear();
	settings.setPoints([]);
});

function setup() {
	const { container } = render(PointEditor);
	const add = container.querySelector("#addPoint") as HTMLInputElement;
	add.focus();
	return { container, add };
}

async function type(add: HTMLInputElement, text: string) {
	add.value = text;
	await fireEvent.input(add);
}

it("Enter adds the point and stays in the add field", async () => {
	const { container, add } = setup();
	await type(add, "Problem");
	expect(await fireEvent.keyDown(add, { key: "Enter" })).toBe(false); // default prevented
	expect(settings.points).toEqual(["Problem"]);
	expect(add.value).toBe("");
	expect(document.activeElement).toBe(add);
	expect(container.querySelectorAll(".ptext")).toHaveLength(1);
});

it("Tab with text adds the point and stays in the add field", async () => {
	const { container, add } = setup();
	await type(add, "Problem");
	expect(await fireEvent.keyDown(add, { key: "Tab" })).toBe(false);
	await type(add, "Lösung");
	expect(await fireEvent.keyDown(add, { key: "Tab" })).toBe(false);
	expect(settings.points).toEqual(["Problem", "Lösung"]);
	expect(add.value).toBe("");
	expect(document.activeElement).toBe(add);
	expect(container.querySelectorAll(".ptext")).toHaveLength(2);
});

it("Tab on an empty field, Shift+Tab and IME composition keep the browser's default", async () => {
	const { add } = setup();
	expect(await fireEvent.keyDown(add, { key: "Tab" })).toBe(true);
	await type(add, "Problem");
	expect(await fireEvent.keyDown(add, { key: "Tab", shiftKey: true })).toBe(true);
	expect(await fireEvent.keyDown(add, { key: "Enter", isComposing: true })).toBe(true);
	expect(settings.points).toEqual([]);
});
