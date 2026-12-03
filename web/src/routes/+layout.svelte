<script lang="ts">
	import "../styles/tokens.css";
	import "../styles/base.css";
	import { onMount } from "svelte";
	import Header from "#lib/components/Header.svelte";

	let { children } = $props();

	// the app is interactive (the browser tests wait for this after loading a page)
	onMount(() => {
		document.documentElement.dataset.ready = "";
	});
</script>

<Header />
{@render children()}
