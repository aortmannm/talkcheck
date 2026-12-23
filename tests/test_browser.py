"""The pages in a real Chromium with a fake microphone, on a phone profile and on desktop.

Run with `pytest -m browser`. The browser talks to the server through a TCP proxy that
can be cut, to play a WLAN dropout.
"""

import asyncio
import json
import threading
import time
import wave
from pathlib import Path

import pytest
from conftest import DATA, ORPHANS, services, settings, speech, wait_for

pytestmark = pytest.mark.browser
playwright_api = pytest.importorskip("playwright.sync_api")

POINTS = ["zwei komplette Arbeitstage", "Strecke jede Nacht", "Schulung der Kollegen"]


class Proxy:
    """TCP proxy in its own thread; cut() drops every connection and refuses new ones."""

    def __init__(self, target_port):
        self.target, self.up, self.writers = target_port, True, set()
        self.loop = asyncio.new_event_loop()
        started = threading.Event()

        def run():
            asyncio.set_event_loop(self.loop)
            srv = self.loop.run_until_complete(asyncio.start_server(self._client, "127.0.0.1", 0))
            self.port = srv.sockets[0].getsockname()[1]
            started.set()
            self.loop.run_forever()

        threading.Thread(target=run, daemon=True).start()
        started.wait(5)

    async def _client(self, r, w):
        if not self.up:
            w.transport.abort()
            return
        try:
            sr, sw = await asyncio.open_connection("127.0.0.1", self.target)
        except OSError:
            w.transport.abort()
            return
        self.writers.update([w, sw])

        async def pipe(a, b):
            try:
                while data := await a.read(65536):
                    b.write(data)
                    await b.drain()
            except Exception:
                pass
            finally:
                b.transport.abort()

        await asyncio.gather(pipe(r, sw), pipe(sr, w))

    def cut(self):
        def go():
            self.up = False
            for w in list(self.writers):
                w.transport.abort()
            self.writers.clear()

        self.loop.call_soon_threadsafe(go)

    def restore(self):
        self.up = True


@pytest.fixture(scope="module")
def mic_wav():
    p = DATA / "fake-mic.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(speech(60))
    return p


@pytest.fixture(scope="module")
def browser(mic_wav):
    if not (settings.web_dir / "200.html").exists():
        pytest.fail(f"no web build in {settings.web_dir}: run `npm ci && npm run build` in web/ first")
    with playwright_api.sync_playwright() as pw:
        b = pw.chromium.launch(
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-audio-capture={mic_wav}",
            ]
        )
        b.pw = pw
        yield b
        b.close()


@pytest.fixture
def proxy(app):
    return Proxy(app.port)


OPEN = []


@pytest.fixture(autouse=True)
def close_pages():
    """Each page is a browser context; close them after every test to keep memory low."""
    yield
    while OPEN:
        try:
            OPEN.pop().close()
        except Exception:
            pass


# Screen sizes the layout must handle: phones (Android, iPhone), a tablet, a desktop.
DEVICES = {
    "android": "Pixel 7",
    "iphone": "iPhone 13",
    "tablet": "iPad (gen 7)",
    "desktop": {"viewport": {"width": 1280, "height": 800}},
    "desktop_small": {"viewport": {"width": 1100, "height": 900}},
    "small_phone": {"viewport": {"width": 360, "height": 740}, "is_mobile": True, "has_touch": True},
}


def device(browser, name):
    d = DEVICES[name]
    kw = dict(browser.pw.devices[d]) if isinstance(d, str) else dict(d)
    kw.pop("default_browser_type", None)
    if browser.browser_type.name != "chromium":
        kw.pop("is_mobile", None)  # Firefox has no mobile mode; WebKit emulates it fine, but keep it simple
    return kw


def open_page(browser, url, phone=True, scheme="dark", init_script=None, device_name=None):
    kw = device(browser, device_name or ("android" if phone else "desktop_small"))
    perms = ["microphone"] if browser.browser_type.name == "chromium" else []
    ctx = browser.new_context(**kw, color_scheme=scheme, permissions=perms)
    OPEN.append(ctx)
    if init_script:
        ctx.add_init_script(init_script)
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.goto(url)
    wait_ready(page)
    return page


def wait_ready(page):
    """The pages are a single-page app: wait until it has started, not just until `load`."""
    page.wait_for_selector("html[data-ready]", state="attached")


def reload(page):
    page.reload()
    wait_ready(page)


def add_points(page, points):
    for p in points:
        page.fill("#addPoint", p)
        page.press("#addPoint", "Enter")


def answer(page, button):
    page.wait_for_selector("dialog.app-dialog[open]")
    page.click(f"dialog.app-dialog {button}")
    page.wait_for_selector("dialog.app-dialog[open]", state="detached")


def save_list(page, name):
    page.click("#saveList")
    page.wait_for_selector("dialog.app-dialog[open] #appDialogInput")
    page.fill("#appDialogInput", name)
    page.press("#appDialogInput", "Enter")  # Enter saves
    page.wait_for_selector("dialog.app-dialog[open]", state="detached")


def points_in_editor(page):
    return page.evaluate("talkcheck.points")


def start_talk(page, points=POINTS):
    add_points(page, points)
    page.click("#start")
    page.wait_for_function("document.querySelector('#barText').textContent === 'recording'", timeout=15000)


def stop_and_get_dialog(page):
    page.click("#stop")
    page.wait_for_selector("#keepDlg[open]", timeout=60000)


# ---------------------------------------------------------------- start screen


def test_point_editor_tab_adds_and_stays(browser, base):
    """Tab with text in the add field works like Enter; on an empty field Tab moves on."""
    page = open_page(browser, base + "/", phone=False)
    page.fill("#addPoint", "One")
    page.keyboard.press("Tab")
    page.keyboard.type("Two")
    page.keyboard.press("Tab")
    assert points_in_editor(page) == ["One", "Two"]
    assert page.evaluate("document.activeElement.id") == "addPoint"
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.id") != "addPoint"
    assert points_in_editor(page) == ["One", "Two"]


