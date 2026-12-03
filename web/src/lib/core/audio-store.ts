// Every audio frame of a talk is kept in IndexedDB until the server has the finished
// session, so a dropped connection or a crashed tab loses nothing.
// Never throws: without IndexedDB (private mode) the in-memory copy still works.

import type { StartConfig } from "#lib/api/types.gen.ts";

export interface RecMeta {
	key: string;
	cfg: StartConfig;
	at: string;
	id: string | null;
}

const DB = "talkcheck";
let db: Promise<IDBDatabase> | null = null;

function open(): Promise<IDBDatabase> {
	db ??= new Promise((res, rej) => {
		const r = indexedDB.open(DB, 1);
		r.onupgradeneeded = () => {
			r.result.createObjectStore("recs", { keyPath: "key" });
			r.result.createObjectStore("chunks");
		};
		r.onsuccess = () => res(r.result);
		r.onerror = () => rej(r.error);
	});
	return db;
}

async function tx<T>(
	stores: string[],
	mode: IDBTransactionMode,
	fn: (t: IDBTransaction) => IDBRequest<T> | undefined,
): Promise<T | null> {
	try {
		const t = (await open()).transaction(stores, mode);
		const req = fn(t);
		return await new Promise<T | null>((res, rej) => {
			t.oncomplete = () => res(req ? req.result : null);
			t.onerror = () => rej(t.error);
			t.onabort = () => rej(t.error); // e.g. the storage quota is full
		});
	} catch (e) {
		console.warn("IndexedDB", e);
		return null;
	}
}

const range = (key: string) => IDBKeyRange.bound([key, 0], [key, Number.POSITIVE_INFINITY]);

export const audioStore = {
	putRec: (meta: RecMeta) => tx(["recs"], "readwrite", (t) => t.objectStore("recs").put(meta)),
	putChunk: (key: string, seq: number, buf: ArrayBuffer) =>
		tx(["chunks"], "readwrite", (t) => t.objectStore("chunks").put(buf, [key, seq])),
	recs: () => tx<RecMeta[]>(["recs"], "readonly", (t) => t.objectStore("recs").getAll()),
	chunks: (key: string) => tx<ArrayBuffer[]>(["chunks"], "readonly", (t) => t.objectStore("chunks").getAll(range(key))),
	drop: (key: string) =>
		tx(["recs", "chunks"], "readwrite", (t) => {
			t.objectStore("recs").delete(key);
			t.objectStore("chunks").delete(range(key));
			return undefined;
		}),
};

export type AudioStore = typeof audioStore;
