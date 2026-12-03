"""The judge: which talking points does the recent transcript cover?

Design (see CLAUDE.md, "Findings"): the model first quotes the transcript, then classifies.
A quote that is not really in the transcript counts as nothing.

`Judge` is the interface a session uses; `OllamaJudge` is today's implementation. A new
strategy (e.g. judging only the newest text) is a second class with the same two methods,
chosen in `main.create_app`, and compared with `tools/regress.py`.
"""

import re
from difflib import SequenceMatcher
from typing import Protocol

from ..config import RANK
from .ollama import Ollama


class Judge(Protocol):
    async def judge(self, points: dict[str, str], transcript: str) -> dict:
        """{point key: {"quote": str, "status": str}} for the given open points."""
        ...

    async def verify(self, point: str, context: str) -> bool:
        """Optional narrow second check before a point turns green (settings.verify)."""
        ...


# ---------------------------------------------------------------- pure helpers
def judge_prompt(points, transcript):
    return (
        "You check whether a speaker has covered their talking points. The transcript may be in "
        "another language than the points, and the speaker paraphrases - judge meaning, never exact words.\n"
        "For each point: first copy at most 10 words of the transcript that best match it into 'quote' "
        "(empty string if nothing matches), then set 'status':\n"
        "- explained: the quote conveys the substance of the point (facts, reasons, numbers) even in different words\n"
        "- mentioned: the topic is named but its substance is not given\n"
        "- announced_for_later: the speaker says they will talk about it later\n"
        "- not_addressed: nothing matches\n\nPoints:\n"
        + "\n".join(f"{k}: {v}" for k, v in points.items())
        + f"\n\nTranscript:\n{transcript}"
    )


def words(s):
    return re.findall(r"\w+", s.lower())


def same_word(a, b):
    """Equal, or a small Whisper spelling difference ('Arbeitslage'/'Arbeitstage', 'T'/'Tee')."""
    if a == b:
        return True
    if min(len(a), len(b)) < 4:
        return False
    return SequenceMatcher(None, a, b).ratio() >= 0.8


def _best_alignment(q, t):
    """Most words of q found in order in one stretch of t that is at most a third longer than q
    (so a word left out or added in between does not matter, scattered words do)."""
    span = len(q) + len(q) // 3 + 1
    best = 0
    for start in range(len(t)):
        if not any(same_word(t[start], w) for w in q):
            continue
        win = t[start : start + span]
        row = [0] * (len(win) + 1)  # longest common subsequence of q and win
        for qw in q:
            prev_diag, new = 0, [0] * (len(win) + 1)
            for k, tw in enumerate(win):
                new[k + 1] = prev_diag + 1 if same_word(qw, tw) else max(new[k], row[k + 1])
                prev_diag = row[k + 1]
            row = new
        best = max(best, row[-1])
    return best


