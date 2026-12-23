<script lang="ts">
	// The automatic summary: progress while the server writes it, with cancel and regenerate.
	import { api } from "#lib/api/client.ts";
	import type { SummaryStatus } from "#lib/api/types.gen.ts";
	import { md } from "#lib/core/format.ts";
	import { errorText, stepText, t } from "#lib/i18n/index.ts";

	let { sessionId }: { sessionId: string } = $props();

	let s = $state<SummaryStatus | null>(null);
	let timer: ReturnType<typeof setTimeout> | undefined;
	let alive = true;

	async function poll() {
		clearTimeout(timer);
		if (!alive) return;
		try {
			s = await api.summary(sessionId);
		} catch {
			timer = setTimeout(poll, 3000);
			return;
		}
		if (s.state === "running" || s.state === "pending") timer = setTimeout(poll, 1000);
	}

	async function act(action: "start" | "cancel") {
		try {
			await (action === "start" ? api.summaryStart(sessionId) : api.summaryCancel(sessionId));
		} catch (e) {
			alert(errorText(e));
		}
		poll();
	}

	$effect(() => {
		alive = true;
		sessionId;
		poll();
		return () => {
			alive = false;
			clearTimeout(timer);
		};
	});

	const running = $derived(s?.state === "running" || s?.state === "pending");
	// the model usually brings its own headings
	const ownHeadings = $derived(s?.state === "done" && /^\s*#/.test(s.summary || ""));
</script>

{#if s}
	<div class="card summary" id="summary" data-testid="summary" data-find={s.state === "done" ? "summary" : undefined}>
		{#if !ownHeadings}<h3 data-nofind>{t.summary.title}</h3>{/if}
		{#if running}
			<p class="mut">⏳ {stepText(s.step, s.part, s.parts)}{s.partial ? t.summary.chars({ count: s.partial.length }) : ""}</p>
			{#if s.partial}<div class="partial">{s.partial}</div>{/if}
		{:else if s.state === "done"}
			<!-- md() escapes everything first -->
			<!-- eslint-disable-next-line svelte/no-at-html-tags -->
			{@html md(s.summary || "")}
		{:else if s.state === "cancelled"}
			<p class="mut">{t.summary.cancelled}</p>
		{:else if s.state === "error"}
			<p class="mut">{t.summary.failed({ why: s.summary || "" })}</p>
		{:else}
			<p class="mut">{t.summary.none}</p>
		{/if}
		<div class="row">
			{#if running}
				<button type="button" onclick={() => act("cancel")}>{t.summary.cancel}</button>
			{:else if s.state === "done"}
				<button type="button" onclick={() => act("start")}>{t.summary.again}</button>
			{:else if s.state === "cancelled"}
				<button type="button" onclick={() => act("start")}>{t.summary.write}</button>
			{:else if s.state === "error"}
				<button type="button" onclick={() => act("start")}>{t.summary.retry}</button>
			{/if}
		</div>
	</div>
{/if}

<style>
	.summary :global(h3) {
		font-size: var(--fs-md);
		margin: var(--sp-4) 0 var(--sp-1);
	}
	.summary > :global(:first-child) {
		margin-top: 0;
	}
	.summary > :global(:last-child) {
		margin-bottom: 0;
	}
	.partial {
		white-space: pre-wrap;
		color: var(--mut);
		font-size: 14px;
		max-height: 240px;
		overflow: auto;
	}
</style>
