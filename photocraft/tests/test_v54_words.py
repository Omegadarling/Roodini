"""What the setup, its small window and the guide say: every sentence here once said something that was not so."""

import sys
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]
import test_setup_run as r  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_engine,
    canvas_save,
    canvas_start,
    first_window,
    install,
    outcome,
    try_out,
    versions,
    wevisone,
)
from roodini_photocraft import setup_words as w  # noqa: E402
from test_setup_words import texts  # noqa: E402

from roodini.setup_state import ENGINE  # noqa: E402

GUIDE = (ROOT / "photocraft" / "README.md").read_text("utf-8")


class Sentences(unittest.TestCase):
    def test_the_icon_that_goes_on(self):
        for key, text in texts():
            self.assertNotIn("open PhotoCraft again", text, key)
        self.assertIn(install.WINDOWS_NAME, " ".join(w.S["still"].lines))
        self.assertIn(install.WINDOWS_NAME, " ".join(w.S["getting"].lines))

    def test_no_bare_blank_in_the_first_window(self):
        for key in ("offline", "busy"):
            for done, words in (("0 MB", "stopped."), ("477 MB", "stopped. The 477 MB you have are kept.")):
                line = first_window.page(key, host="github.com", at="20:15", done=done).lines[0]
                self.assertTrue(line.endswith(words), line)

    def test_nothing_comes_back_without_a_press(self):
        self.assertNotIn("Roodini puts it back", " ".join(w.S["taken"].lines))

    def test_no_name_that_stands_nowhere(self):
        for text in (*(t for _k, t in texts()), canvas_start.LOADS_IT, outcome.ENGINE_COMES):
            self.assertNotIn("Computer bar", text)

    def test_the_guide_names_what_the_card_names(self):
        for line in [x for x in GUIDE.splitlines() if "smeared" in x and "One result" not in x]:
            self.assertIn(w.ABILITY["people"], line)
            self.assertIn("Set up Roodini", line)
            self.assertNotIn("Get it", line)
        self.assertRegex(GUIDE, r"(?m)^\| \*\*Part\*\* \|")
        for part in ("small", "people", "select", "change"):
            self.assertIn(f"**{w.ABILITY[part]}** is", GUIDE)

    def test_what_is_kept(self):
        """What the card "Done" said once is a line after every Keep now (canvas_save.kept)."""
        self.assertNotIn("own_done", w.S)
        self.assertEqual(f"{canvas_save.UNCHANGED} {canvas_save.NOT_YET}",
                         "Your photo file is as it was. The new version is not saved yet.")
        self.assertIn("not saved", canvas_save.NO_FILE_YET)

    def test_a_part_that_is_not_here_does_not_work(self):
        self.assertNotIn("works", w.STATE["slow"])

    def test_what_to_do_if_it_is_not_found(self):
        said = " ".join(w.S["comfy_app"].lines)
        self.assertNotIn("Roodini finds it by itself", said)
        self.assertTrue(any(b[1] in said for b in (*w.S["comfy_app"].more, *w.S["comfy_app"].links)), said)

    def test_what_an_artist_reads_after_the_update(self):
        lines = versions.news((ROOT / "photocraft" / "CHANGELOG.md").read_text("utf-8"), "0.54.0", "0.53.0")
        self.assertEqual(len(lines), 3)
        self.assertIn("Set up Roodini", lines[0])
        self.assertFalse(any("One download for Windows" in x for x in lines))

    def test_where_photocraft_is_not(self):
        self.assertNotIn("The programs go into", " ".join(w.S["what"].lines))

    def test_one_name(self):
        self.assertEqual(canvas_engine.SETUP_HERE, canvas_start.ENGINE_SETTINGS.rstrip("…"))
        self.assertNotIn("Set up this computer", GUIDE)


class OnTheCard(r.World):
    def test_a_pause_that_is_closed(self):
        setup = self.begin(lesson="")
        setup.lesson("sky", "done")
        setup.open()
        self.key(setup)
        self.press(setup, "pause")
        self.press(setup, "close")
        said = setup.notice()
        time.sleep(0.2)
        self.key(setup)
        self.assertTrue(self.stored().paused)
        self.assertNotIn("by itself", said)
        self.assertIn("Go on", said)
        # and a card that is closed while it runs says what is true then, also after the other
        self.press(setup, "go_on")
        setup.wish.hidden = False
        setup.opened = False
        self.key(setup)
        if setup.view() is not None:
            self.press(setup, "close")

    def test_a_scanner(self):
        setup = self.begin()
        self.fails(ENGINE, "scanner", "x")
        setup.open()
        self.key(setup)
        for _ in range(4):
            time.sleep(0.1)
            self.key(setup)
        self.assertNotIn(ENGINE, self.queued())
        self.press(setup, "redo")
        self.key(setup)
        self.assertIn(ENGINE, self.queued())

    def test_the_card_on_nvidias_page(self):
        self.driver, self.facts = (566, 14), replace(self.facts, driver=(566, 14))
        setup = self.begin()
        self.engine(cpu=True, why="driver", device="cpu", driver="566.14")
        setup.open()
        self.key(setup)
        self.assertEqual(setup.view().key, "driver")
        self.assertIn("GeForce RTX", " ".join(setup.view().lines))
        setup.leave()
        later = self.make()
        later.start(0)
        later.open()
        self.key(later)
        self.key(later)
        self.assertIn("GeForce RTX", " ".join(later.view().lines))

    def test_rows_with_a_6_gb_card(self):
        self.facts = replace(self.facts, card="NVIDIA GeForce RTX 4050 Laptop GPU", vram=5.996)
        setup = self.begin()
        self.engine(memory=6140, device="cuda:0 NVIDIA GeForce RTX 4050 Laptop GPU : cudaMallocAsync")
        for m in (r.SMALL, r.SELECT_SMALL, r.CHANGE):
            self.model(m)
            setup.worked(m, 1.0)
        setup.open()
        self.key(setup)
        self.assertNotIn("works", self.rows(setup)["people"])


