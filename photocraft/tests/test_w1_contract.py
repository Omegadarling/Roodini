# SPDX-License-Identifier: Apache-2.0
"""The names the parts of the setup agree on: every part is built against them."""

import inspect
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from roodini_photocraft import photocraft_files, setup_draw, setup_run, setup_view, setup_words  # noqa: E402

from roodini import app, comfy_setup, computer, downloads, engine_doctor, server, setup_plan, setup_state, shared_files  # noqa: E402

NAMES = {
    shared_files: {"write_json": "path data tries", "read_json": "path tries", "hold": "path wait", "held": "path"},
    setup_state: {
        "standing": "wish base entries comfy_dir", "press": "wish base keys fresh", "task_for": "wish key",
        "go_without_card": "wish base", "clear_queue": "base", "Wish.load": "base", "Wish.save": "self base",
        "Wish.items": "self", "Host.take": "self wait", "Host.asked": "self", "Host.leave": "self",
        "Looks.go_on": "self wish base entries comfy_dir queue wake"},
    setup_plan: {"decide": "f manifest entries", "times": "p mbit", "say": "s"},
    downloads: {"patient": "url dest size sha256 token opener cancel progress waiting nudged pauses silence"},
    comfy_setup: {
        "set_up_engine": "manifest install_dir fetch unpack parts try_out say fresh log",
        "unpack_engine": "manifest archive install_dir tick fetch cancel popen",
        "add_parts": "manifest comfy_dir fetch say cancel log popen", "quick_test": "comfy_dir cpu log_path cancel popen",
        "try_both": "comfy_dir test", "set_engine": "install_dir changes"},
    engine_doctor: {"reason": "log code folder card", "look_at": "folder"},
    computer: {"look": "wait", "check_place": "folder need", "driver_now": ""},
    server: {"ServerManager.task_worker_alive": "self", "ServerManager.send_worker_home": "self wait"},
    app: {"App.expect_engine": "self engine_dir", "App.download_task": "self entry"},
    setup_view: {"which": "wish look", "view": "wish look", "bar_line": "wish look", "until": "part look"},
    setup_draw: {"draw": "parent view act width", "Drawn.press": "self"},
    photocraft_files: {
        "find": "chosen", "newest": "portable", "signed_by": "path", "install": "msi log", "unpack_portable": "archive to"},
    setup_run: {f"Setup.{name}": args for name, args in {
        "start": "self", "look": "self", "view": "self", "bar_line": "self", "act": "self action part", "open": "self page",
        "due": "self", "missing": "self", "until": "self part", "worked": "self model_id seconds",
        "tried": "self model_id found", "lesson": "self task state", "once": "self key", "leave": "self"}.items()},
}


def buttons():
    """Every action a screen or a row can send."""
    for key, screen in setup_words.S.items():
        for action, _words in ((screen.main,) if screen.main else ()) + screen.more + screen.links:
            yield action, key
    for key, (action, _words) in setup_words.ROW.items():
        yield action, "row " + key


class Contract(unittest.TestCase):
    def test_the_names_and_their_arguments(self):
        for module, names in NAMES.items():
            for name, args in names.items():
                with self.subTest(f"{module.__name__}.{name}"):
                    found = module
                    for step in name.split("."):
                        found = getattr(found, step)
                    given = [a for a in inspect.signature(found).parameters if a != "cls"]
                    self.assertEqual(given[:len(args.split())], args.split())
                    more = list(inspect.signature(found).parameters.values())[len(args.split()):]
                    self.assertTrue(all(p.default is not p.empty for p in more), "a new argument needs a default")

    def test_every_button_has_one_owner(self):
        owners = (setup_run.ACTIONS, setup_run.WINDOW_ACTIONS, setup_run.LESSON_ACTIONS)
        known = [a for owner in owners for a in owner]
        self.assertEqual(len(known), len(set(known)))
        self.assertEqual({(a, where) for a, where in buttons() if a not in known}, set())

    def test_every_reason_has_a_screen(self):
        for reason, screen in (*setup_view.SOFT.items(), *setup_view.HARD.items()):
            self.assertIn(screen, setup_words.S, reason)

    def test_every_sentence_of_the_plan_is_there(self):
        self.assertEqual(set(setup_words.ABILITY), {"engine", *setup_plan.PARTS})
        self.assertEqual(set(setup_words.KIND), {"all", "most", "memory", "unread", "shared", "small", "small-card"})
        self.assertEqual(set(setup_words.LINE), {"driver", "room", "new-card", "letters", "moved", "tight", "costs", "plug"})


if __name__ == "__main__":
    unittest.main()
