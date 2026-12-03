<script lang="ts">
	// The bar at the bottom: status light and the one main action. Fixed, thumb-reachable,
	// above the phone's home indicator (safe-area inset).
	import type { TalkView } from "#lib/core/talk.ts";
	import { t } from "#lib/i18n/index.ts";
	import { type Light, serverStatus } from "#lib/state/server-status.svelte.ts";

	let { view, onstart, onstop }: { view: TalkView | null; onstart: () => void; onstop: () => void } = $props();

	const bar = $derived.by((): [Light, string] => {
		if (!view) return [serverStatus.light, serverStatus.text];
		if (view.offline) return ["bad", t.bar.offline];
		switch (view.phase) {
			case "done":
				return ["ok", t.bar.done];
			case "lost":
				return ["bad", t.bar.lost];
			case "unreachable":
				return ["bad", t.bar.serverUnreachable];
			case "connecting":
				return ["", t.bar.connecting];
			case "stopping":
				return view.mode === "upload" && view.ready ? ["ok", t.bar.evaluating] : ["", t.bar.finishing];
			default:
				if (!view.ready) return ["", t.bar.connecting];
				return ["ok", view.mode === "upload" ? t.bar.evaluating : t.bar.recording];
		}
	});
	const running = $derived(view && (view.phase === "connecting" || view.phase === "live" || view.phase === "stopping"));
</script>

<div class="actionbar">
	<div class="inner page">
		<span class="status"
			><span class="dot {bar[0] || 'pulse'}" id="barDot"></span><span id="barText">{bar[1]}</span></span
		>
		{#if !view}
			<button type="button" class="primary" id="start" onclick={onstart}>{t.bar.start}</button>
		{:else if running}
			<button type="button" class="stop" id="stop" disabled={view.phase === "stopping"} onclick={onstop}
				>{t.bar.stop}</button
			>
		{:else}
			<button type="button" class="primary" id="again" onclick={() => (location.href = "/")}>{t.bar.again}</button>
		{/if}
	</div>
</div>

<style>
	.actionbar {
		position: fixed;
		left: 0;
		right: 0;
		bottom: 0;
		background: color-mix(in srgb, var(--bg) 88%, transparent);
		backdrop-filter: blur(8px);
		-webkit-backdrop-filter: blur(8px);
		border-top: 1px solid var(--line);
		padding: 10px 0 calc(10px + env(safe-area-inset-bottom));
		z-index: 10;
	}
	.inner {
		display: flex;
		align-items: center;
		gap: 12px;
	}
	.status {
		flex: 1;
		min-width: 0;
		display: inline-flex;
		align-items: center;
		gap: 8px;
		font-size: var(--fs-sm);
		color: var(--mut);
	}
	.dot {
		width: 10px;
		height: 10px;
		border-radius: 50%;
		background: var(--none);
		flex: none;
	}
	.dot.ok {
		background: var(--done);
	}
	.dot.warn {
		background: var(--ment);
	}
	.dot.bad {
		background: var(--bad);
	}
	.dot.pulse {
		animation: pulse 1.4s infinite;
	}
	@keyframes pulse {
		50% {
			opacity: 0.35;
		}
	}
	button {
		min-height: 52px;
		font-size: 18px;
		padding: 0 28px;
		border-radius: var(--radius);
	}
</style>
