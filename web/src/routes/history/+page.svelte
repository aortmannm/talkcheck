<script lang="ts">
	import { t } from "#lib/i18n/index.ts";
	import { goto } from "$app/navigation";
	import { page } from "$app/state";

	// links from the first version: /history?id=<session>
	$effect(() => {
		const id = page.url.searchParams.get("id");
		if (id) goto(`/history/${encodeURIComponent(id)}`, { replaceState: true });
	});
</script>

<svelte:head><title>talkcheck · {t.history.title}</title></svelte:head>

<p class="mut pick">{t.history.pick}</p>

<style>
	.pick {
		margin: 0;
		line-height: var(--tap);
	}
</style>
