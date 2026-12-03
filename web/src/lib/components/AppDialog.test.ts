import { fireEvent, render, screen } from "@testing-library/svelte";
import { beforeAll, expect, it, vi } from "vitest";
import { ApiError } from "#lib/api/client.ts";
import AppDialog from "./AppDialog.svelte";

beforeAll(() => {
	// jsdom may lack the modal methods; the real browser is covered by the browser tests
	const proto = HTMLDialogElement.prototype;
	proto.showModal ??= function (this: HTMLDialogElement) {
		this.setAttribute("open", "");
	};
	proto.close ??= function (this: HTMLDialogElement) {
		this.removeAttribute("open");
		this.dispatchEvent(new Event("close"));
	};
});

const shown = () => vi.waitFor(() => expect(document.querySelector("dialog[open]")).toBeTruthy());
const ok = () => screen.getByRole("button", { name: /Save|Replace|Delete|Load/ }) as HTMLButtonElement;

it("asks for a name in the app, follows what is typed and submits it trimmed", async () => {
	const run = vi.fn();
	const { component } = render(AppDialog);
	const answer = component.open({
		title: "Save as list",
		input: { label: "Name", value: "Quartal" },
		hint: (v) => (v === "Taken" ? "exists already" : null),
		ok: (v) => (v === "Taken" ? "Replace" : "Save"),
		run,
	});
	await shown();
	const field = screen.getByLabelText("Name") as HTMLInputElement;
	expect(field.value).toBe("Quartal");
	expect(document.activeElement).toBe(field);
	await fireEvent.input(field, { target: { value: "Taken" } });
	expect(screen.getByText("exists already")).toBeTruthy();
	expect(ok().textContent).toBe("Replace");
	await fireEvent.input(field, { target: { value: "  " } });
	expect(ok().disabled).toBe(true); // no empty names
	await fireEvent.input(field, { target: { value: "  Neu  " } });
	await fireEvent.submit(field.form as HTMLFormElement); // Enter in the field
	expect(await answer).toBe(true);
	expect(run).toHaveBeenCalledWith("Neu");
});

it("keeps the dialog open with the error when saving fails, and cancels", async () => {
	const { component } = render(AppDialog);
	const answer = component.open({
		title: "Save",
		input: { label: "Name", value: "A" },
		ok: "Save",
		run: () => {
			throw new ApiError("exists", 409, "list_exists");
		},
	});
	await shown();
	await fireEvent.click(ok());
	expect((await screen.findByRole("alert")).textContent).toContain("A list with this name exists already.");
	expect((document.querySelector("dialog") as HTMLDialogElement).open).toBe(true);
	await fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
	expect(await answer).toBe(false);
	expect((document.querySelector("dialog") as HTMLDialogElement).open).toBe(false);
});

it("confirms without a field, with a red button for deleting", async () => {
	const run = vi.fn();
	const { component } = render(AppDialog);
	const answer = component.open({ title: "Delete the list “A”?", ok: "Delete", danger: true, run });
	await shown();
	expect(screen.queryByRole("textbox")).toBeNull();
	expect(ok().className).toContain("danger");
	await fireEvent.click(ok());
	expect(await answer).toBe(true);
	expect(run).toHaveBeenCalledOnce();
});
