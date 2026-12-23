<script lang="ts">
	// A running or finished talk. Status and timer span the page; below them the checklist, and
	// from 640 px the transcript card beside it (tops aligned). Phone: one column.
	import { onMount } from "svelte";
	import PointsTable from "#lib/components/PointsTable.svelte";
	import SummaryBox from "#lib/components/SummaryBox.svelte";
	import { audioStore } from "#lib/core/audio-store.ts";
	import { fmt, MARK } from "#lib/core/format.ts";
	import { storage } from "#lib/core/storage.ts";
	import type { TalkView } from "#lib/core/talk.ts";
	import { download, wavBlob } from "#lib/core/wav.ts";
	import { lineText, offlineText, sttText, t, timingText } from "#lib/i18n/index.ts";
	import { answers } from "#lib/state/answers.svelte.ts";
	import { settings } from "#lib/state/settings.svelte.ts";
	import { talk } from "#lib/state/talk.svelte.ts";
	import LivePoints from "./LivePoints.svelte";
	import Timer from "./Timer.svelte";

	let { view, note = "", discarded = false }: { view: TalkView; note?: string; discarded?: boolean } = $props();

	const sttBusy = $derived(view.phase !== "done" && view.phase !== "lost" && view.stt.state !== "ready");
	const missed = $derived(
		view.report ? view.report.bullets.filter((_, i) => view.report?.status[`b${i}`]?.status !== "explained").length : 0,
	);
	const recording = $derived(!(view.phase === "stopping" || talk.talk?.stopping));

	// Open or closed is the speaker's choice and is remembered; only the first default depends
	// on the screen (open beside the points, closed on a phone). It must be a bound $state:
	// a plain `open={...}` is re-applied with every transcript update and closes the box (#20).
	const OPEN_KEY = "transcriptOpen";
	let open = $state(
		storage.get<boolean | null>(OPEN_KEY, null) ??
			(typeof matchMedia === "function" && matchMedia("(min-width: 640px)").matches),
	);
	// Newest first, so the speaker sees the latest sentence without scrolling.
	const newestFirst = $derived(view.segments.slice().reverse());

	// The box follows the newest line (on top) unless the speaker scrolled down to read older
	// ones: then new lines push in above without moving what they are reading. Done by hand,
	// because Safari has no scroll anchoring (and the box turns it off, so all browsers agree).
	let box: HTMLDivElement | undefined = $state();
	let before = { top: 0, height: 0 };
	$effect.pre(() => {
		void newestFirst.length;
		if (box) before = { top: box.scrollTop, height: box.scrollHeight };
	});
	$effect(() => {
		void newestFirst.length;
		if (!box) return;
		box.scrollTop = before.top > 8 ? before.top + box.scrollHeight - before.height : 0;
		measure();
	});
	// Older lines hidden below: the box fades out at the bottom, so it is plain that it scrolls
	// (overlay scrollbars on phones and some desktops are invisible until touched).
	let more = $state(false);
	function measure() {
		if (box) more = box.scrollTop + box.clientHeight < box.scrollHeight - 2;
	}

	onMount(() => scrollTo(0, 0));

	async function evaluateLost() {
		const tk = talk.talk;
		if (!tk) return;
		const chunks = await tk.audio(); // read the browser's copy before dropping it
		audioStore.drop(tk.key);
		talk.upload(tk.cfg, chunks);
	}
</script>

