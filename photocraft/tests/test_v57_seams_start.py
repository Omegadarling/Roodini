# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57.0 read once more after its packages were joined: the start, the setup, waiting, an update, and whether the words are true.
Each test stands for one fault that was found. No PhotoCraft, no engine, no network."""

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

from roodini_photocraft import __version__, versions  # noqa: E402

GUIDE = (ROOT / "photocraft" / "README.md").read_text(encoding="utf-8")
CHANGES = (ROOT / "photocraft" / "CHANGELOG.md").read_text(encoding="utf-8")


def press_save_and_close(folder, seconds, how):
    """In a process of its own: the real card and the real end of Roodini (__main__._start, Bar.run), with a stand-in PhotoCraft. Save is
    pressed for a file that takes ``seconds`` to be made, and then PhotoCraft is closed, or Update now is pressed (``how``)."""
    import test_canvas_save as saves
    from PIL import Image
    from roodini_photocraft import __main__ as start
    from roodini_photocraft import bar, canvas_update, menu, save_picture, service, updates, web

    rig = saves.Rig()
    rig.setUp()
    photo, encode = Path(folder) / "Lake.jpg", save_picture.encode
    Image.new("RGB", (32, 24), "green").save(photo)
    rig.ready = replace(rig.ready, photo=photo)
    rig.service.engine_has_work.return_value = False
    rig.service.app.server.task_worker_alive.return_value = False
    card = rig.card()
    save_picture.encode = lambda *what: time.sleep(float(seconds)) or encode(*what)
    card.go.invoke()

    profile = Path(folder).parent / "profile"
    (profile / "exchange").mkdir(parents=True)
    client = SimpleNamespace(port=48911, on_wait=None, alive=lambda: how != "closed")

    def begins(*_args, **_more):
        if how == "update":
            why = canvas_update.not_now(rig.ws)
            if why:
                print("the update waits:", why)
                time.sleep(float(seconds) + 1)
            rig.service.updates.leaving = "update"
        return rig.bar

    stands_in = {(start, "port_open"): lambda *_a: True, (start, "attach"): lambda *_a: (client, profile / "exchange", ""),
                 (start, "_photocraft_at"): lambda *_a: 0, (start, "_start_editor_watch"): Mock(), (start, "still_to_do"): lambda _s: False,
                 (service, "Service"): lambda *_a: rig.service, (menu, "Watcher"): Mock(), (web, "Api"): Mock(),
                 (web, "serve"): lambda *_a: (Mock(), "http://127.0.0.1:9/?key=k"), (bar, "Bar"): begins,
                 (updates, "place"): lambda: updates.Place(Path(folder).parent / "home" / "app")}
    for (where, name), value in stands_in.items():
        patch.object(where, name, value).start()
    patch.object(updates.Updates, "hand_over", return_value=False).start()
    args = argparse.Namespace(port=48911, web_port=0, files=[], from_setup=False, no_bar=False, page=False, photocraft=None)
    print("it ended with", start._start(args, profile, profile / "exchange", ["photocraft"]))


def update_and_hide():
    """In a process of its own: a photo has made room for the toolbar, Roodini ends for its update and comes back in the same PhotoCraft
    with the same settings, as updates.py has it, and is hidden then. Prints how large the photo was at first, and at the end."""
    import test_make_room as rooms
    from roodini_photocraft import bar as bars
    from roodini_photocraft import ui

    rig = rooms.WithAPhoto()
    rig.setUp()
    before, zooms = rig.fixture.bar, [rig.editor.lay["zoom"]]
    rig.look(2)
    zooms.append(rig.editor.lay["zoom"])
    rig.service.updates.leaving = "update"
    before.run(lambda: False)
    rig.service.leave_view()
    ui.forget()
    now = rig.fixture.bar = bars.Bar(rig.service, before.watcher, "", before.settings_file.parent)
    now.root.winfo_pointerxy = lambda: (-9999, -9999)
    now.call_soon = lambda fn, *args: fn(*args)
    rig.ws = now.canvas_bars
    rig.look(3)
    now.hide()
    rig.look(5)
    print("zooms", *zooms, rig.editor.lay["zoom"])


def alone(what, *words):
    """``what`` of this file in a process of its own: what it has printed."""
    code = f"import sys; sys.path.insert(0, sys.argv[1]); import {Path(__file__).stem} as t; t.{what}(*sys.argv[2:])"
    run = subprocess.run([sys.executable, "-B", "-c", code, str(Path(__file__).parent), *map(str, words)], capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=120, stdin=subprocess.DEVNULL,
                         env={**os.environ, "ROODINI_NO_BROWSER": "1", "ROODINI_NO_UPDATES": "1", "PYTHONIOENCODING": "utf-8"})
    return run.stdout, run.stderr[-3000:]


class ASaveThatIsNotFinished(unittest.TestCase):
    """Save a picture… writes the file on a thread that ends with Roodini, and Roodini ends with PhotoCraft."""

    def folder_after(self, seconds, how):
        with tempfile.TemporaryDirectory(prefix="roodini Łucja ", ignore_cleanup_errors=True) as root:
            folder = Path(root) / "Holiday"
            folder.mkdir()
            said, wrong = alone("press_save_and_close", folder, seconds, how)
            self.assertIn("it ended with 0", said, wrong)
            return sorted(p.name for p in folder.iterdir())

    def test_photocraft_is_closed_while_the_file_is_written(self):
        """The card said "Saving…", PhotoCraft was closed without saving, and there was no file. A PNG of 24 megapixels takes some seconds."""
        self.assertEqual(self.folder_after(0, "closed"), ["Lake edited.jpg", "Lake.jpg"], "a file that is ready at once is there")
        self.assertEqual(self.folder_after(4, "closed"), ["Lake edited.jpg", "Lake.jpg"])

    def test_update_now_while_the_file_is_written(self):
        """Update now waits for a job and for results, and not for the person's own file."""
        self.assertEqual(self.folder_after(4, "update"), ["Lake edited.jpg", "Lake.jpg"])


