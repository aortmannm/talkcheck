<script lang="ts">
	// The start screen. Phone: one column; from 1024 px: points left, settings right.
	import { onMount } from "svelte";
	import { decodeFile } from "#lib/core/capture.ts";
	import { lookup, t } from "#lib/i18n/index.ts";
	import { mic } from "#lib/state/mic.svelte.ts";
	import { settings } from "#lib/state/settings.svelte.ts";
	import { talk } from "#lib/state/talk.svelte.ts";
	import MicPicker from "./MicPicker.svelte";
	import PointEditor from "./PointEditor.svelte";
	import SavedLists from "./SavedLists.svelte";
	import Unfinished from "./Unfinished.svelte";

	const languages = ["de", "en", "auto"];
	const speeds = [1, 4, 20];
	let speed = $state(1);
	let file = $state<FileList | null>(null);

	onMount(() => mic.init());

	async function playFile() {
		const f = file?.[0];
		if (!f) {
			alert(t.setup.chooseFile);
			return;
		}
		if (!settings.bullets.length) {
			alert(t.setup.addOne);
			return;
		}
		let pcm: Float32Array;
		try {
			pcm = await decodeFile(f);
		} catch {
			alert(t.setup.cannotDecode);
			return;
		}
		mic.stop();
		await talk.startFile({ bullets: settings.bullets, language: settings.lang, keep_audio: true }, pcm, speed);
	}
</script>

<Unfinished />
<section id="setup" class="cols">
	<div class="card points">
		<h2>{t.setup.points}</h2>
		<PointEditor />
		<!-- eslint-disable-next-line svelte/no-at-html-tags -- a constant from i18n -->
		<p class="hint">{@html t.setup.hint}</p>
		<SavedLists />
	</div>

	<div class="side">
		<div class="card">
			<h2>{t.setup.langAndMic}</h2>
			<div class="field">
				<div class="seg" id="langSeg">
					{#each languages as l (l)}
						<button type="button" data-l={l} class={settings.lang === l ? "on" : ""} onclick={() => settings.setLang(l)}
							>{lookup(t.setup.languages, l) ?? l}</button
						>
					{/each}
				</div>
			</div>
			<div class="field">
				<MicPicker />
				<p class="hint" id="privacyNote">{t.setup.privacyNote}</p>
			</div>
			<div class="field">
				<label for="target">{t.setup.target}</label>
				<div class="target">
					<input
						type="number"
						id="target"
						min="1"
						max="600"
						step="1"
						inputmode="decimal"
						placeholder={t.setup.noTarget}
						value={settings.targetMin ?? ""}
						onchange={(e) => settings.setTarget(e.currentTarget.value)}
					/>
					<span class="mut">{t.setup.minutes}</span>
				</div>
			</div>
		</div>

		<details class="card" id="testBox">
			<summary>{t.setup.rehearse}</summary>
			<div class="row"><input type="file" id="file" accept="audio/*,video/*" bind:files={file} /></div>
			<div class="row">
				<div class="seg" id="speedSeg">
					{#each speeds as s (s)}
						<button type="button" data-s={s} class={speed === s ? "on" : ""} onclick={() => (speed = s)}
							>{lookup(t.setup.speeds, s) ?? `${s}×`}</button
						>
					{/each}
				</div>
				<button type="button" id="startFile" onclick={playFile}>{t.setup.play}</button>
			</div>
		</details>
		<p class="mut">{t.setup.keptNote}</p>
	</div>
</section>

<style>
	.hint {
		font-size: var(--fs-xs);
		color: var(--mut);
		margin: var(--sp-2) 2px 0;
	}
	.side > p {
		margin: 0 2px;
	}
	.hint :global(b) {
		color: var(--fg);
		font-weight: 600;
	}
	.field {
		display: flex;
		flex-direction: column;
		gap: 6px;
		margin-bottom: 14px;
	}
	.field:last-child {
		margin-bottom: 0;
	}
	.target {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.target input {
		width: 8em;
	}
</style>
