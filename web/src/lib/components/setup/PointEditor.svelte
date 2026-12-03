<script lang="ts">
	// Talking points: edit in place, Enter (or Tab with text in the add field) for the next one, Backspace on an empty one removes it,
	// paste several lines at once, drag the grip to reorder (mouse and touch) or Alt+↑/↓.
	import { flushSync, untrack } from "svelte";
	import { flip } from "svelte/animate";
	import { splitPoints } from "#lib/core/format.ts";
	import { autoGrow } from "#lib/core/grow.ts";
	import { dropIndex, edgeScroll, moveItem } from "#lib/core/reorder.ts";
	import { t } from "#lib/i18n/index.ts";
	import { settings } from "#lib/state/settings.svelte.ts";

	let next = 0;
	const item = (text: string) => ({ id: next++, text });
	let items = $state(settings.points.map(item));
	let dragging = $state<number | null>(null);
	let settling = $state<number | null>(null);
	let offset = $state(0);
	let list: HTMLUListElement;
	let addInput: HTMLInputElement;
	let newText = $state("");

	const save = () => settings.setPoints(items.map((i) => i.text));

	// a saved list was loaded: start over from the settings (only reacts to the settings)
	$effect(() => {
		const pts = settings.points;
		untrack(() => {
			if (pts.length !== items.length || pts.some((p, i) => p !== items[i]?.text)) items = pts.map(item);
		});
	});

	function add(text: string) {
		const lines = splitPoints(text);
		if (!lines.length) return;
		items.push(...lines.map(item));
		save();
	}

	function remove(i: number, focusPrev = false) {
		if (i >= items.length) return;
		items.splice(i, 1);
		save();
		if (focusPrev) {
			queueMicrotask(() => {
				const ins = list.querySelectorAll<HTMLTextAreaElement>(".ptext");
				(ins[i - 1] ?? addInput).focus();
			});
		}
	}

	function onInput(i: number, el: HTMLTextAreaElement) {
		const it = items[i];
		if (!it) return;
		it.text = el.value.replace(/\n/g, " ");
		el.value = it.text;
		save();
	}

	function onKey(i: number, e: KeyboardEvent, el: HTMLTextAreaElement) {
		if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
			e.preventDefault();
			moveBy(i, e.key === "ArrowUp" ? -1 : 1);
			return;
		}
		if (e.key === "Enter") {
			e.preventDefault();
			const ins = list.querySelectorAll<HTMLTextAreaElement>(".ptext");
			(ins[i + 1] ?? addInput).focus();
		}
		if (e.key === "Backspace" && !el.value) {
			e.preventDefault();
			remove(i, true);
		}
	}

	/** Reorder with the grip: the card lifts and follows the pointer, its slot shows where it lands,
	 * the others slide out of the way (flip), and it settles into the slot on release.
	 * Positions come from offsetTop (layout, ignores running animations), so rows don't jitter. */
	function drag(e: PointerEvent, id: number) {
		if (e.button !== 0 || dragging !== null) return;
		e.preventDefault();
		const li = (e.currentTarget as HTMLElement).closest("li");
		if (!li) return;
		const grab = e.clientY - list.getBoundingClientRect().top - li.offsetTop;
		let y = e.clientY;
		let raf = 0;
		dragging = id;
		settling = null;
		offset = 0;
		document.documentElement.classList.add("dragging-point");
		const frame = () => {
			const dy = edgeScroll(y, innerHeight);
			if (dy) scrollBy(0, dy);
			const top = y - list.getBoundingClientRect().top - grab; // where the card's top should be
			let rows = [...list.children] as HTMLElement[];
			const from = items.findIndex((x) => x.id === id);
			const h = rows[from]?.offsetHeight ?? 0;
			const to = dropIndex(
				rows.map((r) => r.offsetTop + r.offsetHeight / 2),
				from,
				top + h / 2,
			);
			if (moveItem(items, from, to)) {
				flushSync();
				rows = [...list.children] as HTMLElement[];
			}
			const slot = rows[to];
			if (slot) offset = top - slot.offsetTop;
			raf = requestAnimationFrame(frame);
		};
		const move = (ev: PointerEvent) => {
			if (ev.pointerId === e.pointerId) y = ev.clientY;
		};
		const up = (ev: PointerEvent) => {
			if (ev.pointerId !== e.pointerId) return;
			cancelAnimationFrame(raf);
			removeEventListener("pointermove", move);
			removeEventListener("pointerup", up);
			removeEventListener("pointercancel", up);
			document.documentElement.classList.remove("dragging-point");
			dragging = null;
			offset = 0;
			settling = id; // keeps it above the others while it glides into its slot
			setTimeout(() => {
				if (settling === id) settling = null;
			}, 250);
			save();
		};
		addEventListener("pointermove", move);
		addEventListener("pointerup", up);
		addEventListener("pointercancel", up);
		raf = requestAnimationFrame(frame);
	}

	/** The grip is for pointers; keyboard users move a point with Alt+↑/↓ in its text field. */
	const grip = (id: number) => (el: HTMLElement) => {
		const down = (e: PointerEvent) => drag(e, id);
		el.addEventListener("pointerdown", down);
		return () => el.removeEventListener("pointerdown", down);
	};

	function moveBy(i: number, d: number) {
		if (!moveItem(items, i, i + d)) return;
		save();
		flushSync();
		list.querySelectorAll<HTMLTextAreaElement>(".ptext")[i + d]?.focus();
	}

	const reducedMotion = () =>
		typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
	/** The dragged row follows the pointer itself; only the others slide. */
	const flipMs = (id: number) => (id === dragging || reducedMotion() ? 0 : 180);

	function commitNew() {
		if (newText.trim()) add(newText);
		newText = "";
	}
