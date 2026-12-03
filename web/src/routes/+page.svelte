<script lang="ts">
	// The start page: set up a talk, then the live checklist in the same place.
	import { onMount } from "svelte";
	import ActionBar from "#lib/components/ActionBar.svelte";
	import KeepDialog from "#lib/components/live/KeepDialog.svelte";
	import LiveView from "#lib/components/live/LiveView.svelte";
	import Setup from "#lib/components/setup/Setup.svelte";
	import { captureContext } from "#lib/core/capture.ts";
	import { t } from "#lib/i18n/index.ts";
	import { mic } from "#lib/state/mic.svelte.ts";
	import { serverStatus } from "#lib/state/server-status.svelte.ts";
	import { settings } from "#lib/state/settings.svelte.ts";
	import { talk } from "#lib/state/talk.svelte.ts";

	let note = $state("");
	let discarded = $state(false);

	onMount(() => {
		serverStatus.start();
		// for the browser tests
		Object.assign(window, {
			talkcheck: {
				get points() {
					return settings.points;
				},
				get rec() {
					return { id: talk.view?.sessionId ?? null, total: talk.talk?.total ?? 0 };
				},
				listMics: mic.list,
			},
		});
		return () => serverStatus.stop();
	});

	// leaving the setup: no more status polling or level meter
	$effect(() => {
		if (talk.view) serverStatus.stop();
	});

	async function start() {
		// first, while the click still counts: Firefox and Safari keep a later one suspended
		const ctx = captureContext();
		if (!settings.bullets.length) {
			ctx.close().catch(() => {});
			alert(t.setup.addOne);
			document.getElementById("addPoint")?.focus();
			return;
		}
		if (!mic.stream && !(await mic.start())) {
			ctx.close().catch(() => {});
			alert(mic.note);
			return;
		}
		const stream = mic.take();
		if (!stream) {
			ctx.close().catch(() => {});
			return;
		}
		await talk.startMic({ bullets: settings.bullets, language: settings.lang, keep_audio: true }, stream, ctx);
	}
</script>

<svelte:head><title>talkcheck</title></svelte:head>

<main class="page">
	{#if talk.view}
		<LiveView view={talk.view} {note} {discarded} />
	{:else}
		<Setup />
	{/if}
</main>

<KeepDialog
	report={talk.view?.report ?? null}
	onchoice={(n, d) => {
		note = n;
		discarded = d;
	}}
/>
<ActionBar view={talk.view} onstart={start} onstop={() => talk.stop()} />

<style>
	main {
		padding-top: var(--sp-1);
		padding-bottom: 120px; /* clear of the action bar */
	}
</style>