def test_point_editor(browser, base):
    page = open_page(browser, base + "/", phone=False)
    add_points(page, ["One: first", "Two: second"])
    page.fill("#addPoint", "")
    page.evaluate("""() => { const dt = new DataTransfer(); dt.setData('text/plain', '- Three: third\\n2. Four: fourth\\n');
                     document.querySelector('#addPoint').dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true})); }""")
    assert points_in_editor(page) == ["One: first", "Two: second", "Three: third", "Four: fourth"]
    # edit in place, remove with ×, drag the last one to the top
    page.locator("#plist .ptext").nth(1).fill("Two: changed")
    page.locator("#plist li").nth(2).locator("button").click()
    grip = page.locator("#plist li").nth(2).locator(".grip").bounding_box()
    top = page.locator("#plist li").nth(0).bounding_box()
    page.mouse.move(grip["x"] + 5, grip["y"] + 5)
    page.mouse.down()
    for y in range(int(grip["y"]), int(top["y"]) - 5, -8):
        page.mouse.move(grip["x"] + 5, y)
    # while dragging: the card is lifted and follows the pointer, its slot is marked
    page.wait_for_timeout(100)
    assert page.locator("#plist li.slot").count() == 1
    lifted = page.locator("#plist .pcard.lifted")
    assert lifted.count() == 1 and lifted.locator(".ptext").input_value() == "Four: fourth"
    assert abs(lifted.bounding_box()["y"] - page.locator("#plist li.slot").bounding_box()["y"]) > 2
    page.mouse.up()
    assert page.locator("#plist li.slot").count() == 0
    assert points_in_editor(page) == ["Four: fourth", "One: first", "Two: changed"]
    # keyboard: Alt+Down moves the point and keeps the focus on it
    page.locator("#plist .ptext").nth(0).focus()
    page.keyboard.press("Alt+ArrowDown")
    assert points_in_editor(page) == ["One: first", "Four: fourth", "Two: changed"]
    page.keyboard.press("Alt+ArrowUp")
    assert page.evaluate("document.activeElement.value") == "Four: fourth"
    reload(page)  # kept in the browser
    assert points_in_editor(page) == ["Four: fourth", "One: first", "Two: changed"]
    # saved lists: asked in the app, not with the browser's prompt()/confirm()
    page.on("dialog", lambda d: pytest.fail(f"browser dialog: {d.message}"))
    save_list(page, "Demo")
    page.locator("#plist li").nth(0).locator("button").click()
    page.click("#lists .name")
    answer(page, "#appDialogOk")  # "replace the current points?"
    assert points_in_editor(page) == ["Four: fourth", "One: first", "Two: changed"]
    page.click("#lists [data-del]")
    answer(page, "#appDialogCancel")  # cancelled: still there
    assert page.locator("#lists .chip").count() == 1
    page.click("#lists [data-del]")
    answer(page, "#appDialogOk")
    page.wait_for_function("document.querySelectorAll('#lists .chip').length === 0")
    assert services.lists.all() == []
    assert not page.errors


def test_new_list_empties_the_points_in_one_go(browser, base):
    """'New list' asks once, removes every point, survives a reload, keeps the saved lists;
    a talk started afterwards knows only the new points."""
    page = open_page(browser, base + "/", phone=False)
    page.on("dialog", lambda d: pytest.fail(f"browser dialog: {d.message}"))
    assert page.is_disabled("#newList")  # nothing to remove
    add_points(page, ["Alt: eins", "Alt: zwei", "Alt: drei"])
    save_list(page, "Alt")
    page.click("#newList")
    page.wait_for_selector("dialog.app-dialog[open]")
    assert "all 3 points" in page.inner_text("dialog.app-dialog")
    answer(page, "#appDialogCancel")  # cancelled: still there
    assert points_in_editor(page) == ["Alt: eins", "Alt: zwei", "Alt: drei"]
    page.click("#newList")
    answer(page, "#appDialogOk")
    assert points_in_editor(page) == []
    assert page.locator("#plist li").count() == 0
    assert page.is_disabled("#newList")
    reload(page)  # the empty list is kept
    assert points_in_editor(page) == []
    page.wait_for_selector("#lists .chip")
    assert [x["name"] for x in services.lists.all()] == ["Alt"]  # the saved list stays
    start_talk(page, POINTS[:2])
    page.wait_for_function("document.querySelectorAll('#points li').length === 2")
    time.sleep(2)
    stop_and_get_dialog(page)
    r = services.reports.load(page.evaluate("talkcheck.rec.id"))
    assert r["bullets"] == POINTS[:2]
    assert set(r["status"]) == {"b0", "b1"}
    assert not page.errors


def test_lists_import_export_and_target_length(browser, base, tmp_path):
    page = open_page(browser, base + "/", phone=False)
    page.set_input_files(
        "#importFile",
        files=[{"name": "Quartal.txt", "mimeType": "text/plain", "buffer": b"- A: eins\n- B: zwei\n"}],
    )
    page.wait_for_selector("#listNote")
    assert "1 list imported" in page.inner_text("#listNote")
    page.fill("#target", "12")
    page.press("#target", "Tab")
    page.click("#lists .name")  # load it (nothing to replace yet)
    assert points_in_editor(page) == ["A: eins", "B: zwei"]
    assert page.input_value("#target") == ""  # the imported list has no target
    page.fill("#target", "12")
    page.press("#target", "Tab")
    page.click("#saveList")  # saved again under its name, now with its target
    page.fill("#appDialogInput", "quartal")
    page.wait_for_function("document.querySelector('#appDialogOk').textContent.includes('Replace')")
    page.click("#appDialogOk")
    page.wait_for_selector("dialog.app-dialog[open]", state="detached")
    assert [(x["name"], x["target_min"]) for x in services.lists.all()] == [("quartal", 12)]  # one list, renamed
    with page.expect_download() as dl:
        page.click("#exportLists")
    data = json.loads(Path(dl.value.path()).read_text())
    assert data["format"] == "talkcheck-lists"
    assert data["lists"] == [{"name": "quartal", "points": ["A: eins", "B: zwei"], "target_min": 12}]
    # a bad file says why, and changes nothing
    page.set_input_files("#importFile", files=[{"name": "x.json", "mimeType": "application/json", "buffer": b"{nope"}])
    page.wait_for_function("document.querySelector('#listNote').textContent.includes('not valid JSON')")
    assert page.locator("#lists .chip").count() == 1
    assert not page.errors