def quote_is_real(quote, transcript):
    """Guard against the model inventing a quote: the quote must be a passage of the
    transcript - its words in order within one short stretch (a left-out or added word, small
    Whisper spelling differences and one odd word in six are fine). Where the model skipped
    something it writes '...'; each part is checked on its own. Words that merely occur
    somewhere are not enough: in a 1-hour test the model built a 'quote' from the point's
    own words that way and ticked a point that was not delivered."""
    t = words(transcript)
    parts = [words(p) for p in re.split(r"\.\.\.|…", quote)]
    parts = [p for p in parts if p]
    if not parts:
        return False
    return all(_best_alignment(p, t) >= len(p) - len(p) // 6 for p in parts)


# "I'll say more about that later", "we still need to talk about X": the speaker defers the
# topic. The model often calls that 'mentioned' (🟡); it is 'announced_for_later' (⏳).
# Deciding something later ("müssen wir noch entscheiden") is left out on purpose: a point
# like "Next step: decision by Friday" can be delivered exactly that way.
_LATER_DE = r"(später|nachher|gleich noch|zum schluss|am ende\b(?!\s+(des|der|dieses|diesen|vom|von|im)\b))"
_DEFER = [
    # German: "dazu sage ich später noch etwas", "das kommt ganz am Ende", "darauf komme ich
    # nachher zurück", "über X müssen wir noch reden", "mehr dazu später"
    rf"\b(sage|sagen|erzähle|erzählen|spreche|sprechen|komme)\b[^.!?]{{0,50}}\b{_LATER_DE}",
    r"\b(das|dazu|darauf|davon|darüber)\s+(kommt|komme ich|kommen wir|sage ich|spreche ich|erzähle ich)\b"
    rf"[^.!?]{{0,25}}\b{_LATER_DE}",
    r"\bmehr\s+(dazu|darüber)\s+(später|nachher|gleich|am ende)\b",
    r"\bnoch\b[^.!?]{0,60}\b(reden|sprechen|besprechen|unterhalten|diskutieren)\b",
    # English: "I'll come back to that later", "more on that later", "we still need to talk about X"
    r"\b(i'?ll|we'?ll|i will|we will|let me|let's|i'm going to|we're going to)\b[^.!?]{0,40}"
    r"\b(talk|say|speak|come back|get back|get to|cover|discuss)\b[^.!?]{0,40}"
    r"\b(later|in a moment|at the end|afterwards)\b",
    r"\bmore\s+(on|about)\s+(that|this|it)\s+(later|in a moment|at the end)\b",
    r"\bstill\s+(need|have|want|got)\s+to\s+(talk|discuss|speak|cover|go over)\b",
]
_DEFER_RE = re.compile("|".join(f"(?:{p})" for p in _DEFER), re.IGNORECASE)


def sentence_of(quote, text):
    """The sentence of `text` the quote comes from (most of its words; ties: the latest)."""
    sentences = [x for x in re.split(r"(?<=[.!?…])\s+", text) if x.strip()]
    if not sentences:
        return ""
    qw = set(words(quote))
    return max(reversed(sentences), key=lambda x: len(qw & set(words(x))))


def defers(quote, text):
    """True if the sentence the quote comes from puts the topic off until later."""
    return bool(_DEFER_RE.search(sentence_of(quote, text))) if quote.strip() else False


def judge_candidates(status, result, text, window):
    """Which points move forward after one judge answer. A quote that is not in the
    transcript counts as nothing; a status never moves backwards.
    Returns [(key, new_status, quote, index in window of the sentence the quote came from)]."""
    out = []
    for k, r in result.items():
        if k not in status or not isinstance(r, dict):
            continue
        st, q = r.get("status", "not_addressed"), r.get("quote", "") or ""
        if st not in RANK:
            continue
        if st != "not_addressed" and not quote_is_real(q, text):
            st = "not_addressed"
        if st in ("mentioned", "explained") and defers(q, text):
            st = "announced_for_later"
        if RANK[st] > RANK[status[k]["status"]]:
            qw = set(words(q))
            i = max(range(len(window)), key=lambda j: (len(qw & set(words(window[j]["text"]))), j))  # ties: latest
            out.append((k, st, q, i))
    return out


# ---------------------------------------------------------------- implementation
class OllamaJudge:
    def __init__(self, ollama: Ollama):
        self.ollama = ollama

    async def judge(self, points, transcript):
        item = {
            "type": "object",
            "properties": {"quote": {"type": "string"}, "status": {"type": "string", "enum": list(RANK)}},
            "required": ["quote", "status"],
        }
        schema = {"type": "object", "properties": {k: item for k in points}, "required": list(points)}
        return await self.ollama.chat_json(judge_prompt(points, transcript), schema)

    async def verify(self, point, context):
        """Second, narrow check before a point turns green - the broad pass over-ticks."""
        prompt = (
            f"Talking point: {point}\n\nWhat the speaker said: {context}\n\n"
            "Did the speaker actually deliver the content of this talking point - its specific facts, "
            "numbers or decision - possibly in other words or another language? Naming the topic, or "
            "saying it still needs to be discussed, is 'no'. Answer yes or no."
        )
        schema = {
            "type": "object",
            "properties": {"answer": {"type": "string", "enum": ["yes", "no"]}},
            "required": ["answer"],
        }
        return (await self.ollama.chat_json(prompt, schema, timeout=60)).get("answer") == "yes"
