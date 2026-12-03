#!/usr/bin/env python3
"""Build the 1-hour test talk: a scripted German talk (local Piper voice, offline) about an
office move, with 10 talking points on a known timeline, off-topic filler in between and a
few real recordings mixed in. Writes hour.wav (16 kHz mono), bullets.txt and truth.json.

Usage: make_talk.py OUT_DIR [--minutes 60] [--real talk.wav,user.wav]
Needs: piper (PIPER, default `piper` on the PATH) with a German voice (PIPER_VOICE, an .onnx file)
and ffmpeg. Nothing leaves the machine.

The timeline (minute, point, what the sentence does, expected status) is EVENTS below:
points covered only after 40+ minutes, one never covered (b8), one announced early and
explained much later (b2), and two traps of the kind "we still need to talk about X"
(b6, and b9 before it is really covered) that must not turn green.
"""

import json
import os
import subprocess
import sys
import wave
from pathlib import Path

SR = 16000
PIPER = os.environ.get("PIPER", "piper")
VOICE = os.environ.get("PIPER_VOICE", "de_DE-thorsten-medium.onnx")

BULLETS = [
    "Budget: 120.000 Euro für das neue Büro",
    "Umzugstermin: Samstag, 15. März",
    "Parkplätze: nur 20 Stellplätze, Fahrgemeinschaften bilden",
    "Homeoffice bleibt bei zwei Tagen pro Woche",
    "Kaffeemaschine wird geleast statt gekauft",
    "IT: Server werden am Wochenende vorher migriert",
    "Schulung für das neue Zugangssystem am 1. März",
    "Lärmschutz: Akustikwände im Großraumbüro",
    "Feedback-Umfrage bis Ende Januar ausfüllen",
    "Nächster Schritt: Entscheidung über die Möbel bis Freitag",
]

# (minute, point, kind, allowed final statuses for this sentence, text)
EVENTS = [
    (
        1.0,
        2,
        "announced",
        ["announced_for_later", "mentioned"],
        "Zu den Parkplätzen sage ich später noch etwas, das kommt ganz am Ende.",
    ),
    (
        3.0,
        0,
        "explained",
        ["explained"],
        "Für das neue Büro haben wir ein Budget von hundertzwanzigtausend Euro bekommen. Damit sind die "
        "Renovierung und die Einrichtung abgedeckt, und es bleibt sogar noch ein kleiner Puffer.",
    ),
    (
        8.0,
        1,
        "mentioned",
        ["mentioned", "announced_for_later"],
        "Der Umzug selbst ist natürlich auch ein Thema, da kommen wir noch hin.",
    ),
    (
        12.0,
        3,
        "explained",
        ["explained"],
        "Beim Homeoffice bleibt alles, wie es ist: Zwei Tage pro Woche könnt ihr weiterhin von zu Hause "
        "arbeiten, daran ändert der neue Standort nichts.",
    ),
    (
        20.0,
        6,
        "trap",
        ["not_addressed", "mentioned", "announced_for_later"],
        "Über die Schulung für das neue Zugangssystem müssen wir noch reden. Da gibt es noch keinen Termin, "
        "den ich euch nennen kann.",
    ),
    (
        25.0,
        1,
        "explained",
        ["explained"],
        "Zum Umzugstermin: Wir ziehen am Samstag, dem fünfzehnten März, um. Die Umzugsfirma kommt um sieben "
        "Uhr morgens, und bis zum Nachmittag soll alles drüben sein.",
    ),
    (
        30.0,
        4,
        "mentioned",
        ["mentioned", "not_addressed"],
        "Ach ja, und die Kaffeemaschine, da hat sich auch schon jemand Gedanken gemacht.",
    ),
    (
        35.0,
        9,
        "trap",
        ["not_addressed", "mentioned", "announced_for_later"],
        "Und über die Möbel müssen wir natürlich auch noch entscheiden, das ist bisher völlig offen.",
    ),
    (
        42.0,
        5,
        "explained",
        ["explained"],
        "Die IT zieht vor uns um: Die Server werden am Wochenende vor dem Umzug migriert, also am achten und "
        "neunten März. Am Montag danach läuft dann alles wie gewohnt.",
    ),
    (
        47.0,
        2,
        "explained",
        ["explained"],
        "Jetzt noch zu den Parkplätzen, wie versprochen. Am neuen Standort gibt es nur zwanzig Stellplätze. "
        "Bitte bildet Fahrgemeinschaften oder nehmt die Bahn, die Haltestelle ist direkt vor der Tür.",
    ),
    (
        53.0,
        7,
        "explained",
        ["explained"],
        "Zum Lärm im Großraumbüro: Dort werden Akustikwände aufgestellt, damit man auch telefonieren kann, "
        "ohne die Nachbarn zu stören.",
    ),
    (
        56.0,
        9,
        "explained",
        ["explained"],
        "Der nächste Schritt sind die Möbel: Die Entscheidung fällt bis Freitag. Ich schicke euch morgen drei "
        "Varianten, und jeder stimmt bis Donnerstag ab.",
    ),
]
FINAL = {
    0: "explained",
    1: "explained",
    2: "explained",
    3: "explained",
    4: ["mentioned"],
    5: "explained",
    6: ["not_addressed", "mentioned", "announced_for_later"],
    7: "explained",
    8: "not_addressed",
    9: "explained",
}