def test_saved_lists_are_on_the_server_for_every_browser(browser, base):
    """Lists saved in one browser show up in another (another device) and after a reload;
    rename and delete go through the in-app dialog with the keyboard."""
    page = open_page(browser, base + "/", phone=False)
    add_points(page, ["Kosten: 5 Tage", "Risiko"])
    page.fill("#target", "20")
    page.press("#target", "Tab")
    save_list(page, "Quartal")
    other = open_page(browser, base + "/")  # a new context: no shared storage, like a phone
    other.wait_for_selector("#lists .chip")
    other.click("#lists .name")  # nothing to replace there: loads at once
    assert points_in_editor(other) == ["Kosten: 5 Tage", "Risiko"]
    assert other.input_value("#target") == "20"
    other.click("#lists .edit")
    other.wait_for_selector("#appDialogInput")
    assert other.evaluate("document.activeElement.id") == "appDialogInput"
    other.fill("#appDialogInput", "Q4 Bericht")
    other.keyboard.press("Enter")
    other.wait_for_function("document.querySelector('#lists .name').textContent === 'Q4 Bericht'")
    reload(page)
    page.wait_for_function("document.querySelector('#lists .name')?.textContent === 'Q4 Bericht'")
    page.click("#lists [data-del]")
    page.wait_for_selector("dialog.app-dialog[open]")
    page.keyboard.press("Escape")  # Esc cancels
    page.wait_for_selector("dialog.app-dialog[open]", state="detached")
    assert len(services.lists.all()) == 1
    assert not page.errors and not other.errors


def test_update_saves_back_to_the_loaded_or_last_saved_list(browser, base):
    """A loaded list is updated in place (no copy); "Save as list" offers its name; a list saved
    under a new name becomes the one "Update" writes to; a fresh list has no "Update"."""
    services.lists.create({"name": "Quartal", "points": ["Kosten: 5 Tage"], "target_min": None})
    page = open_page(browser, base + "/", phone=False)
    page.wait_for_selector("#lists .chip")
    assert page.locator("#updateList").count() == 0  # nothing loaded or saved yet
    page.click("#lists .name")
    assert page.inner_text("#updateList") == "⟳ Update “Quartal”"
    assert page.is_disabled("#updateList")  # nothing changed yet
    add_points(page, ["Risiko"])
    page.click("#updateList")
    page.wait_for_function("document.querySelector('#listNote')?.textContent.includes('updated')")
    assert [(x["name"], x["points"]) for x in services.lists.all()] == [("Quartal", ["Kosten: 5 Tage", "Risiko"])]
    assert page.is_disabled("#updateList")
    reload(page)  # still knows which list it is after a reload
    page.wait_for_selector("#updateList")
    # "Save as list" offers the loaded list's name, not the first point
    page.click("#saveList")
    page.wait_for_selector("dialog.app-dialog[open] #appDialogInput")
    assert page.input_value("#appDialogInput") == "Quartal"
    page.fill("#appDialogInput", "Kopie")
    page.press("#appDialogInput", "Enter")
    page.wait_for_selector("dialog.app-dialog[open]", state="detached")
    page.wait_for_function("document.querySelector('#updateList')?.textContent.includes('Kopie')")
    add_points(page, ["Nächster Schritt"])
    page.click("#updateList")
    page.wait_for_function("document.querySelector('#listNote')?.textContent.includes('“Kopie” updated')")
    saved = {x["name"]: x["points"] for x in services.lists.all()}
    assert saved == {"Quartal": ["Kosten: 5 Tage", "Risiko"], "Kopie": ["Kosten: 5 Tage", "Risiko", "Nächster Schritt"]}
    # all points removed: a new, unsaved list without "Update"; "Save as list" still works
    while page.locator("[aria-label^='Remove point']").count():
        page.locator("[aria-label^='Remove point']").first.click()
    page.wait_for_selector("#updateList", state="detached")
    add_points(page, ["Budget: 10k"])
    page.click("#saveList")
    page.wait_for_selector("dialog.app-dialog[open] #appDialogInput")
    assert page.input_value("#appDialogInput") == "Budget"
    page.press("#appDialogInput", "Enter")
    page.wait_for_selector("dialog.app-dialog[open]", state="detached")
    page.wait_for_function("document.querySelector('#updateList')?.textContent.includes('Budget')")
    assert len(services.lists.all()) == 3
    assert not page.errors


def test_lists_from_an_older_version_move_to_the_server_once(browser, base):
    services.lists.create({"name": "Demo", "points": ["x"], "target_min": None})
    old = [
        {"name": "Demo", "points": ["x"], "target_min": None},  # already on the server: not twice
        {"name": "Demo", "points": ["changed"]},  # same name, other points: kept as "Demo (2)"
        {"name": "Lokal", "points": ["a", "b"], "target_min": 15},
    ]
    script = f"if (!sessionStorage.seeded) {{ localStorage.setItem('lists', {json.dumps(json.dumps(old))}); sessionStorage.seeded = 1; }}"
    page = open_page(browser, base + "/", phone=False, init_script=script)
    page.wait_for_function("document.querySelectorAll('#lists .chip').length === 3")
    assert page.evaluate("localStorage.getItem('lists')") is None
    assert sorted(x["name"] for x in services.lists.all()) == ["Demo", "Demo (2)", "Lokal"]
    reload(page)  # nothing moves twice
    page.wait_for_selector("#lists .chip")
    assert len(services.lists.all()) == 3
    assert not page.errors


