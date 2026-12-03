<script lang="ts">
	import SessionList from "#lib/components/history/SessionList.svelte";
	// History: the list and a session's detail. Phone: one at a time; desktop: side by side.
	import { page } from "$app/state";

	let { children } = $props();
	const detail = $derived(Boolean(page.params.id));
</script>

<main class="page split" class:detail>
	<aside class="list"><SessionList current={page.params.id ?? null} /></aside>
	<section class="body">{@render children()}</section>
</main>

<style>
	.split {
		padding-top: var(--sp-1);
		padding-bottom: var(--sp-6);
	}
	/* phone and tablet: the list, or the detail */
	.split.detail .list,
	.split:not(.detail) .body {
		display: none;
	}
	@media (min-width: 640px) {
		.split {
			display: grid;
			grid-template-columns: minmax(240px, 2fr) 3fr;
			gap: 0 var(--col-gap);
			align-items: start;
		}
		.split.detail .list,
		.split:not(.detail) .body {
			display: block;
		}
		.list {
			position: sticky;
			top: var(--sp-3);
			max-height: calc(100vh - 2 * var(--sp-3));
			overflow: auto;
		}
	}
</style>
