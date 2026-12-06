import type { PointStatus } from "#lib/api/types.gen.ts";

export type StatusName = PointStatus["status"];

export const SR = 16000; // samples per second of everything the browser sends

export const MARK: Record<StatusName, string> = {
	not_addressed: "☐",
	announced_for_later: "⏳",
	mentioned: "🟡",
	explained: "✅",
};

/** Seconds as m:ss. */
export function fmt(s: number | null | undefined): string {
	const t = Math.round(s || 0);
	return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
}

export function esc(s: unknown): string {
	return String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c] ?? c);
}

/** Minimal Markdown for the summary (headings, bullets, bold), as safe HTML. */
export function md(text: string): string {
	const out: string[] = [];
	let list = false;
	for (const line of esc(text).split("\n")) {
		const li = line.match(/^\s*[-*] (.*)/);
		if (li && !list) {
			out.push("<ul>");
			list = true;
		}
		if (!li && list) {
			out.push("</ul>");
			list = false;
		}
		const h = line.match(/^#{1,4} (.*)/);
		if (h) out.push(`<h3>${h[1]}</h3>`);
		else if (li) out.push(`<li>${li[1]}</li>`);
		else if (line.trim()) out.push(`<p>${line}</p>`);
	}
	if (list) out.push("</ul>");
	return out.join("").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
}

/** A session's start, "2026-11-16_20-28-22" in UTC, as local time "2026-11-16 21:28:22". */
export function when(started: string | null | undefined): string {
	const m = started?.match(/^(\d{4})-(\d\d)-(\d\d)_(\d\d)-(\d\d)-(\d\d)$/);
	if (!m) return started ?? "";
	const [y, mo, day, h, mi, sec] = m.slice(1).map(Number) as [number, number, number, number, number, number];
	const d = new Date(Date.UTC(y, mo - 1, day, h, mi, sec));
	const p = (n: number) => String(n).padStart(2, "0");
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

/** One point per line; list markers like "-", "•", "2." are dropped. */
export function splitPoints(text: string): string[] {
	return text
		.split(/\r?\n/)
		.map((s) => s.replace(/^\s*[-*•\d.)]+\s*/, "").trim())
		.filter(Boolean);
}