LONG = "Kosten " + "und Nutzen der Migration im Detail besprochen, " * 4 + "Donaudampfschifffahrtsgesellschaft" * 4


def assert_whole(page, selector, text):
    """The element shows the whole text: nothing scrolls sideways or is clipped, it grew in height."""
    el = page.locator(selector).first
    el.wait_for()
    measure = """e => ({ text: e.tagName === 'TEXTAREA' ? e.value : e.textContent, sw: e.scrollWidth, cw: e.clientWidth,
        sh: e.scrollHeight, ch: e.clientHeight, h: e.getBoundingClientRect().height, right: e.getBoundingClientRect().right })"""
    for _ in range(20):  # a field refits on the next frame
        got = el.evaluate(measure)
        if got["sh"] <= got["ch"] + 1:
            break
        page.wait_for_timeout(50)
    assert text in got["text"]
    assert got["sw"] <= got["cw"] + 1, f"{selector} overflows sideways: {got}"
    assert got["sh"] <= got["ch"] + 1, f"{selector} is cut off: {got}"
    assert got["h"] > 60, f"{selector} did not grow: {got}"
    assert got["right"] <= page.viewport_size["width"]
    assert page.evaluate("document.documentElement.scrollWidth") <= page.viewport_size["width"]


@pytest.mark.parametrize("name", ["small_phone", "tablet", "desktop"])
def test_a_long_point_is_shown_whole_everywhere(browser, base, name):
    page = open_page(browser, base + "/", device_name=name)
    add_points(page, [LONG, "Risiko"])
    assert_whole(page, "#plist .ptext", LONG)  # the editor
    page.set_viewport_size({"width": page.viewport_size["width"] - 40, "height": page.viewport_size["height"]})
    assert_whole(page, "#plist .ptext", LONG)  # still whole after the page got narrower
    page.click("#start")
    page.wait_for_function("document.querySelector('#barText').textContent === 'recording'", timeout=15000)
    assert_whole(page, "#points #b0 .pt", LONG)  # the live checklist
    page.click("#editPointsBtn")
    assert_whole(page, "#editPoints .ptext", LONG)  # editing during the talk
    page.click("#editCancel")
    time.sleep(4)  # some audio, so the talk is saved
    stop_and_get_dialog(page)
    sid = page.evaluate("talkcheck.rec.id")
    page.click('button[data-keep="text"]')
    page.goto(f"{base}/history/{sid}")
    wait_ready(page)
    assert_whole(page, "[data-testid=points-table] tbody tr td:nth-child(2)", LONG)  # history
    assert not page.errors


def test_a_long_list_name_wraps_in_its_chip(browser, base):
    services.lists.create({"name": "Sehr langer Name " + "X" * 40, "points": [LONG], "target_min": None})
    page = open_page(browser, base + "/", device_name="small_phone")
    page.wait_for_selector("#lists .chip")
    chip = page.locator("#lists .chip").first.evaluate(
        "e => ({ sw: e.scrollWidth, cw: e.clientWidth, right: e.getBoundingClientRect().right })"
    )
    assert chip["sw"] <= chip["cw"] + 1 and chip["right"] <= page.viewport_size["width"]


def test_timer_turns_red_over_the_planned_length(browser, base):
    page = open_page(browser, base + "/")
    page.fill("#target", "0.1")  # 6 s
    page.press("#target", "Tab")
    start_talk(page, POINTS[:1])
    page.wait_for_selector("#timer.warn", timeout=10000)
    page.wait_for_selector("#timer.over", timeout=10000)
    assert "over" in page.inner_text("#timer")
    page.click("#stop")
    page.wait_for_selector("#keepDlg[open]", timeout=60000)
    page.evaluate("localStorage.removeItem('target_min')")
    assert not page.errors


def test_language_choice_is_remembered(browser, base):
    page = open_page(browser, base + "/")
    page.click("#langSeg [data-l=en]")
    reload(page)
    assert page.get_attribute("#langSeg [data-l=en]", "class") == "on"
    page.click("#langSeg [data-l=de]")


def test_german_ui_follows_the_browser_and_can_be_switched(browser, base):
    ctx = browser.new_context(**device(browser, "android"), locale="de-DE")
    OPEN.append(ctx)
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.goto(base + "/")
    wait_ready(page)
    assert page.locator("h2").first.inner_text().lower() == "kernpunkte"
    assert page.evaluate("document.documentElement.lang") == "de"
    assert page.inner_text("#privacyNote").startswith("talkcheck nimmt dein Mikrofon auf")
    page.click("#uiLang")
    page.wait_for_function("document.querySelector('h2').textContent === 'Talking points'")
    reload(page)  # the choice is remembered
    assert page.locator("h2").first.inner_text().lower() == "talking points"
    assert "let them know first" in page.inner_text("#privacyNote")
    page.click("#uiLang")
    page.wait_for_function("document.querySelector('#barText').textContent.startsWith('Bereit')")
    assert not page.errors


ANDROID_MICS = """navigator.mediaDevices.enumerateDevices = async () => window.__devs ||= [
  {kind:'audioinput', deviceId:'a1', label:'Speakerphone'}, {kind:'audioinput', deviceId:'a2', label:'Headset earpiece'}];"""


def test_phone_hides_the_picker_for_its_one_built_in_mic(browser, base):
    page = open_page(browser, base + "/", init_script=ANDROID_MICS + "localStorage.setItem('mic','a1');")
    page.wait_for_selector("#micLabel", state="visible")
    assert not page.is_visible("#mic")
    level = page.evaluate("""new Promise(r => { let m = 0; const i = setInterval(() =>
        m = Math.max(m, parseFloat(document.querySelector('#meter > div').style.width) || 0), 50);
        setTimeout(() => { clearInterval(i); r(m); }, 1500); })""")
    assert level > 5  # the level meter moves
    page.evaluate(
        "window.__devs.push({kind:'audioinput', deviceId:'bt', label:'Headset (Bluetooth)'}); talkcheck.listMics()"
    )
    page.wait_for_selector("#mic", state="visible")
    assert "Headset (Bluetooth)" in page.inner_text("#mic")


