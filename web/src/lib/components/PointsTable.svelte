<script lang="ts">
	import type { Report } from "#lib/api/types.gen.ts";
	// The result per point; with `onanswer` the answers can be typed and changed here.
	import AnswerField from "#lib/components/AnswerField.svelte";
	import { fmt, MARK } from "#lib/core/format.ts";
	import { t } from "#lib/i18n/index.ts";

	let { report, onanswer }: { report: Report; onanswer?: (key: string, text: string) => void } = $props();
</script>

<table data-testid="points-table">
	<thead><tr><th></th><th>{t.points.point}</th><th>{t.points.result}</th></tr></thead>
	<tbody>
		{#each report.bullets as bullet, i (i)}
			{@const v = report.status[`b${i}`]}
			{@const answer = report.answers?.[`b${i}`] ?? ""}
			{#if v}
				<tr class={v.status}>
					<td>{MARK[v.status]}</td>
					<td data-find="point">
						{bullet}
						{#if onanswer}
							<div class="field"><AnswerField point={bullet} value={answer} onchange={(text) => onanswer(`b${i}`, text)} /></div>
						{:else if answer}<div class="typed">{answer}</div>{/if}
					</td>
					<td>
						{t.status[v.status]}{v.at != null ? t.points.at({ time: fmt(v.at) }) : ""}{v.lag != null ? t.points.lag({ s: v.lag }) : ""}{v.manual
							? t.points.byHand
							: ""}
						{#if v.quote}<br /><i>{v.quote}</i>{/if}
					</td>
				</tr>
			{/if}
		{/each}
	</tbody>
</table>

<style>
	/* a long point or quote wraps (also one long word) instead of widening the table */
	td {
		overflow-wrap: anywhere;
	}
	.field {
		margin: 2px 0 0 -9px; /* the text inside the field lines up with the point */
	}
	.typed {
		margin-top: var(--sp-1);
		font-size: var(--fs-md);
		white-space: pre-wrap;
	}
</style>
