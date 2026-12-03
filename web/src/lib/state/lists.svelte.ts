// Saved point lists ("favorites"). They live on the server, so every browser and device sees
// the same ones. Versions before that kept them in this browser (localStorage "lists"): on
// the first load they move to the server once, a list already there is not added twice, and
// the browser's copy is dropped only after the server has them.

import { api } from "#lib/api/client.ts";
import type { SavedList, SavedListIn } from "#lib/api/types.gen.ts";
import { cleanLists } from "#lib/core/lists.ts";
import { storage } from "#lib/core/storage.ts";

export type { SavedList, SavedListIn };

/** The key older versions kept the lists under. */
export const LEGACY_KEY = "lists";

const same = (a: string, b: string) => a.localeCompare(b, undefined, { sensitivity: "accent" }) === 0;

class Lists {
	items = $state<SavedList[]>([]);
	loaded = $state(false);
	/** Why the lists could not be loaded; null when they could. */
	error = $state<unknown>(null);
	#loading: Promise<void> | null = null;

	/** Fetch the lists (after moving old browser lists to the server). Calls while one runs share it. */
	load(): Promise<void> {
		this.#loading ??= this.#load().finally(() => {
			this.#loading = null;
		});
		return this.#loading;
	}

	async #load() {
		try {
			await this.#migrate();
			this.items = (await api.lists()).lists;
			this.loaded = true;
			this.error = null;
		} catch (e) {
			this.error = e;
		}
	}

	async #migrate() {
		const old = storage.get<unknown>(LEGACY_KEY, null);
		if (old === null) return;
		const lists = cleanLists(old);
		if (lists.length) await api.importLists({ lists, on_conflict: "rename" });
		storage.remove(LEGACY_KEY);
	}

	/** The list with this name (ignoring case), if there is one. */
	named(name: string): SavedList | undefined {
		const n = name.trim();
		return this.items.find((l) => same(l.name, n));
	}

	async create(l: SavedListIn): Promise<SavedList> {
		const saved = await api.createList(l);
		this.items = [saved, ...this.items.filter((x) => x.id !== saved.id)];
		return saved;
	}

	async update(id: string, l: SavedListIn): Promise<SavedList> {
		const saved = await api.updateList(id, l);
		this.items = this.items.map((x) => (x.id === id ? saved : x));
		return saved;
	}

	async remove(id: string): Promise<void> {
		await api.removeList(id);
		this.items = this.items.filter((x) => x.id !== id);
	}

	/** Lists from a file: they go first and replace lists with the same name. Returns how many changed. */
	async importLists(lists: SavedListIn[]): Promise<number> {
		const r = await api.importLists({ lists, on_conflict: "replace" });
		this.items = r.lists;
		return r.added;
	}
}

export const lists = new Lists();