def test_desktop_shows_the_picker_and_survives_a_missing_mic(browser, base):
    page = open_page(browser, base + "/", phone=False, init_script=ANDROID_MICS + "localStorage.setItem('mic','gone');")
    page.wait_for_selector("#mic", state="visible")
    page.wait_for_function("document.querySelector('#micNote').textContent.startsWith('Speak')")


def test_status_light_shows_a_busy_gpu(browser, base, stt):
    page = open_page(browser, base + "/")
    page.wait_for_function("document.querySelector('#barText').textContent.startsWith('Ready')")
    stt.fill_gpu()  # until free_gpu(); the page asks every 5 s
    page.wait_for_function("document.querySelector('#barText').textContent.startsWith('GPU busy')", timeout=12000)
    stt.free_gpu()
    page.wait_for_function("document.querySelector('#barText').textContent.startsWith('Ready')", timeout=15000)


# ---------------------------------------------------------------- a talk


def test_talk_survives_a_dropout_then_keep_text_only(browser, proxy):
    page = open_page(browser, f"http://127.0.0.1:{proxy.port}/")
    start_talk(page)
    t0 = time.time()
    time.sleep(6)
    proxy.cut()
    page.wait_for_selector("#net", state="visible", timeout=15000)
    assert "recording continues" in page.inner_text("#net")
    # on the phone the whole message is readable: wrapped, nothing cut off, no trailing "…"
    fits = page.evaluate(
        "(() => { const e = document.querySelector('#net'); const s = getComputedStyle(e);"
        " return e.scrollWidth <= e.clientWidth && e.scrollHeight <= e.clientHeight + 1"
        " && s.textOverflow !== 'ellipsis' && s.whiteSpace !== 'nowrap'; })()"
    )
    assert fits
    assert not page.inner_text("#net").rstrip().endswith("…")
    time.sleep(4)
    proxy.restore()
    page.wait_for_selector("#net", state="hidden", timeout=20000)
    time.sleep(3)
    stop_and_get_dialog(page)
    elapsed = time.time() - t0
    sid = page.evaluate("talkcheck.rec.id")
    r = services.reports.load(sid)
    assert len(r["reconnects"]) == 1
    assert abs(r["audio_s"] - elapsed) < 4  # recorded through the dropout, no gap
    page.click('button[data-keep="text"]')
    wait_for(lambda: not services.reports.load(sid)["has_audio"])
    page.wait_for_function("document.querySelector('#summary').textContent.includes('Write again')", timeout=30000)
    assert page.locator("#points li.explained").count() >= 1
    assert not page.errors


def test_discard_removes_everything(browser, base):
    page = open_page(browser, base + "/")
    start_talk(page, POINTS[:1])
    time.sleep(3)
    stop_and_get_dialog(page)
    sid = page.evaluate("talkcheck.rec.id")
    page.click('button[data-keep="none"]')
    wait_for(lambda: services.reports.load(sid) is None)
    page.wait_for_function("document.querySelector('#state').textContent.includes('discarded')")


def test_tick_by_hand_long_press_and_edit_points_live(browser, base):
    page = open_page(browser, base + "/")
    start_talk(page)
    page.click("#b2 .pt")  # never said: ticked by hand
    page.wait_for_selector("#b2.explained.manual")
    box = page.locator("#b0 .pt").bounding_box()
    page.mouse.move(box["x"] + 20, box["y"] + 20)
    page.mouse.down()
    page.wait_for_selector("#b0 .menu", timeout=3000)  # a long press opens all states
    page.mouse.up()
    assert page.locator("#b0.manual").count() == 0  # releasing the long press is not a tap
    page.click("#b0 .menu [data-s=mentioned]")
    page.wait_for_selector("#b0.mentioned.manual")
    page.click("#editPointsBtn")
    page.locator("#editPoints .ptext").nth(1).fill("Strecke jede Nacht, geändert")
    page.fill("#liveAddPoint", "Ein neuer Punkt")
    page.press("#liveAddPoint", "Enter")
    page.locator("#editPoints li").nth(0).locator("button").click()  # remove the first
    page.click("#editDone")
    page.wait_for_function("document.querySelectorAll('#points li').length === 3")
    page.wait_for_selector("#points li#b3")  # the server gave the new point its key
    time.sleep(2)
    stop_and_get_dialog(page)
    r = services.reports.load(page.evaluate("talkcheck.rec.id"))
    assert r["bullets"] == ["Strecke jede Nacht, geändert", POINTS[2], "Ein neuer Punkt"]
    assert r["status"]["b1"]["manual"] and r["status"]["b1"]["status"] == "explained"
    assert not page.errors


