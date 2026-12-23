// Typed REST client. Types come from app/talkcheck/protocol.py via types.gen.ts.

import type {
	ApiErrorBody,
	KeepResult,
	ListsImport,
	ListsImported,
	Ok,
	Report,
	SavedList,
	SavedListIn,
	SavedLists,
	ServerStatus,
	SessionList,
	SummaryStatus,
} from "./types.gen";

export type ApiErrorCode = ApiErrorBody["code"];

/** A failed call; `code` is set when the server failed on purpose (the UI translates it). */
export class ApiError extends Error {
	constructor(
		message: string,
		readonly status: number,
		readonly code: ApiErrorCode | null = null,
	) {
		super(message);
	}
}

async function call<T>(path: string, init: RequestInit = {}, body?: unknown): Promise<T> {
	const r = await fetch(
		path,
		body === undefined
			? init
			: { ...init, body: JSON.stringify(body), headers: { "Content-Type": "application/json" } },
	);
	if (!r.ok) {
		const body = (await r.json().catch(() => ({}))) as Partial<ApiErrorBody>;
		const message = typeof body.detail === "string" ? body.detail : r.statusText;
		throw new ApiError(message, r.status, typeof body.code === "string" ? body.code : null);
	}
	return (await r.json()) as T;
}

const sid = (id: string) => `/api/sessions/${encodeURIComponent(id)}`;
const lid = (id: string) => `/api/lists/${encodeURIComponent(id)}`;

export const api = {
	status: () => call<ServerStatus>("/api/status"),
	sessions: (q = "") => call<SessionList>(`/api/sessions?q=${encodeURIComponent(q)}`),
	session: (id: string) => call<Report>(sid(id)),
	audioUrl: (id: string) => `${sid(id)}/audio`,
	// keepalive: also arrives when the page is being closed
	answer: (id: string, key: string, text: string) =>
		call<Report>(`${sid(id)}/answers/${encodeURIComponent(key)}`, { method: "PUT", keepalive: true }, { text }),
	rename: (id: string, name: string) => call<Report>(`${sid(id)}/name`, { method: "PUT" }, { name }),
	keep: (id: string, audio: boolean) => call<KeepResult>(`${sid(id)}/keep`, { method: "POST" }, { audio }),
	remove: (id: string) => call<Ok>(sid(id), { method: "DELETE" }),
	summary: (id: string) => call<SummaryStatus>(`${sid(id)}/summary`),
	summaryStart: (id: string) => call<Ok>(`${sid(id)}/summary`, { method: "POST" }),
	summaryCancel: (id: string) => call<Ok>(`${sid(id)}/summary/cancel`, { method: "POST" }),
	lists: () => call<SavedLists>("/api/lists"),
	createList: (l: SavedListIn) => call<SavedList>("/api/lists", { method: "POST" }, l),
	updateList: (id: string, l: SavedListIn) => call<SavedList>(lid(id), { method: "PUT" }, l),
	removeList: (id: string) => call<Ok>(lid(id), { method: "DELETE" }),
	importLists: (body: ListsImport) => call<ListsImported>("/api/lists/import", { method: "POST" }, body),
};
