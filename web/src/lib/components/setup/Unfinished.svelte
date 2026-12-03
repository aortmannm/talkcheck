<script lang="ts">
	// Recordings from an earlier visit that never reached the server completely
	// (tab closed or crashed mid-talk). They live in IndexedDB until evaluated or discarded.
	import { onMount } from "svelte";
	import { audioStore, type RecMeta } from "#lib/core/audio-store.ts";
	import { fmt } from "#lib/core/format.ts";
	import { download, wavBlob } from "#lib/core/wav.ts";
	import { t, ui } from "#lib/i18n/index.ts";
	import { talk } from "#lib/state/talk.svelte.ts";

	let recs = $state<{ meta: RecMeta; chunks: ArrayBuffer[]; secs: number }[]>([]);

	onMount(async () => {
		const found = [];
		for (const meta of (await audioStore.recs()) ?? []) {
			const chunks = (await audioStore.chunks(meta.key)) ?? [];
			const secs = chunks.reduce((a, c) => a + c.byteLength, 0) / 32000;
			if (secs < 1) audioStore.drop(meta.key);
			else found.push({ meta, chunks, secs });
		}
		recs = found;
	});

	function evaluate(i: number) {
		const r = recs[i];
		if (!r) return;
		audioStore.drop(r.meta.key);
		recs = [];
		talk.upload(r.meta.cfg, r.chunks);
	}

	function discard(i: number) {
		const r = recs[i];
		if (!r || !confirm(t.setup.confirmDiscardLocal)) return;
		audioStore.drop(r.meta.key);
		recs = recs.filter((_, j) => j !== i);
	}
</script>

<div id="unfinished">
	{#each recs as r, i (r.meta.key)}
		<div class="banner">
			{t.setup.unfinished({ at: new Date(r.meta.at).toLocaleString(ui.lang), len: fmt(r.secs) })}
			<div class="row">
				<button type="button" class="primary" onclick={() => evaluate(i)}>{t.setup.evaluateNow}</button>
				<button type="button" onclick={() => download(wavBlob(r.chunks), `talkcheck_${r.meta.key}.wav`)}
					>{t.setup.downloadWav}</button
				>
				<button type="button" class="danger" onclick={() => discard(i)}>{t.setup.discard}</button>
			</div>
		</div>
	{/each}
</div>
