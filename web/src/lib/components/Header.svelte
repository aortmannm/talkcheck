<script lang="ts">
	import { LANGS, languageName, t, ui } from "#lib/i18n/index.ts";
	import { page } from "$app/state";
	import ThemeSwitch from "./ThemeSwitch.svelte";

	const inHistory = $derived(page.url.pathname.startsWith("/history"));

	$effect(() => {
		document.documentElement.lang = ui.lang;
	});
</script>

<header class="page">
	<a class="brand" href="/" data-sveltekit-reload>talk<span>check</span></a>
	<span class="spacer"></span>
	{#if LANGS.length > 1}<button
		type="button"
		id="uiLang"
		class="nav lang"
		title={t.ui.label}
		aria-label={`${t.ui.label}: ${languageName(ui.next)}`}
		onclick={() => ui.set(ui.next)}>{ui.next.toUpperCase()}</button
	>{/if}
	<ThemeSwitch />
	{#if inHistory}
		<a class="nav on" href="/history">{t.nav.history}</a>
		<a class="nav" href="/" data-sveltekit-reload>{t.nav.newTalk}</a>
	{:else}
		<a class="nav" href="/history" title={t.nav.earlierTalks}>{t.nav.history}</a>
	{/if}
</header>

<style>
	header {
		display: flex;
		align-items: center;
		gap: var(--sp-1);
		padding-top: max(var(--sp-3), env(safe-area-inset-top));
		padding-bottom: var(--sp-3);
	}
	.brand {
		display: inline-flex;
		align-items: center;
		min-height: var(--tap);
		font-size: var(--fs-lg);
		font-weight: 700;
		letter-spacing: -0.2px;
		color: var(--fg);
		text-decoration: none;
	}
	.brand span {
		color: var(--accent);
	}
	.spacer {
		flex: 1;
	}
	/* the nav items (text links, language, theme) share one height and the control radius */
	.nav {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		min-height: var(--tap);
		min-width: var(--tap);
		color: var(--mut);
		text-decoration: none;
		padding: 0 var(--sp-3);
		border-radius: var(--radius-ctl);
		white-space: nowrap;
	}
	.lang {
		border: 0;
		background: transparent;
		font: inherit;
		font-size: var(--fs-sm);
		font-weight: 600;
		padding: 0;
		cursor: pointer;
	}
	.nav:hover,
	.nav.on {
		color: var(--fg);
		background: var(--card2);
	}
	header :global(button.icon) {
		border-radius: var(--radius-ctl);
	}
	/* small phones: "History" is where you are anyway; keeps "+ New talk" on the line */
	@media (max-width: 479px) {
		.brand {
			font-size: 18px;
		}
		.nav {
			padding: 0 var(--sp-2);
		}
		.nav.on {
			display: none;
		}
	}
</style>