@pytest.mark.parametrize("name", ["small_phone", "desktop"])
def test_answers_are_typed_during_and_after_a_talk(browser, base, name):
    page = open_page(browser, base + "/", device_name=name)
    start_talk(page, [*POINTS[:2], "Wie gross ist das Team?"])
    page.click("#b2 .note")
    assert page.evaluate("document.activeElement.matches('#b2 textarea')")
    page.keyboard.type("Sechs Leute\nzwei remote", delay=60)  # status updates arrive meanwhile
    assert page.input_value("#b2 textarea") == "Sechs Leute\nzwei remote"
    page.wait_for_selector("#b2.explained.manual")
    page.click("#b1 .note")
    page.keyboard.press("Escape")  # nothing typed: the field goes away, the point stays open
    page.wait_for_selector("#b1 textarea", state="detached")
    assert page.locator("#b1.manual").count() == 0
    assert page.locator("#b2 textarea").evaluate("e => e.scrollHeight <= e.clientHeight + 1")  # grew with it
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    time.sleep(3)
    stop_and_get_dialog(page)
    sid = page.evaluate("talkcheck.rec.id")
    assert services.reports.load(sid)["answers"] == {"b2": "Sechs Leute\nzwei remote"}
    page.click('button[data-keep="text"]')
    page.fill("#b2 textarea", "Sieben Leute")  # still on the talk's page
    wait_for(lambda: services.reports.load(sid)["answers"] == {"b2": "Sieben Leute"})
    assert "Sieben Leute" in page.inner_text("[data-testid=points-table]")
    page.goto(f"{base}/history/{sid}")
    wait_ready(page)
    page.locator("[data-testid=points-table] textarea").nth(1).fill("Ja, nachts")
    wait_for(lambda: services.reports.load(sid)["answers"] == {"b1": "Ja, nachts", "b2": "Sieben Leute"})
    reload(page)
    page.wait_for_selector("[data-testid=points-table] textarea")
    assert page.locator("[data-testid=points-table] textarea").nth(1).input_value() == "Ja, nachts"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not page.errors


@pytest.mark.parametrize("name", ["small_phone", "desktop"])
def test_a_session_is_named_after_the_talk_and_in_the_history(browser, base, name):
    page = open_page(browser, base + "/", device_name=name)
    start_talk(page, POINTS[:1])
    time.sleep(3)
    stop_and_get_dialog(page)
    sid = page.evaluate("talkcheck.rec.id")
    page.fill("#keepName", "Gespräch Muster AG")
    page.click('button[data-keep="text"]')
    wait_for(lambda: services.reports.load(sid)["name"] == "Gespräch Muster AG")
    page.goto(f"{base}/history/{sid}")
    wait_ready(page)
    page.wait_for_selector("#name")
    assert page.input_value("#name") == "Gespräch Muster AG" and "Gespräch Muster AG" in page.title()
    # an unanswered point shows a field one can see, across the table
    field = page.locator("[data-testid=points-table] textarea").first
    assert field.evaluate("e => getComputedStyle(e).borderTopColor !== 'rgba(0, 0, 0, 0)'")
    assert field.evaluate("e => e.offsetWidth > 0.9 * e.closest('table').offsetWidth")
    page.fill("#name", "Zweites Gespräch")
    page.keyboard.press("Enter")
    wait_for(lambda: services.reports.load(sid)["name"] == "Zweites Gespräch")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(base + "/history")
    page.wait_for_selector(f".item .open[href$='{sid}'] >> text=Zweites Gespräch")
    page.fill("#q", "gesprach")  # the name is found and marked in the title
    page.wait_for_selector(f".item .open[href*='{sid}'] mark:text('Gespräch')")
    assert not page.errors


def forget(sid):
    """Like a server restart: the server no longer knows the talk. Its loops keep running
    until the test ends (the `app` fixture stops them), so they cannot take the fake
    Whisper's words or pause a summary in the next tests."""
    ORPHANS.append(services.live.pop(sid))


def test_lost_session_is_evaluated_from_the_browser_copy(browser, proxy):
    page = open_page(browser, f"http://127.0.0.1:{proxy.port}/")
    start_talk(page)
    time.sleep(5)
    proxy.cut()  # the server restarts and forgets the talk
    lost_id = page.evaluate("talkcheck.rec.id")
    forget(lost_id)
    proxy.restore()
    page.wait_for_selector("#lostUp", timeout=30000)
    page.click("#lostUp")
    stop = page.wait_for_selector("#keepDlg[open]", timeout=60000)
    assert stop
    new_id = page.evaluate("talkcheck.rec.id")
    r = services.reports.load(new_id)
    assert new_id != lost_id and r["mode"] == "upload" and r["audio_s"] >= 4
    page.click('button[data-keep="none"]')


def test_unfinished_recording_is_offered_after_a_reload(browser, base):
    page = open_page(browser, base + "/")
    start_talk(page, POINTS[:1])
    time.sleep(4)
    sid = page.evaluate("talkcheck.rec.id")
    reload(page)  # tab crashed or closed mid-talk
    banner = page.wait_for_selector("#unfinished .banner", timeout=10000)
    assert "Unfinished recording" in banner.inner_text()
    forget(sid)
    page.click("#unfinished .banner button.primary")
    page.wait_for_selector("#keepDlg[open]", timeout=60000)
    page.click('button[data-keep="none"]')
    reload(page)
    assert page.locator("#unfinished .banner").count() == 0


# ---------------------------------------------------------------- history


