<script lang="ts" module>
	export interface DialogOptions {
		title: string;
		/** A sentence under the title. */
		text?: string;
		/** A text field (a name), with its label and starting value. */
		input?: { label: string; value: string };
		/** A hint under the field for what is typed (e.g. "this replaces …"); null for none. */
		hint?: (value: string) => string | null;
		/** The main button's label, also by what is typed (e.g. "Replace" for a taken name). */
		ok: string | ((value: string) => string);
		/** The main button is red: it deletes or overwrites something. */
		danger?: boolean;
		/** Runs on OK. A thrown error is shown in the dialog, which then stays open. */
		run?: (value: string) => unknown;
	}
</script>

<script lang="ts">
	// An in-app dialog instead of the browser's prompt() and confirm(): it follows the theme and
	// the language, works with the keyboard (focus in the field, Enter = OK, Esc = cancel) and on
	// phones, and keeps an error in view instead of an alert. `open()` resolves true on OK.
	import { tick } from "svelte";
	import { errorText, t } from "#lib/i18n/index.ts";

	let dlg: HTMLDialogElement;
	let opts = $state<DialogOptions | null>(null);
	let value = $state("");
	let error = $state("");
	let busy = $state(false);
	let done: ((ok: boolean) => void) | null = null;

	const okLabel = $derived(opts ? (typeof opts.ok === "function" ? opts.ok(value) : opts.ok) : "");
	const hint = $derived(opts?.hint?.(value) ?? null);
	const empty = $derived(!!opts?.input && !value.trim());

	export async function open(o: DialogOptions): Promise<boolean> {
		finish(false); // a dialog still open is cancelled
		opts = o;
		value = o.input?.value ?? "";
		error = "";
		busy = false;
		await tick();
		dlg.showModal();
		const field = dlg.querySelector("input");
		field?.focus();
		field?.select();
		return new Promise((resolve) => {
			done = resolve;
		});
	}

	function finish(ok: boolean) {
		const d = done;
		done = null;
		if (dlg?.open) dlg.close();
		d?.(ok);
	}

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		if (!opts || busy || empty) return;
		busy = true;
		error = "";
		try {
			await opts.run?.(value.trim());
			finish(true);
		} catch (err) {
			error = errorText(err);
		} finally {
			busy = false;
		}
	}
</script>

<dialog
	class="app-dialog"
	bind:this={dlg}
	aria-labelledby="appDialogTitle"
	onclose={() => finish(false)}
	oncancel={(e) => {
		e.preventDefault();
		if (!busy) finish(false);
	}}
>
	{#if opts}
		<form onsubmit={submit} novalidate>
			<h2 id="appDialogTitle">{opts.title}</h2>
			{#if opts.text}<p class="mut text">{opts.text}</p>{/if}
			{#if opts.input}
				<label for="appDialogInput">{opts.input.label}</label>
				<input
					type="text"
					id="appDialogInput"
					bind:value
					maxlength="60"
					autocomplete="off"
					enterkeyhint="done"
					aria-describedby={hint ? "appDialogHint" : undefined}
				/>
				{#if hint}<p id="appDialogHint" class="hint">{hint}</p>{/if}
			{/if}
			{#if error}<p class="error" role="alert">⚠ {error}</p>{/if}
			<div class="row">
				<button type="submit" id="appDialogOk" class={opts.danger ? "danger" : "primary"} disabled={busy || empty}
					>{okLabel}</button
				>
				<button type="button" id="appDialogCancel" disabled={busy} onclick={() => finish(false)}>{t.ui.cancel}</button>
			</div>
		</form>
	{/if}
</dialog>

<style>
	h2 {
		margin-top: 0;
		overflow-wrap: anywhere;
	}
	.text {
		overflow-wrap: anywhere;
	}
	label {
		display: block;
		font-size: var(--fs-sm);
		color: var(--mut);
		margin: 0 0 var(--sp-1);
	}
	input {
		width: 100%;
		min-height: var(--tap);
		font-size: max(16px, var(--fs-md)); /* iOS zooms into smaller fields */
	}
	.hint {
		font-size: var(--fs-sm);
		color: var(--later);
		margin: var(--sp-2) 0 0;
		overflow-wrap: anywhere;
	}
	.error {
		color: var(--bad);
		margin: var(--sp-2) 0 0;
		overflow-wrap: anywhere;
	}
	.row {
		margin-top: var(--sp-4);
	}
</style>