class AfterAnUpdate(unittest.TestCase):
    def test_the_photo_gets_its_size_back(self):
        """"A photo that had made room for the toolbar gets its size back" when Roodini is hidden: not once Roodini has come back from an
        update, for the new one does not know that the view is not the person's own."""
        said, wrong = alone("update_and_hide")
        self.assertIn("zooms", said, wrong)
        first, made_room, at_the_end = map(float, said.rpartition("zooms")[2].split()[:3])
        self.assertLess(made_room, first)
        self.assertGreaterEqual(at_the_end, 0.99 * first)


class WhatOnlyWindowsHas(unittest.TestCase):
    """make_room, strokes and gray_strip know PhotoCraft's window and the way of the pointer on Windows alone."""

    @contextmanager
    def rig(self, kind):
        """The bar of another test, over its stand-in PhotoCraft."""
        found = kind()
        self.addCleanup(found.doCleanups)
        found.setUp()
        yield found
        found.tearDown()
        found.doCleanups()  # before the next one: both have the same pictures by name

    def test_what_is_new_is_true_on_a_mac_and_on_linux(self):
        """The first line of What is new in 0.57.0 after the update: "The toolbar stays where you put it, and your photo makes room for it."
        On a Mac and on Linux no photo ever does."""
        import test_make_room as rooms

        moved = {}
        for system, tied in (("Windows", True), ("a Mac or Linux", False)):
            with self.rig(rooms.WithAPhoto) as rig:
                rig.fixture.bar.tied, rig.ws.last_layout = tied, None
                moved[system] = bool(rig.look(3))
        self.assertTrue(moved["Windows"])
        promised = [line for line in versions.news(versions.changelog(), __version__, "0.56.1") if "makes room" in line and "Windows" not in line]
        if not moved["a Mac or Linux"]:
            self.assertEqual(promised, [])

    def test_the_guide_and_the_change_log_say_so(self):
        """PhotoCraft's own strip over the photo, and a ring that has filled itself: Roodini notices both on Windows alone."""
        import test_v57_next as steps
        from roodini_photocraft import gray_strip, make_room, next_step

        offered = {}
        for system, tied in (("Windows", True), ("a Mac or Linux", False)):
            with self.rig(steps.TheGrayStrip) as rig:
                rig.bar.tied, rig.ws.room = tied, make_room.Room(rig.ws)
                rig.paint((450, 250, 90, 90))
                offered[system] = rig.lies(600, 500, 860, 536) == gray_strip.OVER
        self.assertTrue(offered["Windows"])
        self.assertEqual(next_step.RING, "Only the ring")
        for text, words, there in ((GUIDE, "Roodini offers once to hide it", offered["a Mac or Linux"]), (CHANGES, "**Only the ring**: PhotoCraft", False)):
            with self.subTest(words):
                self.assertEqual([line for line in text.splitlines() if words in line and "Windows" not in line and not there], [])


