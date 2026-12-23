<script lang="ts">
	// After a talk: keep audio and text, text only, or nothing.
	import { api } from "#lib/api/client.ts";
	import type { Report } from "#lib/api/types.gen.ts";
	import { fmt } from "#lib/core/format.ts";
	import { errorText, t } from "#lib/i18n/index.ts";

	let {
		report,
		onchoice,
	}: { report: Report | null; onchoice: (note: string, discarded: boolean) => void } = $props();

	let dlg: HTMLDialogElement;
	let asked = "";
	let name = $state("");

	$effect(() => {
		if (report?.has_audio && asked !== report.id) {
			asked = report.id;
			name = "";
			dlg.showModal();
		}
	});

	async function choose(choice: "all" | "text" | "none") {
		if (!report) return;
		dlg.close();
		try {
			if (choice === "none") {
				await api.remove(report.id);
				onchoice("", true);
			} else {
				if (name.trim()) await api.rename(report.id, name);
				await api.keep(report.id, choice === "all");
				onchoice(choice === "all" ? t.live.storedWithAudio : t.live.storedWithoutAudio, false);
			}
		} catch (e) {
			alert(t.live.keepFailed({ why: errorText(e) }));
		}
	}
</script>

<dialog id="keepDlg" bind:this={dlg}>
	<h2>{t.live.keepTitle}</h2>
	<p id="keepText" class="mut">{report ? t.live.keepText({ len: fmt(report.audio_s) }) : ""}</p>
	<label for="keepName">{t.live.keepName}</label>
	<input
		type="text"
		id="keepName"
		bind:value={name}
		maxlength="100"
		autocomplete="off"
		enterkeyhint="done"
		placeholder={t.live.keepNameExample}
	/>
	<div class="row">
		<button type="button" class="primary" data-keep="all" onclick={() => choose("all")}>{t.live.keepAll}</button>
		<button type="button" data-keep="text" onclick={() => choose("text")}>{t.live.keepText_}</button>
		<button type="button" class="danger" data-keep="none" onclick={() => choose("none")}>{t.live.keepNone}</button>
	</div>
</dialog>

<style>
	label {
		display: block;
		font-size: var(--fs-sm);
		color: var(--mut);
		margin: 0 0 var(--sp-1);
	}
	input {
		width: 100%;
		font-size: 16px; /* iOS zooms into smaller fields */
		margin: 0 0 var(--sp-4);
	}
</style>
