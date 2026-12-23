<script lang="ts">
	// The session's name as its title: click to change, saved on Enter or when leaving the field.
	import { api } from "#lib/api/client.ts";
	import type { Report } from "#lib/api/types.gen.ts";
	import { errorText, t } from "#lib/i18n/index.ts";
	import { history } from "#lib/state/history.svelte.ts";

	let { report }: { report: Report } = $props();
	let error = $state("");

	async function save(el: HTMLInputElement) {
		const r = report; // another session may be open when the answer arrives
		try {
			r.name = (await api.rename(r.id, el.value)).name;
			error = "";
			history.changed();
		} catch (e) {
			error = errorText(e); // what was typed stays in the field
		}
	}
</script>

<input
	type="text"
	id="name"
	value={report.name}
	maxlength="100"
	autocomplete="off"
	enterkeyhint="done"
	aria-label={t.history.name}
	placeholder={t.history.namePlaceholder}
	onchange={(e) => save(e.currentTarget)}
	onkeydown={(e) => {
		if (e.key === "Enter") e.currentTarget.blur();
	}}
/>
{#if error}<p class="mut" role="alert">{t.history.nameFailed({ why: error })}</p>{/if}

<style>
	input {
		width: 100%;
		font-size: var(--fs-lg);
		font-weight: 600;
		text-overflow: ellipsis;
	}
	input:placeholder-shown {
		font-size: var(--fs-md);
		font-weight: 400;
	}
	input:not(:focus):not(:placeholder-shown) {
		background: transparent;
		border-color: transparent;
		padding-left: 0;
	}
	input:not(:focus):not(:placeholder-shown):hover {
		border-color: var(--line);
	}
</style>