def test_history_list_search_detail_delete(browser, base):
    page = open_page(browser, base + "/")
    start_talk(page, POINTS[:1])
    time.sleep(5)
    stop_and_get_dialog(page)
    sid = page.evaluate("talkcheck.rec.id")
    page.click('button[data-keep="all"]')
    page.goto(base + "/history")
    page.wait_for_selector(".item")
    page.fill("#q", "usammen")  # part of a word is enough
    page.wait_for_selector(f".item .hit[href*='{sid}'] mark")
    page.wait_for_url("**/history?q=usammen")
    reload(page)  # the search survives
    page.click(f".item .hit[href*='{sid}'][href*='hit=transcript']")
    page.wait_for_selector("#transcript p")
    # the match is highlighted, on screen, and the audio waits there
    page.wait_for_function("CSS.highlights.get('find-current')?.size === 1")
    assert page.evaluate("[...CSS.highlights.get('find-current')][0].toString()") == "usammen"
    page.wait_for_selector("#summary")  # arrives later, above the transcript
    time.sleep(0.5)
    assert page.evaluate(
        "(() => { const r = [...CSS.highlights.get('find-current')][0].getBoundingClientRect();"
        " return r.top >= 0 && r.bottom <= innerHeight; })()"
    )
    at = float(page.url.split("at=")[1])
    assert page.evaluate("document.querySelector('#player').currentTime") == pytest.approx(at, abs=0.1)
    assert page.locator("[data-testid=find] .count").inner_text().startswith("1 of ")
    page.click("#findNext")
    page.click("#findClear")
    page.wait_for_selector("[data-testid=find]", state="detached")
    assert page.evaluate("CSS.highlights.get('find').size + CSS.highlights.get('find-current').size") == 0
    page.wait_for_url(f"{base}/history/{sid}")  # the search is gone from the address, too
    assert page.is_visible("#player")
    page.click("#transcript a[data-t]")  # jump into the audio
    page.once("dialog", lambda d: d.accept())
    page.click("#del")
    page.wait_for_url(base + "/history")
    assert services.reports.load(sid) is None


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_pages_render_in_both_colour_schemes(browser, base, scheme, tmp_path):
    for path in ["/", "/history"]:
        page = open_page(browser, base + path, scheme=scheme)
        page.wait_for_load_state("networkidle")
        bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
        assert bg == ("rgb(15, 18, 22)" if scheme == "dark" else "rgb(244, 245, 247)")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")  # no sideways scrolling
        page.screenshot(path=tmp_path / f"{scheme}{path.replace('/', '_')}.png", full_page=True)
        assert not page.errors


# ---------------------------------------------------------------- layouts


@pytest.mark.parametrize("name", ["android", "iphone", "tablet", "desktop"])
def test_layout_fits_every_screen(browser, base, name, tmp_path):
    """No sideways scrolling, the action bar on screen, two columns from 640 px."""
    page = open_page(browser, base + "/", device_name=name)
    add_points(page, ["Kosten: fünf Personentage"])
    width = page.evaluate("innerWidth")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    bar = page.locator(".actionbar").bounding_box()
    assert bar["y"] + bar["height"] <= page.evaluate("innerHeight") + 1
    left = page.locator("#setup .points").bounding_box()
    right = page.locator("#setup .side").bounding_box()
    two_columns = right["x"] > left["x"] + left["width"] - 1
    assert two_columns == (width >= 640), (width, left, right)
    page.screenshot(path=tmp_path / f"{name}.png", full_page=True)
    history = open_page(browser, base + "/history", device_name=name)
    assert history.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not page.errors and not history.errors


def left_edges(page, selectors):
    return {s: round(page.locator(s).first.bounding_box()["x"]) for s in selectors}


@pytest.mark.parametrize("name", ["small_phone", "tablet", "desktop"])
def test_page_frame_lines_up(browser, base, name):
    """Header, content and action bar share one frame; on Live the transcript card starts level
    with the first point; the history header fits a small phone in German, too."""
    page = open_page(browser, base + "/", device_name=name)
    start_talk(page, POINTS[:2])
    edges = left_edges(page, ["header .brand", "#live .top", "#points li", ".actionbar .status"])
    assert len(set(edges.values())) == 1, edges
    assert edges["header .brand"] >= 16
    if page.evaluate("innerWidth") >= 640:
        first = page.locator("#points li").first.bounding_box()
        side = page.locator("#live details.side").bounding_box()
        assert abs(first["y"] - side["y"]) <= 1, (first, side)
        right = page.locator("header .nav").last.bounding_box()
        assert abs((right["x"] + right["width"]) - (side["x"] + side["width"])) <= 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for lang in ("en", "de"):
        history = open_page(browser, base + "/history", device_name=name)
        if history.evaluate("document.documentElement.lang") != lang:
            history.click("#uiLang")
        assert history.evaluate("document.documentElement.scrollWidth <= innerWidth"), lang
        assert history.locator("header a[href='/']").last.is_visible()
    assert not page.errors


@pytest.mark.parametrize("name", ["android", "tablet", "desktop"])
def test_live_transcript_stays_open_newest_first(browser, base, name):
    """#20: the transcript box keeps the speaker's choice through updates; newest text on top."""
    page = open_page(browser, base + "/", device_name=name)
    start_talk(page, POINTS[:1])
    box = page.locator("#live details.side")
    if not box.evaluate("d => d.open"):
        page.click("#live details.side summary")
    page.wait_for_function("document.querySelectorAll('#transcript p').length >= 3", timeout=30000)
    assert box.evaluate("d => d.open")
    starts = page.eval_on_selector_all(
        "#transcript p", "ps => ps.map(p => p.textContent.match(/\\[(\\d+):(\\d+)\\]/)).map(m => +m[1] * 60 + +m[2])"
    )
    assert starts == sorted(starts, reverse=True), starts
    t = page.locator("#transcript").bounding_box()
    assert t["height"] <= page.evaluate("innerHeight") * 0.75
    if page.evaluate("innerWidth") < 640:
        assert t["height"] <= 201, t  # short box on a phone, the points stay in view
    # It follows the newest line; once the speaker scrolls down it keeps their place.
    tr = page.locator("#transcript")
    tr.evaluate("e => { e.style.maxHeight = '40px' }")  # overflow sooner than the fake speaks
    page.wait_for_function(
        "(e => e.scrollHeight > e.clientHeight + 60)(document.querySelector('#transcript'))", timeout=30000
    )
    assert tr.evaluate("e => e.scrollTop") == 0
    page.wait_for_selector("#transcript.more")  # hidden older lines: the bottom fades out
    tr.evaluate("e => { e.scrollTop = e.scrollHeight }")
    page.wait_for_selector("#transcript:not(.more)")
    tr.evaluate("e => { e.scrollTop = 40 }")
    where = (
        "t => [...document.querySelectorAll('#transcript p')].find(p => p.textContent === t).getBoundingClientRect().top"
        " - document.querySelector('#transcript').getBoundingClientRect().top"
    )
    line = tr.evaluate("e => e.querySelectorAll('p')[1].textContent")
    y = page.evaluate(where, line)
    n = page.locator("#transcript p").count()
    page.wait_for_function(f"document.querySelectorAll('#transcript p').length > {n}", timeout=30000)
    assert tr.evaluate("e => e.scrollTop") > 40
    assert abs(page.evaluate(where, line) - y) <= 2
    tr.evaluate("e => { e.scrollTop = 0; e.style.maxHeight = '' }")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#live details.side summary")  # closed stays closed, too
    n = page.locator("#transcript p").count()
    page.wait_for_function(f"document.querySelectorAll('#transcript p').length > {n}", timeout=30000)
    assert not box.evaluate("d => d.open")
    assert not page.errors