class AnOlderEngineOfRoodinis(r.Windows):
    """Whoever installed the engine with 0.47 or earlier has a ComfyUI before 0.45, which cannot run Select. Its version stands beside its
    main.py, and there is no note of the setup beside it."""

    def old_one(self, *models, folder=None):
        self.engine()
        for m in models:
            self.model(m)
        (self.comfy / "ComfyUI" / "comfyui_version.py").write_text('__version__ = "0.39.0"\n', encoding="utf-8")
        for p in self.place.glob("roodini-engine.json"):
            p.unlink()
        self.app.settings.comfy_dir = str(self.comfy)
        self.app._save_settings()
        for name in ("setup.json", "tasks-status.json"):
            (self.base / name).unlink(missing_ok=True)

    def test_its_card(self):
        self.old_one(r.SMALL, r.PEOPLE)
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        row = next(row for row in setup.view().rows if row[0] == "select")
        self.assertEqual(self.key(setup), "adopt")
        self.assertEqual(row[3][0], "service", "the way to a newer engine, and not a model that cannot work")
        self.assertIn("Repair", " ".join(setup.view().lines))
        self.press(setup, "get", "change")
        self.key(setup)
        setup.open()
        self.key(setup)
        self.assertNotIn(r.SELECT, self.queued())
        self.assertEqual(self.stored().not_planned.get("select"), "old")
        self.press(setup, "repair")
        self.key(setup)
        self.key(setup)
        self.assertIn(ENGINE, self.queued())
        (self.comfy / "ComfyUI" / "comfyui_version.py").write_text('__version__ = "0.45.0"\n', encoding="utf-8")
        self.engine()
        setup.open()
        self.key(setup)
        self.key(setup)
        self.assertEqual(next(row for row in setup.view().rows if row[0] == "select")[3][0], "get")

    def test_put_in_place_again_by_another_button(self):
        """ "Put it back" after a scanner took a file: the new engine can run Select as well."""
        self.old_one(r.SMALL, r.PEOPLE)
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        self.press(setup, "get", "change")
        self.key(setup)
        self.press(setup, "redo")
        self.key(setup)
        (self.comfy / "ComfyUI" / "comfyui_version.py").write_text('__version__ = "0.45.0"\n', encoding="utf-8")
        self.engine()
        setup.open()
        self.key(setup)
        self.key(setup)
        self.assertEqual(next(row for row in setup.view().rows if row[0] == "select")[3][0], "get")

    def test_on_a_computer_without_a_card(self):
        """A repair would not bring Select there: the card is what is missing, and says so."""
        self.facts = replace(self.facts, vendor="none", card="", vram=None, capability=None, driver=None)
        self.old_one(r.SMALL)
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        self.assertEqual(self.rows(setup)["select"], w.STATE["card"])
        self.assertNotIn("Repair the AI engine", " ".join(setup.view().lines))

    def test_with_selects_model_already_there(self):
        """0.48 to 0.53 let somebody load it although the engine was too old: the card says what helps."""
        self.old_one(r.SMALL, r.SELECT)
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        self.assertIn("Repair the AI engine", " ".join(setup.view().lines))

    def test_without_any_model(self):
        """The same engine and not one model: the question comes, and what it promises has to work."""
        self.old_one()
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        self.assertEqual(setup.view().key, "plan")
        self.press(setup, "start")
        self.key(setup)
        self.key(setup)
        self.assertIn(ENGINE, self.queued())

    def test_what_the_trial_and_select_say(self):
        self.assertEqual(try_out._reason(wevisone.SelectModelMissing("too old", wevisone.ENGINE)), "empty")
        self.old_one(r.SMALL, r.PEOPLE)
        told = outcome.explain(wevisone.SelectModelMissing("too old", wevisone.ENGINE), tool="select", app=self.app)
        self.assertNotIn("update_comfyui_stable.bat", told.text)
        theirs = SimpleNamespace(settings=SimpleNamespace(remote_fibo=False, comfy_dir=str(self.root / "mine")))
        self.assertIn(
            "update_comfyui_stable.bat",
            outcome.explain(wevisone.SelectModelMissing("too old", wevisone.ENGINE), tool="select", app=theirs).text,
        )


if __name__ == "__main__":
    unittest.main()
