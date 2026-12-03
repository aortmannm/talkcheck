<script lang="ts">
	// Elapsed time of the talk; with a planned length amber from 80 %, red over it.
	import { fmt } from "#lib/core/format.ts";
	import { timerLevel } from "#lib/core/lists.ts";
	import { t } from "#lib/i18n/index.ts";

	let { elapsed_s, target_min }: { elapsed_s: number; target_min: number | null } = $props();

	const level = $derived(timerLevel(elapsed_s, target_min));
	const over = $derived(target_min ? elapsed_s - target_min * 60 : 0);
</script>

<div id="timer" class={level} role="timer" aria-label={t.live.timer}>
	<span class="el">{fmt(elapsed_s)}</span>{#if target_min}<span class="of">{t.live.timerOf({ target: fmt(target_min * 60) })}</span
		>{/if}{#if over > 0}<span class="over">{t.live.overBy({ by: fmt(over) })}</span>{/if}
</div>

<style>
	#timer {
		font-variant-numeric: tabular-nums;
		font-size: 20px;
		font-weight: 600;
		white-space: nowrap;
		padding: 2px 10px;
		border-radius: 999px;
		border: 1px solid var(--line);
		background: var(--card);
	}
	.of,
	.over {
		font-size: 14px;
		font-weight: 400;
		color: var(--mut);
		margin-left: 2px;
	}
	.over {
		margin-left: 8px;
	}
	#timer.warn {
		border-color: var(--ment);
		color: var(--ment);
	}
	#timer.over {
		border-color: var(--bad);
		background: var(--bad);
		color: #fff;
	}
	#timer.over .of,
	#timer.over .over {
		color: #fff;
	}
</style>
