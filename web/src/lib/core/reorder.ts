// Pure helpers for reordering a list by dragging (used by the point editor).

/**
 * Where a dragged row belongs: `mids` are the vertical centres of all rows in layout
 * order (the dragged one included, at `from`), `center` the centre of the dragged card.
 * Returns the index the row should move to.
 */
export function dropIndex(mids: readonly number[], from: number, center: number): number {
	let to = 0;
	for (let j = 0; j < mids.length; j++) {
		if (j === from) continue;
		if (center > (mids[j] as number)) to++;
	}
	return to;
}

/** Move one entry in place; returns whether anything changed. */
export function moveItem<T>(arr: T[], from: number, to: number): boolean {
	if (from === to || from < 0 || from >= arr.length || to < 0 || to >= arr.length) return false;
	const [it] = arr.splice(from, 1);
	arr.splice(to, 0, it as T);
	return true;
}

/** Pixels per frame to scroll when the pointer is within `edge` px of the viewport top/bottom. */
export function edgeScroll(y: number, height: number, edge = 60, max = 14): number {
	if (y < edge) return -Math.ceil(max * Math.min(1, (edge - y) / edge));
	if (y > height - edge) return Math.ceil(max * Math.min(1, (y - (height - edge)) / edge));
	return 0;
}
