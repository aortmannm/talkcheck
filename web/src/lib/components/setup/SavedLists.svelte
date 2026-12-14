<script lang="ts">
	// Saved point lists ("favorites"), kept on the server for every device: load, save, rename,
	// delete, export to and import from a file. Questions go through an in-app dialog.
	// The list the points were loaded from or last saved as is "active": "Update" saves the
	// points back to it, and "Save as list" offers its name.
	import { onMount } from "svelte";
	import AppDialog from "#lib/components/AppDialog.svelte";
	import { defaultListName, exportLists, parseLists, sameAsSaved } from "#lib/core/lists.ts";
	import { download } from "#lib/core/wav.ts";
	import { errorText, t } from "#lib/i18n/index.ts";
	import { lists, type SavedList } from "#lib/state/lists.svelte.ts";
	import { settings } from "#lib/state/settings.svelte.ts";

	let dialog: AppDialog;
	let fileInput: HTMLInputElement;
	let note = $state<(() => string) | null>(null); // follows a language switch

	onMount(() => {
		lists.load();
		// lists saved on another device show up when this page comes back into view
		const again = () => document.visibilityState === "visible" && lists.load();
		document.addEventListener("visibilitychange", again);
		return () => document.removeEventListener("visibilitychange", again);
	});

	/** The saved list the current points came from or were last saved as, while it exists. */
	const active = $derived(settings.listId ? lists.items.find((l) => l.id === settings.listId) : undefined);
	const unchanged = $derived(!!active && sameAsSaved(active, settings.bullets, settings.targetMin));

	function apply(l: SavedList) {
		settings.setPoints([...l.points]);
		settings.setTarget(l.target_min ?? null);
		settings.setListId(l.id);
	}

	function load(l: SavedList) {
		if (!settings.points.some((p) => p.trim())) return apply(l);
		dialog.open({ title: t.setup.confirmReplace({ name: l.name }), ok: t.setup.load, run: () => apply(l) });
	}

	/** A new, empty list: every point goes at once. The points live in this browser
	 * (settings.svelte.ts); the server only gets them when a talk starts, so there is no judge
	 * state to reset. Asks first when there are points; saved lists and the planned length stay.
	 * Only on the start screen: during a talk the points change in the live view. */
	function newList() {
		const count = settings.bullets.length;
		if (!count) return settings.setPoints([]);
		dialog.open({
			title: t.setup.confirmNewList({ count }),
			text: t.setup.newListText,
			ok: t.setup.removeAll,
			danger: true,
			run: () => {
				settings.setPoints([]);
				note = null;
			},
		});
	}

	function remove(l: SavedList) {
		dialog.open({
			title: t.setup.confirmDeleteList({ name: l.name }),
			ok: t.setup.delete,
			danger: true,
			run: async () => {
				await lists.remove(l.id);
				if (settings.listId === l.id) settings.setListId(null);
			},
		});
	}

	async function updateActive() {
		const l = active;
		if (!l) return;
		const points = settings.bullets;
		if (!points.length) {
			note = () => t.setup.addSomeFirst;
			return;
		}
		try {
			const saved = await lists.update(l.id, { name: l.name, points, target_min: settings.targetMin });
			note = () => t.setup.updated({ name: saved.name });
		} catch (err) {
			note = () => t.setup.updateFailed({ name: l.name, why: errorText(err) });
		}
	}

	function rename(l: SavedList) {
		dialog.open({
			title: t.setup.renameTitle,
			input: { label: t.setup.listName, value: l.name },
			hint: (v) => {
				const other = lists.named(v);
				return other && other.id !== l.id ? t.errors.api.list_exists : null;
			},
			ok: t.setup.rename,
			run: (name) =>
				name === l.name ? undefined : lists.update(l.id, { name, points: l.points, target_min: l.target_min }),
		});
	}

	function saveCurrent() {
		const points = settings.bullets;
		if (!points.length) {
			note = () => t.setup.addSomeFirst;
			return;
		}
		dialog.open({
			title: t.setup.saveListTitle,
			text: t.setup.saveListText,
			input: { label: t.setup.listName, value: defaultListName(active, points) },
			hint: (v) => (lists.named(v) ? t.setup.nameTaken({ name: v.trim() }) : null),
			ok: (v) => (lists.named(v) ? t.setup.replace : t.setup.save),
			run: async (name) => {
				const l = { name, points, target_min: settings.targetMin };
				const old = lists.named(name);
				const saved = old ? await lists.update(old.id, l) : await lists.create(l);
				settings.setListId(saved.id);
				note = () => t.setup.saved({ name: saved.name });
			},
		});
	}

	function exportAll() {
		download(new Blob([exportLists(lists.items)], { type: "application/json" }), "talkcheck-lists.json");
	}

	async function importFile(e: Event) {
		const input = e.currentTarget as HTMLInputElement;
		const f = input.files?.[0];
		input.value = "";
		if (!f) return;
		try {
			const found = parseLists(await f.text(), f.name);
			await lists.importLists(found);
			note = () => t.setup.imported({ count: found.length });
		} catch (err) {
			note = () => t.setup.importFailed({ why: errorText(err) });
		}
	}