class TheWay(unittest.TestCase):
    """Where the guide and the change log send somebody."""

    def test_to_settings(self):
        """Save a picture… has come between the computer's name and the sliders."""
        import test_canvas_save as saves

        rig = saves.Rig()
        self.addCleanup(rig.doCleanups)
        rig.setUp()
        spots = sorted((hit[0], hit[4]) for hit in rig.ws.strips["engine"].hits)
        after_the_name = [action for _x, action in spots if action != "engine"]
        rig.tearDown()
        section = GUIDE.partition("\n## Settings\n")[2].partition("\n## ")[0]
        if "beside the computer’s name" in section:
            self.assertEqual(after_the_name[0], "settings", "the button beside the computer's name")

    def test_the_first_entry_in_settings(self):
        """"Save a picture… stands first in Settings", and twenty lines above it: "In Settings, Interface size is the first entry"."""
        import test_canvas_save as saves

        rig = saves.Rig()
        self.addCleanup(rig.doCleanups)
        rig.setUp()
        rig.ws.panel("settings")
        size_is_first = rig.ws.side.first() is rig.ws.side.interface_size
        rig.tearDown()
        self.assertTrue(size_is_first)
        self.assertEqual([line for line in CHANGES.splitlines() if "**Save a picture…**" in line and "stands first in **Settings**" in line], [])


class TheNewSize(unittest.TestCase):
    """The green line on the card of Expand has got the name of the shape at its end, and is as narrow as before."""

    def test_all_of_it_is_seen(self):
        """Shape, As it is, a quarter larger: "4080 × 3072   →   5100 × 3840 px · abo", and that is the end of it."""
        import tkinter.font as tkfont

        import test_v52_show as show

        rig = show.Rig()
        self.addCleanup(rig.doCleanups)
        rig.setUp()
        self.assertTrue(rig.ws.navigate("expand"))
        for camera, photo in (("a Pixel", (4080, 3072)), ("a Galaxy", (4000, 2252)), ("a Nikon", (6016, 4016))):
            rig.pc.update(document={"name": "Lake.jpg", "width": photo[0], "height": photo[1]}, documentKey=camera)
            rig.ws.sync()
            panel = rig.ws.main.cleanup.__self__
            panel.take_shape("original")
            rig.bar.root.update_idletasks()
            label = panel.size_label
            text, font = label["text"], tkfont.Font(root=rig.bar.root, font=label["font"])
            seen = max(n for n in range(len(text) + 1) if font.measure(text[:n]) <= label.winfo_reqwidth())
            with self.subTest(camera):
                self.assertIn(" px", text)
                if label.winfo_reqheight() < 1.5 * font.metrics("linespace"):  # else it goes on in a second line
                    self.assertEqual(text[:seen], text)
        del panel, label
        rig.tearDown()


class WhatIsSaid(unittest.TestCase):
    def test_what_more_says_of_a_method(self):
        """"+ More says which one is too large or too small for your marking". It says that the place is too large for a method, or not
        plain, and never that anything is too small."""
        from roodini_photocraft import repair_fit

        reasons = [value for name, value in vars(repair_fit).items() if name.isupper() and isinstance(value, str)]
        if not any("too small" in reason for reason in reasons):
            self.assertEqual([line for line in CHANGES.splitlines() if "**+ More** says" in line and "too small" in line], [], reasons)

    def test_who_puts_a_cut_out_last(self):
        """It is Roodini (service, added), not the editor."""
        text = (ROOT / "docs" / "photocraft-models.md").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"PhotoCraft puts such a result last", text))

    def test_what_an_update_keeps(self):
        """"About 60 MB, twice after an update": nearly all of that is Python, and an update keeps the program alone."""
        sys.path.insert(0, str(ROOT / "tools"))
        self.addCleanup(sys.path.remove, str(ROOT / "tools"))
        import make_photocraft_zip as downloads

        program = sum(path.stat().st_size for path, _name in downloads.files(ROOT)) / 1e6
        for said in re.findall(r"About (\d+) MB, twice after an update", GUIDE):
            self.assertGreater(program, 0.8 * int(said), f"{program:.0f} MB of {said} are kept twice")


if __name__ == "__main__":
    unittest.main()
