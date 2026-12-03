<script lang="ts">
	import type { Report } from "#lib/api/types.gen.ts";
	import { fmt, MARK } from "#lib/core/format.ts";
	import { t } from "#lib/i18n/index.ts";

	let { report }: { report: Report } = $props();
</script>

<table data-testid="points-table">
	<thead><tr><th></th><th>{t.points.point}</th><th>{t.points.result}</th></tr></thead>
	<tbody>
		{#each report.bullets as bullet, i (i)}
			{@const v = report.status[`b${i}`]}
			{#if v}
				<tr class={v.status}>
					<td>{MARK[v.status]}</td>
					<td>{bullet}</td>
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
</style>