</script>

<div id="lists">
	{#each lists.items as l (l.id)}
		<span class="chip">
			<button type="button" class="name" title={t.setup.loadList({ count: l.points.length })} onclick={() => load(l)}
				>{l.name}</button
			>
			<button type="button" class="edit" aria-label={t.setup.renameList({ name: l.name })} onclick={() => rename(l)}
				>✎</button
			>
			<button type="button" class="del" data-del={l.id} aria-label={t.setup.deleteList({ name: l.name })} onclick={() => remove(l)}
				>×</button
			>
		</span>
	{/each}
	<button type="button" class="ghost" id="newList" disabled={!settings.points.length} onclick={newList}
		>{t.setup.newList}</button
	>
	{#if active}
		<button
			type="button"
			class="ghost"
			id="updateList"
			disabled={unchanged}
			title={unchanged ? t.setup.noChanges : undefined}
			onclick={updateActive}>{t.setup.updateList({ name: active.name })}</button
		>
	{/if}
	<button type="button" class="ghost" id="saveList" onclick={saveCurrent}>{t.setup.saveList}</button>
	{#if lists.items.length}
		<button type="button" class="ghost" id="exportLists" onclick={exportAll}>{t.setup.exportLists}</button>
	{/if}
	<button type="button" class="ghost" id="importLists" onclick={() => fileInput.click()}>{t.setup.importLists}</button>
	<input
		type="file"
		id="importFile"
		accept=".json,.txt,.md,application/json,text/plain"
		hidden
		bind:this={fileInput}
		onchange={importFile}
	/>
</div>
{#if lists.error}
	<p id="listsError" class="mut">
		⚠ {t.setup.listsFailed({ why: errorText(lists.error) })}
		<button type="button" class="ghost" onclick={() => lists.load()}>{t.setup.retry}</button>
	</p>
{/if}
{#if note}<p id="listNote" class="mut">{note()}</p>{/if}
<AppDialog bind:this={dialog} />

<style>
	#listNote,
	#listsError {
		font-size: 13px;
		margin: 6px 2px 0;
		overflow-wrap: anywhere;
	}
	#lists {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		margin-top: 12px;
	}
	#updateList {
		max-width: 100%;
		text-align: left;
		overflow-wrap: anywhere;
	}
	.chip {
		display: inline-flex;
		align-items: center;
		gap: 2px;
		max-width: 100%;
		background: var(--card2);
		border: 1px solid var(--line);
		border-radius: calc(var(--tap) / 2);
		padding: 0 2px;
		min-height: var(--tap);
		font-size: var(--fs-sm);
	}
	.chip button {
		min-height: 40px;
		border: 0;
		background: transparent;
		padding: 0 8px;
	}
	/* a long name wraps inside the chip instead of running out of it */
	.chip .name {
		min-width: 0;
		text-align: left;
		overflow-wrap: anywhere;
		padding-block: 6px;
	}
	.chip .edit,
	.chip .del {
		min-width: 40px;
		padding: 0;
		color: var(--mut);
		flex: none;
	}
</style>