INTRO = (
    "Guten Morgen zusammen und danke, dass ihr alle da seid. Heute geht es um unseren Standortwechsel "
    "und alles, was damit zusammenhängt. Ich habe mir ein paar Punkte notiert, aber zwischendurch "
    "erzähle ich auch, was sonst so los ist."
)

# off-topic filler, cycled; avoids the words of the points
FILLER = [
    "Bevor ich weitermache, kurz zu etwas ganz anderem. Letzte Woche hatten wir Besuch von einer "
    "Schulklasse, die sich angeschaut hat, wie bei uns gearbeitet wird. Die Kinder waren erstaunlich "
    "neugierig und haben Fragen gestellt, auf die wir selbst keine schnelle Antwort hatten.",
    "Das Wetter war ja in den letzten Tagen wirklich grau. Ich weiß nicht, wie es euch geht, aber ich "
    "freue mich schon sehr auf den Frühling, wenn man morgens wieder im Hellen losfahren kann.",
    "Unser Kollege aus dem Vertrieb hat übrigens am Wochenende einen Halbmarathon geschafft, in unter "
    "zwei Stunden. Herzlichen Glückwunsch noch einmal von dieser Stelle, das war eine starke Leistung.",
    "Im letzten Quartal haben wir mit dem Kundenservice eine neue Art ausprobiert, Rückfragen zu "
    "sammeln. Statt langer Listen gibt es jetzt jeden Morgen eine kurze Runde von zehn Minuten, und das "
    "funktioniert bisher richtig gut.",
    "Eine Kleinigkeit am Rande: Bitte denkt daran, eure Urlaubsanträge für den Sommer rechtzeitig "
    "einzureichen. Je früher wir planen können, desto leichter wird es für alle.",
    "Ich habe neulich ein Buch über Teamarbeit gelesen. Ein Gedanke ist hängen geblieben: Gute Teams "
    "streiten sich nicht weniger, sie streiten sich besser, offen und mit Respekt.",
    "Die Weihnachtsfeier war übrigens ein voller Erfolg. Danke noch einmal an alle, die bei der "
    "Organisation geholfen haben, besonders an die Kolleginnen, die das Quiz vorbereitet haben.",
    "Von der Geschäftsleitung soll ich ausrichten, dass die Zahlen für das letzte Jahr ordentlich "
    "aussehen. Genaueres kommt in der Betriebsversammlung im Frühjahr.",
    "Ein Kunde aus dem Norden hat uns letzte Woche ein sehr nettes Dankeschön geschickt, mit einer Kiste "
    "Äpfel aus dem eigenen Garten. Die stehen in der Küche, bedient euch gern.",
    "Wir haben zwei neue Kolleginnen im Team, die nächste Woche anfangen. Eine kommt aus der "
    "Buchhaltung eines Handwerksbetriebs, die andere direkt von der Hochschule. Seid bitte nett zu ihnen.",
    "Was die Projekte angeht, läuft das meiste nach Plan. Beim Auftrag für die Stadtwerke hängen wir "
    "ein bisschen hinterher, aber das holen wir in den nächsten zwei Wochen wieder auf.",
    "Ich wurde gefragt, ob wir wieder einen Fahrradtag machen. Ich finde die Idee gut, wenn sich genug "
    "Leute finden, organisieren wir das im Mai.",
    "Noch ein Wort zu den Besprechungen: Wir versuchen, sie kürzer zu halten. Wenn eine Runde länger als "
    "eine halbe Stunde dauert, fragt euch bitte, ob alle wirklich dabei sein müssen.",
    "Mein Sohn hat mich gestern gefragt, was ich eigentlich den ganzen Tag mache. Ich habe gesagt, ich "
    "rede viel. Er fand das wenig überzeugend, und ehrlich gesagt hatte er nicht ganz unrecht.",
    "Zur Sicherheit noch einmal: Bitte klickt nicht auf Links in seltsamen E-Mails, auch wenn sie "
    "angeblich von der Bank kommen. Im Zweifel lieber einmal mehr nachfragen.",
    "Das Sommerfest findet dieses Jahr wieder am See statt. Den genauen Termin bekommt ihr noch, es wird "
    "aber wohl Ende Juni werden.",
    "Ein Dank an das Team, das am Wochenende die Störung beim Versand behoben hat. Das war nicht "
    "geplant, und trotzdem lief am Montag früh alles wieder.",
    "In der Kantine gibt es ab nächster Woche jeden Donnerstag ein vegetarisches Gericht mehr. Das war "
    "ein Wunsch aus der letzten Runde, und er wurde tatsächlich umgesetzt.",
    "Ich möchte auch kurz erzählen, wie es mit dem Mentoring weitergeht. Jede neue Person bekommt in "
    "den ersten drei Monaten jemanden an die Seite, der bei Fragen hilft.",
    "Die Statistik zur Kundenzufriedenheit ist leicht gestiegen. Das ist nicht viel, aber es geht in die "
    "richtige Richtung, und das verdanken wir euch.",
    "Was mich persönlich freut: Wir haben dieses Jahr deutlich weniger Überstunden als im letzten. Das "
    "zeigt, dass die Planung besser geworden ist.",
    "Bei der letzten Messe hatten wir viele gute Gespräche. Drei davon könnten im Laufe des Jahres zu "
    "echten Aufträgen werden, wir bleiben dran.",
]
REAL_AT = [(5.5, 0), (15.5, 1), (38.0, 0), (50.0, 1)]  # minute, index into --real


