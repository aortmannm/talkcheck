// What the history list and the open session share.
class History {
	/** Goes up when a session changed (deleted, audio removed), so the list reloads. */
	version = $state(0);
	/** The search: filters the list and is highlighted in the open session. */
	q = $state("");
	changed() {
		this.version++;
	}
	/** Link to a session (or the list) that keeps the search, optionally to one match. */
	href(id: string | null, hit?: { where: string; at: number | null }): string {
		const p = new URLSearchParams();
		if (this.q.trim()) p.set("q", this.q.trim());
		if (hit) p.set("hit", hit.where);
		if (hit?.at != null) p.set("at", String(hit.at));
		const query = p.toString();
		return `/history${id ? `/${encodeURIComponent(id)}` : ""}${query ? `?${query}` : ""}`;
	}
}

export const history = new History();
