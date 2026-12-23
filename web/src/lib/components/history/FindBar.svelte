<script lang="ts">
	// How often the search occurs in the open session, with buttons to go through the matches.
	import { untrack } from "svelte";
	import { collect, paint, type Stop, scrollTo } from "#lib/core/find.ts";
	import { terms } from "#lib/core/search.ts";
	import { t } from "#lib/i18n/index.ts";

	let {
		root,
		q,
		target,
		onstop,
		onclear,
	}: {
		root: HTMLElement;
		q: string;
		/** The match to open with, from the list. */
		target: { where: string; at: number | null } | null;
		onstop: (at: number | null) => void;
		onclear: () => void;
	} = $props();

	let stops = $state.raw<Stop[]>([]);
	let current = $state(-1);
	let follow = false; // keep the match on screen while content above it still loads, until the reader moves
	const words = $derived(terms(q));

	function show(i: number) {
		const stop = stops[i];
		if (!stop) return;
		current = i;
		follow = true;
		paint(root, stops, stop);
		scrollTo(stop);
		onstop(stop.at);
	}

	const step = (by: number) =>
		show(current < 0 ? (by > 0 ? 0 : stops.length - 1) : (current + by + stops.length) % stops.length);

	$effect(() => {
		const list = words;
		const el = root;
		let wanted = target;
		let timer: ReturnType<typeof setTimeout> | undefined;

		function scan(first = false) {
			// the summary arrives later and an answer may be typed: stay on the same match
			const was = first ? undefined : stops[current];
			const next = collect(el, list);
			stops = next;
			current = was
				? next.findIndex((s) => s.field === was.field && s.range.compareBoundaryPoints(Range.START_TO_START, was.range) === 0)
				: -1;
			paint(el, next, next[current]);
			const now = next[current];
			if (now && follow) scrollTo(now);
			if (wanted && current < 0) {
				const { where, at: time } = wanted;
				const i = next.findIndex((s) => s.where === where && (time === null || s.at === time));
				if (i >= 0) {
					wanted = null;
					show(i);
				}
			} else if (current >= 0) wanted = null;
		}
		const later = () => {
			clearTimeout(timer);
			timer = setTimeout(scan, 100);
		};
		untrack(() => scan(true));
		const watch = new MutationObserver(later);
		watch.observe(el, { childList: true, subtree: true, characterData: true });
		el.addEventListener("input", later);
		const moved = () => {
			follow = false;
		};
		const moves = ["wheel", "touchmove", "keydown", "pointerdown"];
		for (const m of moves) window.addEventListener(m, moved, { passive: true, capture: true });
		return () => {
			clearTimeout(timer);
			watch.disconnect();
			el.removeEventListener("input", later);
			for (const m of moves) window.removeEventListener(m, moved, { capture: true });
			paint(el, [], undefined);
		};
	});
</script>

{#if words.length}
	<search class="find" data-testid="find">
		<span class="count" aria-live="polite">
			{current < 0 ? t.history.matches({ count: stops.length }) : t.history.matchOf({ n: current + 1, total: stops.length })}
		</span>
		<button type="button" class="ghost icon" id="findPrev" disabled={!stops.length} aria-label={t.history.prevMatch} title={t.history.prevMatch} onclick={() => step(-1)}>↑</button>
		<button type="button" class="ghost icon" id="findNext" disabled={!stops.length} aria-label={t.history.nextMatch} title={t.history.nextMatch} onclick={() => step(1)}>↓</button>
		<button type="button" class="ghost icon" id="findClear" aria-label={t.history.clearSearch} title={t.history.clearSearch} onclick={onclear}>✕</button>
	</search>
{/if}

<style>
	/* stays in reach while going through a long transcript */
	.find {
		position: sticky;
		top: var(--sp-2);
		z-index: 2;
		display: flex;
		align-items: center;
		background: var(--card);
		border: 1px solid var(--line);
		border-radius: var(--radius-ctl);
		box-shadow: var(--shadow);
		padding-left: var(--card-pad);
		margin: 0 0 var(--sp-3);
	}
	.count {
		flex: 1;
		font-size: var(--fs-sm);
		font-variant-numeric: tabular-nums;
	}
</style>
