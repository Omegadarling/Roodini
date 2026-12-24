"""The worker of the setup: a task from before the setup, GIMP's window during a break, and folders that are links."""
import os
import sys
import tempfile
import time
import types
import unittest
import unittest.mock
from pathlib import Path

from roodini import comfy_setup, downloads, engine_folder, engine_removal, setup_state
from roodini.config import engine_state
from roodini.setup_state import Wish
from roodini.shared_files import read_json, write_json
from tests import setup_world as sw


def junction(link, target):
    import _winapi
    link.parent.mkdir(parents=True, exist_ok=True)
    target.mkdir(parents=True, exist_ok=True)
    _winapi.CreateJunction(str(target), str(link))


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.stock = sw.make_stock(Path(cls.tmp.name) / "stock")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def folder(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        return Path(folder.name).resolve()

    def stage(self, **k):
        real = sw.World.add_parts
        for patch in (unittest.mock.patch.object(sw.World, "add_parts", lambda *a, fetch_once=None, **m: real(*a, fetch_once=fetch_once, **m)),
                      unittest.mock.patch.object(comfy_setup, "_has_a_card_for", lambda _b: False)):
            patch.start()
            self.addCleanup(patch.stop)
        return sw.Stage(self, self.stock, self.folder(), **k)

    def old_task(self, s, **k):
        """As App.queue_comfy_setup of 0.53 puts it there."""
        s.queue({"id": "100-setup_comfy", "type": "setup_comfy", "install_dir": str(s.place), "cpu": False, "older_gpu": False, "amd": False, **k})

    def answer(self, s, way):
        s.wish = Wish(made=time.time(), way=way, engine_dir=str(s.place) if way == "here" else "", build="nvidia" if way == "here" else "")
        s.wish.save(s.base)


class AnOldTask(Case):
    def test_every_answer_of_the_setup_ends_it(self):
        for way in ("none", "paid", "computer", "theirs", "here"):
            with self.subTest(way):
                s = self.stage(rate=2, models=())
                self.old_task(s)
                self.answer(s, way)
                write_json(s.base / "config.json", {"comfy_dir": "D:/AI/ComfyUI_windows_portable"})  # hers, or whatever is used now
                s.wish.paused = way == "here"
                s.wish.save(s.base)
                s.start()
                time.sleep(2.5)
                sent, config = s.line.sent, read_json(s.base / "config.json").get("comfy_dir")
                s.close()
                self.assertEqual((sent, config), (0, "D:/AI/ComfyUI_windows_portable"), "2 GB, and the tools work with another ComfyUI from the next start on")

    def test_it_runs_when_the_answer_comes(self):
        """The old download goes on after the update, as was asked for in 0.53. In the middle of it "Set it up" is pressed."""
        s = self.stage(rate=3, models=(sw.LAMA,))
        (s.base / setup_state.WISH_FILE).unlink()
        self.old_task(s)
        s.start()
        end = time.monotonic() + 20
        while s.line.sent < 400_000 and time.monotonic() < end:
            time.sleep(0.02)
        self.assertGreater(s.line.sent, 0, "nobody was asked yet: it goes on as it was wanted")
        s.wish = Wish(made=time.time(), engine_dir=str(s.place), build="nvidia", models=[sw.LAMA])
        s.wish.save(s.base)
        s.until(sw.finished, 60)
        once = sum(s.world.facts[n][0] for n in (sw.ARCHIVE, sw.LAMA))
        self.assertLess(s.line.sent, 1.2 * once)
        self.assertEqual([p.name for p in (s.base / "tasks").glob("*.json")], [])

    def test_gimps_own_goes_on(self):
        """A profile without a setup: GIMP's."""
        s = self.stage(models=())
        (s.base / setup_state.WISH_FILE).unlink()
        s.host.leave()
        self.old_task(s)
        s.start()
        end = time.monotonic() + 40
        while engine_state(s.place).get("step") != "done" and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(engine_state(s.place).get("step"), "done")

    def test_after_closing_the_question_it_goes_on(self):
        """The cross on the question is no answer: what was asked for in 0.53 is still wanted."""
        s = self.stage(models=())
        Wish(made=0.0, hidden=True).save(s.base)
        self.old_task(s)
        s.start()
        end = time.monotonic() + 40
        while engine_state(s.place).get("step") != "done" and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(engine_state(s.place).get("step"), "done")


def gimps_words():
    gi, repo = types.ModuleType("gi"), types.ModuleType("gi.repository")
    gi.require_version = lambda *_: None
    repo.GLib, repo.Gtk = types.SimpleNamespace(), types.SimpleNamespace(Dialog=object, Window=object)
    gi.repository = repo
    with unittest.mock.patch.dict(sys.modules, {"gi": gi, "gi.repository": repo}):
        from roodini import ui_setup
    return ui_setup.progress_text


class GimpsWindow(Case):
    def follow(self, s, seconds, seen):
        words, end = gimps_words(), time.monotonic() + seconds
        while time.monotonic() < end and not (seen and seen[-1].startswith("finished")):
            now, done = s.current(), (s.status().get("history") or [])[:1]
            if now or done:  # else the worker has not begun yet
                text = words(now)[1] if now else "finished: " + ", ".join(f"{h['state']}" for h in done)
                if seen[-1:] != [text]:
                    seen.append(text)
            time.sleep(0.05)

    def test_break_and_on_it_goes(self):
        for patch in (unittest.mock.patch.object(downloads, "PAUSES", (0.1, 0.2, 0.3, 0.5)), unittest.mock.patch.object(downloads, "NOT_TOLD", 0.2)):
            patch.start()
            self.addCleanup(patch.stop)
        s = self.stage(rate=0.2, models=())  # slow: a busy computer must not have it all before the break
        s.host.leave()
        (s.base / setup_state.WISH_FILE).unlink()
        self.old_task(s)
        s.start()
        seen = []
        self.follow(s, 0.8, seen)
        s.line.down = True
        end = time.monotonic() + 40  # a busy computer needs longer than five seconds to notice
        while not any("onnection" in t for t in seen) and time.monotonic() < end:
            self.follow(s, 1, seen)
        broken = len(seen)
        s.line.down, s.line.rate = False, 2 * sw.MB
        self.follow(s, 60, seen)
        [k for i, k in enumerate([t.split(":")[0] for t in seen]) if i == 0 or k != [t.split(":")[0] for t in seen][i - 1]]
        self.assertTrue(any("onnection" in t for t in seen[:broken]), "not a word about the line")
        after = seen[broken:]
        self.assertTrue(any(t.startswith("Downloading ComfyUI") for t in after) or after[-1].startswith("finished"), after)
        self.assertEqual(seen[-1], "finished: done")
        self.assertFalse(any("onnection" in t for t in after[1:]), "it still speaks of the break")


@unittest.skipUnless(os.name == "nt", "junctions")
class Links(Case):
    def test_file_of_hers_behind_the_link(self):
        """models/checkpoints leads to a folder she shares with another program, and a file of hers has the name of one of Roodini's."""
        s = self.stage(own=False, models=(sw.LAMA, sw.DREAM))
        shared = s.base.parents[1] / "shared"
        link = s.comfy / "ComfyUI" / "models" / "checkpoints"
        junction(link, shared)
        (shared / f"{sw.LAMA}.safetensors").write_bytes(b"hers")
        (shared / "another.safetensors").write_bytes(b"hers too")
        s.start()
        items = s.until(lambda i: all(x.state in ("done", "failed") for x in i.values()), 40)
        self.assertEqual((shared / f"{sw.LAMA}.safetensors").read_bytes(), b"hers")
        self.assertEqual((shared / "another.safetensors").read_bytes(), b"hers too")
        self.assertEqual((items[sw.LAMA].why, items[sw.DREAM].state), ("exists", "done"))

    def test_link_inside_that_leads_out_of_everything(self):
        """The shipped names cannot climb out by themselves."""
        for bad in ("../x.safetensors", "/x", "C:/x", "a//b", "a/../../b", ""):
            with self.subTest(bad), self.assertRaises(ValueError):
                downloads.safe_relative_path(bad)

    def test_the_inner_folder_leads_to_another_drive(self):
        """Taking the AI off when ComfyUI's own folder is a junction to a ComfyUI on another drive: Windows cannot rename across drives."""
        s = self.stage(models=())
        s.until(sw.finished, 60)
        s.leave()
        s.host.leave()
        second = s.base.parents[1] / "D" / "ComfyUI"
        for name in ("main.py", "models/checkpoints/mine.safetensors", "output/photo.png", "custom_nodes/pack/__init__.py"):
            (second / name).parent.mkdir(parents=True, exist_ok=True)
            (second / name).write_text("hers " + name)
        engine_folder.delete(s.comfy / "ComfyUI", comfy_setup._Waits(lambda: False, None))
        junction(s.comfy / "ComfyUI", second)
        real = os.replace

        def drive(path):  # which of the two "drives" a path is on, links followed
            real_path = os.path.realpath(str(path).replace("\\\\?\\", ""))
            return os.path.normcase(real_path).startswith(os.path.normcase(str(second)))

        def replace(src, dst, **k):
            here = drive(os.path.dirname(src)) if engine_removal.is_link(src) else drive(src)
            if here != drive(os.path.dirname(dst)):
                err = OSError(18, "The system cannot move the file to a different disk drive", str(src))
                err.winerror = 17
                raise err
            return real(src, dst, **k)

        end = ""
        with unittest.mock.patch.object(engine_removal.os, "replace", replace):
            try:
                done = engine_removal.take_off(s.place, set(), wait=2.0)
                end = f"off, kept {done.kept[-12:]!r}"
            except OSError as err:
                end = f"{type(err).__name__}: {err}"
        self.assertTrue(end.startswith("off"), "it can never be taken off")
        self.assertEqual(sorted(p.read_text() for p in second.rglob("*") if p.is_file()), sorted("hers " + n for n in ("main.py", "models/checkpoints/mine.safetensors", "output/photo.png", "custom_nodes/pack/__init__.py")))


if __name__ == "__main__":
    unittest.main()