</script>

<ul id="plist" bind:this={list}>
	{#each items as it, i (it.id)}
		<li data-i={i} class:slot={dragging === it.id} animate:flip={{ duration: flipMs(it.id) }}>
			<div
				class="pcard"
				class:lifted={dragging === it.id}
				class:settling={settling === it.id}
				style:translate={dragging === it.id ? `0 ${offset}px` : null}
			>
			<span class="grip" aria-hidden="true" title={t.setup.dragToReorder} {@attach grip(it.id)}>⠿</span>
			<span class="num">{i + 1}</span>
			<textarea
				class="ptext"
				rows="1"
				aria-label={t.setup.point({ n: i + 1 })}
				enterkeyhint="next"
				value={it.text}
				{@attach autoGrow}
				oninput={(e) => onInput(i, e.currentTarget)}
				onkeydown={(e) => onKey(i, e, e.currentTarget)}
				onblur={(e) => {
					if (!e.currentTarget.value.trim()) remove(i);
				}}
			></textarea>
			<button type="button" class="icon ghost" title="×" aria-label={t.setup.removePoint({ n: i + 1 })} onclick={() => remove(i)}
				>×</button
			>
			</div>
		</li>
	{/each}
</ul>
<div class="addrow">
	<input
		type="text"
		id="addPoint"
		bind:this={addInput}
		bind:value={newText}
		placeholder={t.setup.addPoint}
		enterkeyhint="enter"
		autocomplete="off"
		onkeydown={(e) => {
			if (e.isComposing) return;
			// Tab with text behaves like Enter: add the point and stay here for the next one.
			// An empty field (or Shift+Tab) lets Tab move on as usual.
			if (e.key === "Enter" || (e.key === "Tab" && !e.shiftKey && newText.trim())) {
				e.preventDefault();
				commitNew();
			}
		}}
		onblur={commitNew}
		onpaste={(e) => {
			const text = e.clipboardData?.getData("text") ?? "";
			if (text.includes("\n")) {
				e.preventDefault();
				add(text);
			}
		}}
	/>
</div>

<style>
	#plist {
		list-style: none;
		padding: 0;
		margin: 0;
		position: relative; /* offsetParent for the rows' positions while dragging */
	}
	li {
		margin: 0 0 8px;
		border-radius: 12px;
	}
	/* where the dragged point will land */
	li.slot {
		outline: 2px dashed var(--later);
		outline-offset: -2px;
		background: color-mix(in srgb, var(--later) 12%, transparent);
	}
	.pcard {
		display: flex;
		align-items: center;
		gap: 6px;
		background: var(--card2);
		border: 1px solid var(--line);
		border-radius: var(--radius-ctl);
		padding: 2px 2px 2px 0;
		touch-action: pan-y;
		transition:
			translate 0.2s cubic-bezier(0.2, 0.8, 0.3, 1),
			scale 0.15s ease,
			box-shadow 0.15s ease;
	}
	/* the dragged point: lifted, follows the pointer (no transition on translate) */
	.pcard.lifted {
		position: relative;
		z-index: 3;
		scale: 1.03;
		box-shadow: 0 12px 28px #0006;
		border-color: var(--later);
		transition:
			scale 0.15s ease,
			box-shadow 0.15s ease;
	}
	.pcard.settling {
		position: relative;
		z-index: 3;
	}
	li:focus-within .pcard {
		border-color: var(--later);
	}
	:global(html.dragging-point),
	:global(html.dragging-point *) {
		cursor: grabbing !important;
		user-select: none;
		-webkit-user-select: none;
	}
	@media (prefers-reduced-motion: reduce) {
		.pcard,
		.pcard.lifted {
			transition: none;
			scale: none;
		}
	}
	.grip {
		cursor: grab;
		touch-action: none;
		color: var(--mut);
		width: 36px;
		min-height: var(--tap);
		display: flex;
		align-items: center;
		justify-content: center;
		font-size: 18px;
		user-select: none;
		-webkit-user-select: none;
		-webkit-touch-callout: none;
		flex: none;
	}
	.grip:hover,
	.lifted .grip {
		color: var(--fg);
	}
	.num {
		color: var(--mut);
		font-size: 13px;
		width: 16px;
		text-align: right;
		flex: none;
	}
	/* the whole point, wrapped (also one long word): the field grows with its text */
	.ptext {
		flex: 1;
		min-width: 0;
		overflow-wrap: anywhere;
		border: 0;
		background: transparent;
		padding: 11px 6px;
		min-height: var(--tap);
		resize: none;
		overflow: hidden;
		line-height: 1.35;
		border-radius: 0;
	}
	.ptext:focus {
		outline: none;
	}
	.addrow {
		display: flex;
		gap: 8px;
	}
</style>
