// A textarea as tall as its text: a long point is shown whole, wrapped, never cut off.
// Use as a Svelte attachment (`{@attach autoGrow}`); it also refits when the field gets
// narrower or wider (rotation, a resized window, the page appearing after being hidden).

export function autoGrow(el: HTMLTextAreaElement): () => void {
	let width = -1;
	const resize = () => {
		el.style.height = "auto";
		el.style.height = `${el.scrollHeight + el.offsetHeight - el.clientHeight}px`; // + borders (border-box)
	};
	const raf = requestAnimationFrame(resize);
	el.addEventListener("input", resize);
	const ro =
		typeof ResizeObserver === "function"
			? new ResizeObserver(([e]) => {
					const w = e?.contentRect.width ?? 0;
					if (w !== width) {
						width = w;
						resize();
					}
				})
			: null;
	ro?.observe(el);
	return () => {
		cancelAnimationFrame(raf);
		el.removeEventListener("input", resize);
		ro?.disconnect();
	};
}