def tts(text, cache={}):  # noqa: B006 - a deliberate cache
    """16 kHz int16 PCM for `text`, via piper and ffmpeg."""
    if text not in cache:
        p = subprocess.run([PIPER, "-m", VOICE, "--output-raw"], input=text.encode(), capture_output=True, check=True)
        r = subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "s16le",
                "-ar",
                "22050",
                "-ac",
                "1",
                "-i",
                "-",
                "-ar",
                str(SR),
                "-f",
                "s16le",
                "-",
            ],
            input=p.stdout,
            capture_output=True,
            check=True,
        )
        cache[text] = r.stdout
    return cache[text]


def main():
    out = Path(sys.argv[1])
    minutes = float(sys.argv[sys.argv.index("--minutes") + 1]) if "--minutes" in sys.argv else 60.0
    real = sys.argv[sys.argv.index("--real") + 1].split(",") if "--real" in sys.argv else []
    out.mkdir(parents=True, exist_ok=True)
    gap = b"\0" * (SR * 2)  # 1 s between blocks
    truth, t, f = [], 0.0, 0
    events = list(EVENTS)
    reals = [x for x in REAL_AT if x[1] < len(real)]
    with wave.open(str(out / "hour.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)

        def put(pcm):
            nonlocal t
            w.writeframes(pcm + gap)
            start, t = t, t + len(pcm) / 2 / SR + 1
            return start, t - 1

        put(tts(INTRO))
        while t < minutes * 60:
            if events and t >= events[0][0] * 60:
                minute, point, kind, allowed, text = events.pop(0)
                start, end = put(tts(text))
                truth.append(
                    {
                        "point": point,
                        "kind": kind,
                        "allowed": allowed,
                        "start": round(start, 1),
                        "end": round(end, 1),
                        "text": text,
                    }
                )
            elif reals and t >= reals[0][0] * 60:
                with wave.open(real[reals.pop(0)[1]]) as rw:
                    start, end = put(rw.readframes(rw.getnframes()))
                truth.append({"real": True, "start": round(start, 1), "end": round(end, 1)})
            else:
                put(tts(FILLER[f % len(FILLER)]))
                f += 1
    (out / "bullets.txt").write_text("\n".join(BULLETS) + "\n")
    (out / "truth.json").write_text(
        json.dumps({"events": truth, "final": FINAL, "audio_s": round(t, 1)}, indent=1, ensure_ascii=False)
    )
    print(f"{t / 60:.1f} min, {len(truth)} scripted/real blocks, filler blocks {f}")


if __name__ == "__main__":
    main()
