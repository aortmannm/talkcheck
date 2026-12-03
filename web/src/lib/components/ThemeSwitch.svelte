<script lang="ts">
	import { t } from "#lib/i18n/index.ts";
	import { settings, type Theme } from "#lib/state/settings.svelte.ts";

	const order: Theme[] = ["system", "light", "dark"];
	const icon: Record<Theme, string> = { system: "◐", light: "☀", dark: "☾" };
	const next = $derived(order[(order.indexOf(settings.theme) + 1) % order.length] as Theme);
</script>

<button
	type="button"
	class="icon ghost"
	data-testid="theme"
	title="{t.theme.label}: {t.theme[settings.theme]}"
	aria-label="{t.theme.label}: {t.theme[settings.theme]}"
	onclick={() => settings.setTheme(next)}>{icon[settings.theme]}</button
>