<section id="live">
	<div class="top">
		<div id="state">{discarded ? t.live.discarded : lineText(view.line) + note}</div>
		{#if view.mode !== "upload"}<Timer elapsed_s={view.recorded_s} target_min={settings.targetMin} />{/if}
	</div>

	{#if view.phase === "unreachable"}
		<div id="net" class="banner offline">
			{t.live.unreachable} <button type="button" id="netBack" onclick={() => location.reload()}>{t.live.back}</button>
		</div>
	{:else if view.phase === "lost"}
		<div id="net" class="banner offline">
			{t.live.lost({ len: fmt(view.recorded_s) })}
			<div class="row">
				<button type="button" id="lostUp" class="primary" onclick={evaluateLost}>{t.live.evaluateLost}</button>
				<button
					type="button"
					id="lostDl"
					onclick={async () => talk.talk && download(wavBlob(await talk.talk.audio()), `talkcheck_${talk.talk.key}.wav`)}
					>{t.setup.downloadWav}</button
				>
			</div>
		</div>
	{:else if view.offline}
		<div id="net" class="banner offline">
			{offlineText(recording, fmt(view.offline.buffered_s), view.offline.retry_in_s)}
		</div>
	{/if}

	{#if sttBusy}
		<div id="gpu" class="banner">
			{t.live.sttBusy({
				message: sttText(view.stt.state, view.stt.message),
				waiting: view.stt.backlog_s ? t.live.waiting({ len: fmt(view.stt.backlog_s) }) : "",
			})}
		</div>
	{/if}

	<div class="cols">
		<div class="main">
			<LivePoints
				{view}
				answerable={!discarded && view.phase !== "unreachable" && !(view.phase === "done" && !view.report)}
			/>
			{#if answers.error && view.report}<p class="mut" role="alert">{t.points.answerFailed({ why: answers.error })}</p>{/if}
			<div class="legend">
				{#each Object.entries(t.legend) as [k, label] (k)}
					<span>{MARK[k as keyof typeof MARK]} {label}</span>
				{/each}
			</div>

			{#if view.report}
				<div id="report">
					<h2>{missed ? t.live.missed({ count: missed }) : t.live.allCovered}</h2>
					<div class="card">
						<PointsTable report={view.report} />
						<div class="row open"><a href="/history/{encodeURIComponent(view.report.id)}">{t.live.openInHistory}</a></div>
					</div>
				</div>
				<div id="summary">
					{#if !discarded}<SummaryBox sessionId={view.report.id} />{/if}
				</div>
			{/if}
		</div>

		<details class="card side" bind:open ontoggle={(e) => {
				storage.set(OPEN_KEY, e.currentTarget.open);
				measure();
			}}>
			<summary>{t.live.transcriptAndTimings}</summary>
			<div id="timing" class="mut">
				{view.timing ? timingText(view.timing) : ""}
			</div>
			<div id="transcript" class:more bind:this={box} onscroll={measure}>
				{#each newestFirst as s, i (newestFirst.length - i)}
					<p>[{fmt(s.start)}] {s.text}</p>
				{/each}
			</div>
		</details>
	</div>
</section>

<style>
	#live {
		--pt-pad-l: 20px; /* where the text inside a point card starts; the legend lines up with it */
	}
	.top {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--sp-3);
		position: sticky;
		top: 0;
		z-index: 3;
		background: var(--bg);
		padding: var(--sp-1) 0 var(--sp-3);
	}
	#state {
		color: var(--mut);
		font-size: var(--fs-sm);
		min-height: 20px;
		min-width: 0;
	}
	.legend {
		display: flex;
		flex-wrap: wrap;
		gap: var(--sp-1) var(--sp-4);
		font-size: var(--fs-xs);
		color: var(--mut);
		padding: 0 var(--pt-pad-l);
		margin: var(--sp-2) 0 0;
	}
	#report .open {
		margin-bottom: 0;
	}
	.side {
		margin: var(--sp-5) 0 0;
	}
	#timing {
		margin-bottom: var(--sp-2);
	}
	/* Phone: a short box below the points, so the points stay on screen. A swipe that reaches
	   its end carries on to the page (no overscroll-behavior: contain), so it never traps. */
	#transcript {
		max-height: 200px;
		overflow-y: auto;
		overflow-anchor: none;
		scrollbar-width: thin;
		scrollbar-color: var(--mut) transparent;
		scrollbar-gutter: stable;
		font-size: var(--fs-sm);
		color: var(--mut);
	}
	#transcript.more {
		mask-image: linear-gradient(to bottom, #000 calc(100% - 40px), transparent);
	}
	#transcript p {
		margin: 0 0 6px;
		white-space: pre-wrap;
		overflow-wrap: anywhere;
	}
	@media (min-width: 640px) {
		.side {
			position: sticky;
			top: 64px; /* below the sticky status row */
			margin: 0;
		}
		#transcript {
			/* At most 500 px (a reading pane, not the page), and clear of the action bar; never under
			   200 px, so a phone held sideways still shows a few lines (its page scrolls a little) */
			max-height: max(200px, min(500px, calc(100dvh - 300px)));
			overscroll-behavior: contain; /* beside the points: the page need not move */
		}
	}
</style>
