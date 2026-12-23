<script lang="ts">
	// The live checklist. Tap a point to tick or untick it yourself (it then sticks: the judge
	// leaves it alone); a long press (or right click) opens all states and "automatic".
	// ✎ opens a field for the answer, during the talk and after it.
	// "Edit points" turns the list into inputs: change, remove or add points while you talk.
	import AnswerField from "#lib/components/AnswerField.svelte";
	import { fmt, MARK, type StatusName } from "#lib/core/format.ts";
	import { autoGrow } from "#lib/core/grow.ts";
	import { type TalkView, tapped } from "#lib/core/talk.ts";
	import { t } from "#lib/i18n/index.ts";
	import { talk } from "#lib/state/talk.svelte.ts";

	let { view, answerable = true }: { view: TalkView; answerable?: boolean } = $props();

	const live = $derived(view.phase === "connecting" || view.phase === "live");
	const STATES: StatusName[] = ["not_addressed", "announced_for_later", "mentioned", "explained"];

	let menu = $state<string | null>(null); // key of the point whose menu is open
	let answering = $state<string | null>(null); // key of the point whose empty answer field is open
	let editing = $state<{ key: string | null; text: string }[] | null>(null);
	let newText = $state("");

	// -- tap and long press
	const LONG_MS = 500;
	let timer: ReturnType<typeof setTimeout> | undefined;
	let longFired = false;

	function down(key: string) {
		longFired = false;
		clearTimeout(timer);
		timer = setTimeout(() => {
			longFired = true;
			menu = key;
		}, LONG_MS);
	}
	const cancel = () => clearTimeout(timer);

	function tap(key: string) {
		clearTimeout(timer);
		if (longFired) return; // the long press opened the menu
		const cur = view.status[key];
		if (cur) talk.override(key, tapped(cur.status));
	}

	function pick(key: string, status: StatusName | null) {
		talk.override(key, status);
		menu = null;
	}

	// -- editing
	function startEdit() {
		menu = null;
		editing = view.points.map((p) => ({ key: p.key, text: p.text }));
		newText = "";
	}
	function addNew() {
		if (editing && newText.trim()) editing.push({ key: null, text: newText.trim() });
		newText = "";
	}
	function finishEdit() {
		if (!editing) return;
		addNew();
		const pts = editing.filter((p) => p.text.trim());
		if (pts.length) talk.setPoints(pts.map((p) => ({ key: p.key?.startsWith("new") ? null : p.key, text: p.text })));
		editing = null;
	}
</script>