@pytest.mark.parametrize("w,h", [(1280, 650), (1366, 768), (1920, 1080)])
def test_live_transcript_fits_above_action_bar(browser, base, w, h):
    """A long transcript beside the points stays a box of at most 500 px that ends above the
    action bar, so its newest and oldest lines are reachable without scrolling the page."""
    page = open_page(browser, base + "/", device_name="desktop")
    page.set_viewport_size({"width": w, "height": h})
    start_talk(page, POINTS[:3])
    if not page.locator("#live details.side").evaluate("d => d.open"):
        page.click("#live details.side summary")
    page.evaluate(  # stand-in lines: the fake speaks too slowly to fill the box
        "() => { const t = document.querySelector('#transcript');"
        " for (let i = 0; i < 60; i++) t.append(Object.assign(document.createElement('p'), {textContent: 'Zeile ' + i})); }"
    )
    r = page.evaluate(
        "() => ({card: document.querySelector('#live details.side').getBoundingClientRect().bottom,"
        " box: document.querySelector('#transcript').getBoundingClientRect().height,"
        " bar: document.querySelector('.actionbar').getBoundingClientRect().top})"
    )
    assert r["box"] <= 500, r
    assert r["card"] <= r["bar"] - 8, r
    assert not page.errors


def test_live_transcript_phone_sideways(browser, base):
    """A phone held sideways gets the side-by-side layout but little height: the box keeps 200 px."""
    page = open_page(browser, base + "/", device_name="android")
    page.set_viewport_size({"width": 850, "height": 390})
    start_talk(page, POINTS[:3])
    if not page.locator("#live details.side").evaluate("d => d.open"):
        page.click("#live details.side summary")
    page.evaluate(
        "() => { const t = document.querySelector('#transcript');"
        " for (let i = 0; i < 60; i++) t.append(Object.assign(document.createElement('p'), {textContent: 'Zeile ' + i})); }"
    )
    assert abs(page.locator("#transcript").bounding_box()["height"] - 200) <= 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not page.errors


# ---------------------------------------------------------------- WebKit (Safari, every browser on iOS)


@pytest.fixture(scope="module")
def webkit(browser):
    """WebKit from the same Playwright instance (a second one cannot run in this thread)."""
    try:
        b = browser.pw.webkit.launch()
    except Exception as e:  # missing system libraries; CI installs them with --with-deps
        pytest.fail(
            f"WebKit does not start here ({str(e).splitlines()[0]}); run `playwright install --with-deps webkit`"
        )
    b.pw = browser.pw
    yield b
    b.close()


@pytest.mark.webkit
def test_webkit_rehearsal_flow(webkit, base, mic_wav):
    """The main flow without a microphone (WebKit has no fake one): a recording at full speed."""
    page = open_page(webkit, base + "/", device_name="iphone")
    add_points(page, POINTS[:2])
    page.click("#testBox summary")
    page.set_input_files("#file", str(mic_wav))
    page.click("#speedSeg [data-s='20']")
    page.click("#startFile")
    page.wait_for_selector("#keepDlg[open]", timeout=90000)
    sid = page.evaluate("talkcheck.rec.id")
    assert services.reports.load(sid)["mode"] == "file"
    page.click('button[data-keep="none"]')
    page.wait_for_function("document.querySelector('#state').textContent.includes('discarded')")
    history = open_page(webkit, base + "/history", device_name="tablet")
    assert history.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not page.errors and not history.errors


@pytest.fixture(scope="module")
def firefox(browser):
    """Firefox from the same Playwright instance, with a fake microphone that needs no prompt."""
    try:
        b = browser.pw.firefox.launch(
            firefox_user_prefs={"media.navigator.streams.fake": True, "media.navigator.permission.disabled": True}
        )
    except Exception as e:  # missing system libraries; CI installs them with --with-deps
        pytest.fail(
            f"Firefox does not start here ({str(e).splitlines()[0]}); run `playwright install --with-deps firefox`"
        )
    b.pw = browser.pw
    yield b
    b.close()


@pytest.mark.firefox
def test_firefox_rehearsal_tick_by_hand_and_history(firefox, base, mic_wav):
    """Firefox: a recording played in at full speed, a point ticked by hand, keep text, history.
    (The live microphone is not tested here: headless Firefox in CI never starts an
    AudioContext - it stays "suspended" without an audio device - so that is left to a
    real device.)"""
    page = open_page(firefox, base + "/", phone=False)
    add_points(page, POINTS[:2])
    page.click("#testBox summary")
    page.set_input_files("#file", str(mic_wav))
    page.click("#speedSeg [data-s='4']")
    page.click("#startFile")
    page.wait_for_selector("#b1 .pt:not([disabled])", timeout=15000)
    page.click("#b1 .pt")
    page.wait_for_selector("#b1.explained.manual")
    page.wait_for_selector("#keepDlg[open]", timeout=90000)
    sid = page.evaluate("talkcheck.rec.id")
    r = services.reports.load(sid)
    assert r["mode"] == "file" and r["audio_s"] > 2 and r["status"]["b1"]["manual"]
    page.click('button[data-keep="text"]')
    wait_for(lambda: not services.reports.load(sid)["has_audio"])
    history = open_page(firefox, base + f"/history/{sid}", phone=False)
    history.wait_for_selector("[data-testid=points-table]")
    assert not page.errors and not history.errors
