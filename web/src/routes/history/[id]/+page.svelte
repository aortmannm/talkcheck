<script lang="ts">
	import { api } from "#lib/api/client.ts";
	import type { Report } from "#lib/api/types.gen.ts";
	import FindBar from "#lib/components/history/FindBar.svelte";
	import NameField from "#lib/components/history/NameField.svelte";
	import PointsTable from "#lib/components/PointsTable.svelte";
	import SummaryBox from "#lib/components/SummaryBox.svelte";
	import { fmt, when } from "#lib/core/format.ts";
	import { download } from "#lib/core/wav.ts";
	import { errorText, t } from "#lib/i18n/index.ts";
	import { answers } from "#lib/state/answers.svelte.ts";
	import { history } from "#lib/state/history.svelte.ts";
	import { goto } from "$app/navigation";
	import { page } from "$app/state";

	const id = $derived(page.params.id ?? "");
	let report = $state<Report | null>(null);
	let error = $state("");
	let player = $state<HTMLAudioElement | null>(null);
	let body = $state<HTMLElement | null>(null);
	// ?hit=transcript&at=95: the match that was clicked in the list
	const target = $derived.by(() => {
		const where = page.url.searchParams.get("hit");
		const at = page.url.searchParams.get("at");
		return where ? { where, at: at === null ? null : Number(at) } : null;
	});

	async function load(sid: string) {
		report = null;
		error = "";
		try {
			report = await api.session(sid);
		} catch (e) {
			error = errorText(e);
		}
	}
	$effect(() => {
		load(id);
	});

	function seek(at: number) {
		if (!player) return;
		player.currentTime = at;
		player.play();
	}

	/** Play starts at the match, unless something is already playing. */
	function cue(at: number | null) {
		if (player?.paused && at !== null) player.currentTime = at;
	}

	function clearSearch() {
		history.q = "";
		goto(history.href(id), { replace: true, reset: false });
	}

	async function deleteAudio() {
		if (!confirm(t.history.confirmDeleteAudio)) return;
		await api.keep(id, false);
		history.changed();
		await load(id);
	}

	function downloadJson() {
		if (report) download(new Blob([JSON.stringify(report, null, 1)], { type: "application/json" }), `talkcheck_${id}.json`);
	}

	async function remove() {
		if (!confirm(t.history.confirmDelete)) return;
		await api.remove(id);
		history.changed();
		goto("/history");
	}
</script>

<svelte:head><title>talkcheck · {report?.name || when(report?.started)}</title></svelte:head>

<div id="detail">
	<div class="back"><a href={history.href(null)}>{t.history.all}</a></div>
	{#if error}
		<h2 id="title">⚠ {error}</h2>
	{:else if report}
		<NameField {report} />
		<h2 id="title" class:named={report.name}>{when(report.started)} · {fmt(report.audio_s)}</h2>
		{#if body}<FindBar root={body} q={history.q} {target} onstop={cue} onclear={clearSearch} />{/if}
		<div bind:this={body}>
		{#if report.has_audio}
			<audio id="player" bind:this={player} controls preload="metadata" src={api.audioUrl(id)}></audio>
			<div class="row"><button type="button" id="delAudio" onclick={deleteAudio}>{t.history.deleteAudio}</button></div>
		{:else}
			<p class="mut">{t.history.noAudio}</p>
		{/if}
		<div class="card">
			<PointsTable {report} onanswer={(key, text) => report && answers.set(report, key, text)} />
			{#if answers.error}<p class="mut" role="alert">{t.points.answerFailed({ why: answers.error })}</p>{/if}
		</div>
		{#key id}<SummaryBox sessionId={id} />{/key}
		<div class="card">
			<h2>{t.history.transcript}</h2>
			<div id="transcript" data-find="transcript">
				{#each report.segments as s, i (i)}
					<p data-at={s.start}><a href="#t{s.start}" data-t={s.start} onclick={(e) => {
							e.preventDefault();
							seek(s.start);
						}}>{fmt(s.start)}</a>{s.text}</p>
				{:else}
					<p class="mut" data-nofind>{t.history.nothingTranscribed}</p>
				{/each}
			</div>
		</div>
		</div>
		<div class="row actions">
			<button type="button" id="dlJson" onclick={downloadJson}>{t.history.downloadJson}</button>
			<button type="button" class="danger" id="del" onclick={remove}>{t.history.delete}</button>
		</div>
	{/if}
</div>

<style>
	#title {
		margin: 0 0 var(--sp-3);
		line-height: var(--tap);
	}
	#title.named {
		font-size: var(--fs-sm);
		font-weight: 400;
		line-height: 1.45;
		color: var(--mut);
	}
	.back a {
		display: inline-flex;
		align-items: center;
		min-height: var(--tap);
	}
	audio {
		display: block;
		width: 100%;
		margin: 0 0 var(--sp-3);
	}
	#transcript p {
		margin: 4px 0;
	}
	#transcript a {
		color: var(--later);
		margin-right: 8px;
		font-variant-numeric: tabular-nums;
		text-decoration: none;
	}
	.actions {
		margin-top: var(--sp-5);
	}
	@media (min-width: 640px) {
		.back {
			display: none;
		}
	}
</style>
