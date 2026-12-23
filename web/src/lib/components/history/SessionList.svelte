<script lang="ts">
	import { untrack } from "svelte";
	import { api } from "#lib/api/client.ts";
	import type { SessionRow } from "#lib/api/types.gen.ts";
	import { fmt, when } from "#lib/core/format.ts";
	import { parts, terms } from "#lib/core/search.ts";
	import { errorText, t } from "#lib/i18n/index.ts";
	import { history } from "#lib/state/history.svelte.ts";
	import { goto } from "$app/navigation";
	import { page } from "$app/state";

	let { current }: { current: string | null } = $props();

	history.q = untrack(() => page.url.searchParams.get("q") ?? "");

	let rows = $state<SessionRow[] | null>(null);
	let words = $state<string[]>([]); // of the query the rows belong to
	let error = $state("");
	let latest = 0;

	async function load(query: string) {
		const mine = ++latest;
		try {
			const data = await api.sessions(query);
			if (mine !== latest) return; // a newer query is on its way
			rows = data.sessions;
			words = terms(query);
			error = "";
		} catch (e) {
			if (mine === latest) error = errorText(e);
		}
	}

	// reload when the query changes (debounced) and after a session was changed or deleted
	$effect(() => {
		const query = history.q;
		history.version;
		const timer = setTimeout(() => load(query), query ? 200 : 0);
		return () => clearTimeout(timer);
	});

	// the address keeps the query, for a reload and the back button
	let typing: ReturnType<typeof setTimeout> | undefined;
	function typed() {
		clearTimeout(typing);
		typing = setTimeout(() => {
			goto(history.href(page.params.id ?? null), { replace: true, reset: false });
		}, 400);
	}
	$effect(() => () => clearTimeout(typing));
</script>

{#snippet marked(text: string)}
	{#each parts(text, words) as p, k (k)}{#if p.hit}<mark>{p.text}</mark>{:else}{p.text}{/if}{/each}
{/snippet}

<input
	type="search"
	id="q"
	maxlength="200"
	bind:value={history.q}
	oninput={typed}
	aria-label={t.history.search}
	placeholder={t.history.search}
/>

<div id="items">
	{#if error}
		<p class="mut">⚠ {error}</p>
	{:else if rows && !rows.length}
		<p class="mut">{words.length ? t.history.nothingFound : t.history.empty}</p>
	{:else if rows}
		{#if words.length}<p class="mut found" role="status">{t.history.found({ count: rows.length })}</p>{/if}
		{#each rows as s (s.id)}
			<div class="item" class:on={s.id === current}>
				<a class="open" href={history.href(s.id)} onclick={() => clearTimeout(typing)}>
					<div class="top">
						<span class="name">{#if s.name}{@render marked(s.name)}{:else}{when(s.started)} · {fmt(s.audio_s)}{/if}</span>
						<span class="score">{s.n_explained}/{s.n_points} ✅</span>
					</div>
					<div class="meta">
						{s.name ? `${when(s.started)} · ${fmt(s.audio_s)} · ` : ""}{s.mode}{s.language ? ` · ${s.language}` : ""}{s.has_audio ? ` · ${t.history.audio}` : ""}{s.summary_state ===
						"done"
							? ` · ${t.history.withSummary}`
							: ""}
					</div>
				</a>
				{#each s.hits ?? [] as h, i (i)}
					<a class="hit" href={history.href(s.id, { where: h.where, at: h.at ?? null })} onclick={() => clearTimeout(typing)}>
						<span class="where">{h.where === "transcript" ? fmt(h.at) : t.history.where[h.where]}</span>
						{@render marked(h.text)}
					</a>
				{/each}
				{#if s.more_hits}<div class="more">{t.history.moreMatches({ count: s.more_hits })}</div>{/if}
			</div>
		{/each}
	{/if}
</div>

<style>
	#q {
		margin: 0 0 var(--sp-3);
	}
	.found {
		margin: 0 0 var(--sp-2);
	}
	.item {
		background: var(--card);
		border: 1px solid var(--line);
		border-radius: var(--radius);
		margin: 0 0 var(--sp-3);
		box-shadow: var(--shadow);
		overflow: hidden;
	}
	.open,
	.hit {
		display: block;
		color: var(--fg);
		text-decoration: none;
	}
	.open {
		padding: var(--sp-3) var(--card-pad);
	}
	/* one excerpt: opens the session at this match */
	.hit {
		border-top: 1px solid var(--line);
		padding: var(--sp-2) var(--card-pad);
		font-size: var(--fs-sm);
		overflow-wrap: anywhere;
	}
	.hit:hover {
		background: var(--card2);
	}
	.open:focus-visible,
	.hit:focus-visible {
		outline-offset: -2px;
	}
	.where {
		color: var(--later);
		font-variant-numeric: tabular-nums;
		margin-right: var(--sp-1);
	}
	.more {
		border-top: 1px solid var(--line);
		padding: var(--sp-2) var(--card-pad);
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
	.more {
		color: var(--mut);
		font-size: var(--fs-sm);
	}
</style>
