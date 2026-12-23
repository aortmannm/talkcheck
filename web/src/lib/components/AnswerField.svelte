<script lang="ts">
	// The answer to a point: plain small text until you click into it, then a field that grows.
	import { autoGrow } from "#lib/core/grow.ts";
	import { t } from "#lib/i18n/index.ts";

	let {
		point,
		value,
		onchange,
		onleave,
		focus = false,
	}: {
		point: string;
		value: string;
		onchange: (text: string) => void;
		onleave?: () => void;
		/** Put the cursor here when the field appears. */
		focus?: boolean;
	} = $props();

	const start = (el: HTMLTextAreaElement) => {
		if (focus) el.focus();
	};
</script>

<textarea
	class="answer"
	rows="1"
	maxlength="5000"
	aria-label={t.points.answerTo({ point })}
	placeholder={t.points.answerPlaceholder}
	{value}
	oninput={(e) => onchange(e.currentTarget.value)}
	onblur={() => onleave?.()}
	onkeydown={(e) => {
		if (e.key === "Escape") e.currentTarget.blur();
	}}
	{@attach autoGrow}
	{@attach start}
></textarea>

<style>
	.answer {
		display: block;
		width: 100%;
		min-height: 0;
		padding: 5px 8px;
		font-size: 16px; /* iOS zooms into smaller fields */
		line-height: 1.35;
		resize: none;
		overflow: hidden;
		overflow-wrap: anywhere;
		border-radius: var(--radius-in);
	}
	.answer:not(:focus) {
		background: transparent;
		border-color: transparent;
	}
	.answer:not(:focus):hover {
		border-color: var(--line);
	}
</style>
