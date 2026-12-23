<script lang="ts">
	import { api } from "#lib/api/client.ts";
	import type { SessionRow } from "#lib/api/types.gen.ts";
	import { esc, fmt, when } from "#lib/core/format.ts";
	import { errorText, t } from "#lib/i18n/index.ts";
	import { history } from "#lib/state/history.svelte.ts";

	let { current }: { current: string | null } = $props();

	let q = $state("");
	let rows = $state<SessionRow[] | null>(null);
	let search = $state(true);
	let error = $state("");
	let timer: ReturnType<typeof setTimeout> | undefined;

	async function load(query: string) {
		try {
			const data = await api.sessions(query);
			rows = data.sessions;
			search = data.search;
			error = "";
		} catch (e) {
			error = errorText(e);
		}
	}

	// reload when the query changes (debounced) and after a session was changed or deleted
	$effect(() => {
		const query = q;
		history.version;
		clearTimeout(timer);
		timer = setTimeout(() => load(query), query ? 250 : 0);
		return () => clearTimeout(timer);
	});

	/** FTS5 marks hits with [ ]; show them bold, everything else escaped. */
	const snippet = (s: string) => esc(s).replace(/\[/g, "<b>").replace(/\]/g, "</b>");
</script>

<input type="search" id="q" bind:value={q} placeholder={search ? t.history.search : t.history.noSearch} />

<div id="items">
	{#if error}
		<p class="mut">⚠ {error}</p>
	{:else if rows && !rows.length}
		<p class="mut">{q ? t.history.nothingFound : t.history.empty}</p>
	{:else if rows}
		{#each rows as s (s.id)}
			<a class="item" class:on={s.id === current} href="/history/{encodeURIComponent(s.id)}">
				<div class="top">
					<span class="name">{s.name || `${when(s.started)} · ${fmt(s.audio_s)}`}</span>
					<span class="score">{s.n_explained}/{s.n_points} ✅</span>
				</div>
				<div class="meta">
					{s.name ? `${when(s.started)} · ${fmt(s.audio_s)} · ` : ""}{s.mode}{s.language ? ` · ${s.language}` : ""}{s.has_audio ? ` · ${t.history.audio}` : ""}{s.summary_state ===
					"done"
						? ` · ${t.history.withSummary}`
						: ""}
				</div>
				{#if s.snippet}
					<!-- escaped in snippet() -->
					<div class="snip">{@html snippet(s.snippet)}</div>
				{/if}
			</a>
		{/each}
	{/if}
</div>

<style>
	#q {
		margin: 0 0 var(--sp-3);
	}
	.item {
		display: block;
		background: var(--card);
		border: 1px solid var(--line);
		border-radius: var(--radius);
		padding: var(--sp-3) var(--card-pad);
		margin: 0 0 var(--sp-3);
		color: var(--fg);
		text-decoration: none;
		box-shadow: var(--shadow);
	}
	.item:hover {
		border-color: var(--mut);
	}
	.item.on {
		border-color: var(--later);
	}
	.top {
		display: flex;
		justify-content: space-between;
		gap: 10px;
		font-weight: 600;
	}
	.name {
		min-width: 0;
		overflow-wrap: anywhere;
	}
	.score {
		color: var(--done);
		white-space: nowrap;
	}
	.meta,
	.snip {
		color: var(--mut);
		font-size: var(--fs-sm);
	}
	.snip {
		margin-top: 4px;
	}
</style>
