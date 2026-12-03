import { beforeEach, expect, it, vi } from "vitest";
import { LEGACY_KEY, lists } from "./lists.svelte.ts";

const server = { lists: [{ id: "x1", name: "Server", points: ["s"], target_min: null, updated: "t" }] };
let calls: { method: string; url: string; body: unknown }[] = [];
let failImport = false;

beforeEach(() => {
	calls = [];
	failImport = false;
	localStorage.clear();
	vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
		const method = init.method ?? "GET";
		calls.push({ method, url, body: init.body ? JSON.parse(String(init.body)) : null });
		if (url === "/api/lists/import" && failImport) return new Response("{}", { status: 500 });
		const body = url === "/api/lists/import" ? { ...server, added: 1 } : server;
		return new Response(JSON.stringify(body), { status: 200 });
	});
});

it("moves lists kept in this browser to the server once, then only reads from it", async () => {
	localStorage.setItem(
		LEGACY_KEY,
		JSON.stringify([
			{ name: "Alt", points: ["a", " "], target_min: 10 },
			{ name: "", points: ["broken"] },
		]),
	);
	await lists.load();
	expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual(["POST /api/lists/import", "GET /api/lists"]);
	expect(calls[0]?.body).toEqual({ lists: [{ name: "Alt", points: ["a"], target_min: 10 }], on_conflict: "rename" });
	expect(localStorage.getItem(LEGACY_KEY)).toBeNull();
	expect(lists.items.map((l) => l.name)).toEqual(["Server"]);
	calls = [];
	await lists.load();
	expect(calls.map((c) => c.method)).toEqual(["GET"]); // nothing to move any more
});

it("keeps the browser's copy when the server could not take it", async () => {
	localStorage.setItem(LEGACY_KEY, JSON.stringify([{ name: "Alt", points: ["a"] }]));
	failImport = true;
	await lists.load();
	expect(lists.error).toBeTruthy();
	expect(localStorage.getItem(LEGACY_KEY)).not.toBeNull();
	failImport = false;
	await lists.load(); // the next try moves it
	expect(lists.error).toBeNull();
	expect(localStorage.getItem(LEGACY_KEY)).toBeNull();
});

it("never touches the server for an empty old list, and finds names ignoring case", async () => {
	localStorage.setItem(LEGACY_KEY, "[]");
	await lists.load();
	expect(calls.map((c) => c.url)).toEqual(["/api/lists"]);
	expect(localStorage.getItem(LEGACY_KEY)).toBeNull();
	expect(lists.named(" server ")?.id).toBe("x1");
	expect(lists.named("other")).toBeUndefined();
});
