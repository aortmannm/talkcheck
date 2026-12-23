"""Search text: what counts as a match, and the excerpts shown for a session. Pure, no I/O.

A query is words and "phrases"; a session matches if it contains all of them, anywhere, also
inside longer words ("kosten" finds "Personalkosten"). Case, accents and umlaut dots do not
matter. The browser marks the matches itself (`web/src/lib/core/search.ts`): both sides must
read a query alike, `tests/search_cases.json` checks them.
"""

import re
import unicodedata
from bisect import bisect_right

MAX_HITS = 3  # excerpts per session
_BEFORE, _AFTER = 50, 110  # characters of an excerpt around its first match
_QUOTES = str.maketrans(dict.fromkeys("„“”«»", '"'))
_TOKEN = re.compile(r'"([^"]*)"|([^\s"]+)')


def fold(text: str) -> str:
    """Lower case without accents: "Größe" -> "grosse"."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def terms(query: str) -> list[str]:
    """The folded words and phrases of a query. A single letter is ignored: it is a word being typed."""
    out = []
    for phrase, word in _TOKEN.findall(query.translate(_QUOTES)):
        t = " ".join(fold(phrase or word).split())
        if (len(t) > 1 or t.isdigit()) and t not in out:
            out.append(t)
    return out


def fields(r: dict) -> list[dict]:
    """The searchable texts of a report. `starts`: [offset in text, seconds] of each transcript segment."""
    out = [{"where": "name", "text": r.get("name", "")}]
    out += [{"where": "point", "text": b} for b in r.get("bullets", [])]
    out += [{"where": "answer", "text": a} for a in r.get("answers", {}).values()]
    pieces, starts, n = [], [], 0
    for s in r.get("segments", []):
        if piece := " ".join(s["text"].split()):
            starts.append([n, s["start"]])
            pieces.append(piece)
            n += len(piece) + 1
    out.append({"where": "transcript", "text": " ".join(pieces), "starts": starts})
    if r.get("summary_state") == "done":
        out.append({"where": "summary", "text": re.sub(r"[#*]+", "", r.get("summary") or "")})
    for f in out:
        f["text"] = " ".join(f["text"].split())  # the transcript already is, so `starts` holds
        f["folded"] = fold(f["text"])
    return [f for f in out if f["text"]]


def _origin(text: str, pos: int) -> int:
    """A position in the folded text -> the position in the text ("ß" folds to two letters)."""
    odd = {c: len(fold(c)) - 1 for c in set(text) if len(fold(c)) != 1}
    shift = 0
    if odd:
        for m in re.finditer("[" + re.escape("".join(odd)) + "]", text):
            if m.start() + shift >= pos:
                break
            shift += odd[m.group()]
    return pos - shift


def _excerpt(text: str, at: int) -> str:
    a, b = max(0, at - _BEFORE), min(len(text), at + _AFTER)
    if a:  # start and end at a word
        a = text.find(" ", a, at) + 1 or a
    if b < len(text):
        cut = text.rfind(" ", at, b)
        b = cut if cut > at else b
    return ("… " if a else "") + text[a:b] + (" …" if b < len(text) else "")


def find(fields_: list[dict], words: list[str], limit: int = MAX_HITS) -> tuple[list[dict], int]:
    """The best excerpts in reading order, and how many matches there are in all.

    Matches close together share an excerpt. Excerpts are picked so that every word of the
    query is seen if possible, then those with most of the words, then the earliest."""
    groups, total = [], 0
    for f in fields_:
        if f["where"] == "name":  # the list shows it whole, as the session's title
            continue
        found = sorted((m.start(), w) for w in words for m in re.finditer(re.escape(w), f["folded"]))
        total += len(found)
        own: list[tuple[int, set, int]] = []
        for pos, w in found:
            if own and pos + len(w) <= own[-1][0] + _AFTER * 3 // 4:
                own[-1] = (own[-1][0], own[-1][1] | {w}, own[-1][2] + 1)
            else:
                own.append((pos, {w}, 1))
        groups += [(f, *g) for g in own]
    picked, seen = [], set()
    while len(picked) < min(limit, len(groups)):
        best = max(
            (i for i in range(len(groups)) if i not in picked),
            key=lambda i: (len(groups[i][2] - seen), len(groups[i][2]), -i),
        )
        picked.append(best)
        seen |= groups[best][2]
    hits, shown = [], 0
    for i in sorted(picked):
        f, pos, _, n = groups[i]
        at = _origin(f["text"], pos)
        hit = {"where": f["where"], "text": _excerpt(f["text"], at), "at": None}
        if starts := f.get("starts"):
            hit["at"] = starts[bisect_right(starts, at, key=lambda s: s[0]) - 1][1]
        hits.append(hit)
        shown += n
    return hits, total - shown
