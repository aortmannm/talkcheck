<script lang="ts">
	import { t } from "#lib/i18n/index.ts";
	import { mic } from "#lib/state/mic.svelte.ts";
	import { settings } from "#lib/state/settings.svelte.ts";
</script>

<select
	id="mic"
	class:hidden={mic.onlyBuiltIn}
	value={settings.mic}
	onchange={(e) => mic.choose(e.currentTarget.value)}
	aria-label={t.setup.defaultMic}
>
	<option value="">{t.setup.defaultMic}</option>
	{#each mic.devices as d (d.id)}
		<option value={d.id}>{d.label}</option>
	{/each}
</select>
<div id="micLabel" class:hidden={!mic.onlyBuiltIn}>{t.setup.builtInMic}</div>
<div class="meter" id="meter"><div style="width: {mic.level}%"></div></div>
<div class="row note">
	<span class="mut" id="micNote">{mic.note}</span>
	<button type="button" class="ghost" id="micTest" class:hidden={mic.meterOn} onclick={() => mic.start()}
		>{mic.access === "granted" ? t.setup.testMic : t.setup.allowMic}</button
	>
</div>

<style>
	.meter {
		height: 10px;
		background: var(--card2);
		border: 1px solid var(--line);
		border-radius: 999px;
		overflow: hidden;
		margin-top: 10px;
	}
	.meter > div {
		height: 100%;
		width: 0;
		background: var(--done);
		transition: width 0.08s linear;
	}
	.note {
		margin: 4px 0 0;
	}
</style>