{#if editing}
	<div id="editPoints">
		<ul>
			{#each editing as p, i (i)}
				<li>
					<textarea
						class="ptext"
						rows="1"
						aria-label={t.setup.point({ n: i + 1 })}
						bind:value={() => p.text, (v) => (p.text = v.replace(/\n/g, " "))}
						enterkeyhint="next"
						{@attach autoGrow}
						onkeydown={(e) => {
							if (e.key !== "Enter" || e.isComposing) return;
							e.preventDefault(); // one line per point: Enter goes to the next field
							const fields = [...document.querySelectorAll<HTMLElement>("#editPoints .ptext, #liveAddPoint")];
							fields[fields.indexOf(e.currentTarget) + 1]?.focus();
						}}
					></textarea>
					<button
						type="button"
						class="icon ghost"
						aria-label={t.setup.removePoint({ n: i + 1 })}
						onclick={() => editing?.splice(i, 1)}>×</button
					>
				</li>
			{/each}
		</ul>
		<input
			type="text"
			id="liveAddPoint"
			placeholder={t.setup.addPoint}
			autocomplete="off"
			enterkeyhint="enter"
			bind:value={newText}
			onkeydown={(e) => {
				if (e.isComposing) return;
				if (e.key === "Enter" || (e.key === "Tab" && !e.shiftKey && newText.trim())) {
					e.preventDefault();
					addNew();
				}
			}}
		/>
		<div class="row">
			<button type="button" id="editDone" class="primary" onclick={finishEdit}>{t.live.editDone}</button>
			<button type="button" id="editCancel" onclick={() => (editing = null)}>{t.live.editCancel}</button>
		</div>
	</div>
{:else}
	<ul id="points">
		{#each view.points as p (p.key)}
			{@const v = view.status[p.key]}
			{@const answer = view.answers[p.key] ?? ""}
			<li id={p.key} class={v?.status ?? "not_addressed"} class:manual={v?.manual}>
				<div class="head">
				<button
					type="button"
					class="pt"
					disabled={!live}
					aria-haspopup="menu"
					title={live ? t.live.tapHint : undefined}
					onpointerdown={() => live && down(p.key)}
					onpointerup={cancel}
					onpointerleave={cancel}
					onpointercancel={cancel}
					oncontextmenu={(e) => {
						if (!live) return;
						e.preventDefault();
						cancel();
						menu = p.key;
					}}
					onclick={() => live && tap(p.key)}
				>
					<span class="mark">{MARK[v?.status ?? "not_addressed"]}</span>
					<span class="txt"
						><span class="ask">{p.text}</span><span class="q" title={v?.manual ? undefined : v?.quote}
							>{v?.manual ? v.at != null ? t.live.byHandAt({ at: fmt(v.at) }) : t.live.byHand : v?.quote ? `“${v.quote}”` : ""}</span
						></span
					>
				</button>
				<!-- a point just added gets its key from the server first -->
				{#if answerable && !answer && !p.key.startsWith("new")}
					<button
						type="button"
						class="icon ghost note"
						title={t.points.answerPlaceholder}
						aria-label={t.points.answerTo({ point: p.text })}
						onclick={() => (answering = p.key)}>✎</button
					>
				{/if}
				</div>
				{#if answerable ? answer || answering === p.key : answer}
					<div class="ans">
						{#if answerable}
							<AnswerField
								point={p.text}
								value={answer}
								focus={answering === p.key}
								onchange={(text) => {
									answering = p.key; // stays open while it is emptied and typed anew
									talk.answer(p.key, text);
								}}
								onleave={() => {
									if (answering === p.key) answering = null;
								}}
							/>
						{:else}{answer}{/if}
					</div>
				{/if}
				{#if menu === p.key}
					<div class="menu" role="menu">
						{#each STATES as s (s)}
							<button type="button" role="menuitem" data-s={s} onclick={() => pick(p.key, s)}
								>{MARK[s]} {t.status[s]}</button
							>
						{/each}
						<button type="button" role="menuitem" data-s="auto" onclick={() => pick(p.key, null)}
							>🤖 {t.live.automatic}</button
						>
						<button type="button" class="ghost" onclick={() => (menu = null)}>{t.live.editCancel}</button>
					</div>
				{/if}
			</li>
		{/each}
	</ul>
	{#if live}
		<div class="row tools">
			<button type="button" id="editPointsBtn" class="ghost" onclick={startEdit}>{t.live.editPoints}</button>
			<span class="mut hint">{t.live.tapHint}</span>
		</div>
	{/if}
{/if}

<style>
	#points {
		list-style: none;
		padding: 0;
		margin: 0;
		display: flex;
		flex-direction: column;
		gap: var(--sp-2);
	}
	/* a card like every other, with the status as a coloured stripe inside its left edge */
	#points li {
		--stripe: var(--none);
		--mark-w: 24px;
		position: relative;
		overflow: hidden;
		border-radius: var(--radius);
		background: var(--card);
		border: 1px solid var(--line);
		box-shadow: var(--shadow);
		transition:
			border-color 0.4s,
			background 0.4s;
	}
	#points li::before {
		content: "";
		position: absolute;
		inset: 0 auto 0 0;
		width: 6px;
		background: var(--stripe);
		transition: background 0.4s;
	}
	.head {
		display: flex;
		align-items: flex-start;
	}
	.pt {
		display: flex;
		gap: var(--sp-2);
		align-items: flex-start;
		flex: 1;
		min-width: 0;
		text-align: left;
		padding: 10px var(--sp-3) 10px var(--pt-pad-l, 20px);
		background: transparent;
		border: 0;
		color: inherit;
		font: inherit;
		font-size: 17px;
		line-height: 1.35;
		min-height: var(--tap);
		user-select: none;
		-webkit-touch-callout: none;
		-webkit-user-select: none;
	}
	.pt:disabled {
		opacity: 1;
		cursor: default;
	}
	/* the whole point, wrapped, however long (also one long word) */
	.txt {
		flex: 1;
		min-width: 0;
		overflow-wrap: anywhere;
	}
	.mark {
		width: var(--mark-w);
		flex: none;
		text-align: center;
	}
	.q {
		display: block;
		font-size: var(--fs-sm);
		color: var(--mut);
		line-height: 1.4;
		/* one line here; the report has all of it */
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* under the question's text; the field's own padding and border reach out to the left */
	.ans {
		margin: -4px var(--sp-3) var(--sp-2) calc(var(--pt-pad-l, 20px) + var(--mark-w) + var(--sp-2) - 9px);
		overflow-wrap: anywhere;
		white-space: pre-wrap;
	}
	#points li.announced_for_later {
		--stripe: var(--later);
	}
	#points li.mentioned {
		--stripe: var(--ment);
	}
	#points li.explained {
		--stripe: var(--done);
		background: var(--done-bg);
	}
	/* done: steps back, so the open points stand out */
	#points li.explained .ask {
		color: var(--mut);
	}
	/* set by hand: dashed outline */
	#points li.manual {
		border-style: dashed;
		border-color: var(--mut);
	}
	.menu {
		display: flex;
		flex-wrap: wrap;
		gap: var(--sp-2);
		padding: 0 var(--sp-4) var(--sp-4) var(--pt-pad-l, 20px);
	}
	/* "Edit points" and the hint: the button's text lines up with the text in the cards */
	.tools {
		gap: var(--sp-1) 0;
		margin: var(--sp-2) 0 0;
		padding-left: calc(var(--pt-pad-l, 20px) - 14px);
	}
	.hint {
		font-size: var(--fs-xs);
		padding-left: 14px; /* the button's own padding: aligned when it wraps below */
	}
	#editPoints ul {
		list-style: none;
		padding: 0;
		margin: 0 0 var(--sp-2);
	}
	#editPoints li {
		display: flex;
		gap: var(--sp-2);
		margin: 0 0 var(--sp-2);
	}
	#editPoints input,
	#editPoints textarea {
		width: 100%;
		min-height: var(--tap);
	}
	#editPoints textarea {
		resize: none;
		overflow: hidden;
		overflow-wrap: anywhere;
		line-height: 1.35;
	}
	#editPoints .row {
		margin-top: var(--sp-2);
	}
	@media (min-width: 1024px) {
		.pt {
			font-size: 18px;
		}
	}
</style>
