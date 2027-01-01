# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The setup's window comes up over the folder it was opened from, and does not stay above everything (in_front)."""

import contextlib
import importlib.util
import io
import sys
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini")]

from roodini_photocraft import first_window as fw  # noqa: E402
from roodini_photocraft import in_front, starting  # noqa: E402

OURS, BLACK, FOLDER, LETTER = 1, 2, 3, 4  # windows: ours, the starter's black one, the folder, and one the person goes to


class Watching(unittest.TestCase):
    def watch(self, *fronts, open_windows=(OURS, FOLDER, LETTER), pressed=()):
        """What each look says while ``fronts`` are in front, one after the other. ``pressed``: the looks (1, 2, …) that find a click."""
        left, looks = list(fronts), iter(range(1, 1000))
        watch = in_front.Watch(OURS, lambda: left.pop(0), lambda window: window in open_windows, lambda: next(looks) in pressed)
        said = []
        while left and not (said and said[-1]):
            said.append(watch.look())
        return said

    def test_it_is_over_once_something_was_pressed_in_the_window(self):
        self.assertEqual(self.watch(*[OURS] * 9, pressed=(7,)), [""] * 6 + ["ours"])

    def test_the_folder_does_not_come_over_a_window_that_only_had_the_keyboard(self):
        """The setup had it for some seconds. Then the folder was brought to the front, not by the person, and took the press on Set it up."""
        self.assertEqual(set(self.watch(*[OURS] * 30, FOLDER, FOLDER)), {""})
        self.assertEqual(self.watch(*[OURS] * 30, FOLDER, OURS, pressed=(32,))[-1], "ours")

    def test_the_folder_that_comes_back_when_the_black_window_closes_does_not_end_it(self):
        """The window was in front for a moment, or never: the folder lay before it after that, and only a dark edge stuck out."""
        self.assertEqual(self.watch(OURS, FOLDER, FOLDER, *[OURS] * 5, pressed=(8,))[-1], "ours")
        self.assertEqual(self.watch(BLACK, FOLDER, FOLDER, FOLDER, pressed=(1, 2)), [""] * 4)
        self.assertEqual(self.watch(BLACK, 0, FOLDER, FOLDER, pressed=(1, 2)), [""] * 4)

    def test_a_black_window_that_is_hidden_before_it_closes_is_no_choice_of_the_person(self):
        """The folder behind it came to the front while it was still there, and the setup went behind that folder."""
        seen, fronts = {BLACK, FOLDER}, iter((BLACK, FOLDER, FOLDER, LETTER))
        user32 = Mock(GetParent=Mock(return_value=OURS), GetForegroundWindow=Mock(side_effect=lambda: next(fronts)), IsWindow=Mock(return_value=1),
                      IsWindowVisible=Mock(side_effect=lambda window: int(window in seen)), GetAsyncKeyState=Mock(return_value=1))
        with patch.object(in_front.sys, "platform", "win32"), patch.object(in_front.ctypes, "WinDLL", return_value=user32, create=True):
            watch = in_front._watch(Mock())
        said = [watch.look()]
        seen.remove(BLACK)  # out of sight, and closed a moment later
        self.assertEqual(said + [watch.look() for _ in range(3)], ["", "", "", "theirs"])

    def test_whoever_goes_to_another_window_is_let_go(self):
        self.assertEqual(self.watch(FOLDER, FOLDER, LETTER, LETTER, pressed=(3,)), ["", "", "theirs"])
        self.assertEqual(self.watch(FOLDER, FOLDER, LETTER, LETTER, pressed=(2,)), ["", "", "theirs"], "the press comes a moment before")

    def test_what_a_program_brings_to_the_front_is_nobodys_choice(self):
        """The folder lay over the setup just as somebody pressed Set it up, and took the click."""
        self.assertEqual(self.watch(LETTER, FOLDER, LETTER, FOLDER), [""] * 4)
        long_ago = [FOLDER] * (in_front.JUST_NOW + 3)
        self.assertEqual(set(self.watch(*long_ago, LETTER, pressed=(1,))), {""})

    def test_it_never_stays_above_everything(self):
        watch = in_front.Watch(OURS, lambda: FOLDER, lambda _window: True)
        looks = round(in_front.LONGEST * 1000 / in_front.EVERY)
        said = [watch.look() for _ in range(looks)]
        self.assertEqual((said[-1], set(said[:-1])), ("late", {""}))

    def test_the_time_counts_only_while_the_screen_can_be_seen(self):
        """Windows names no window in front while the computer is locked: whoever comes back finds the setup over the folder."""
        shown = [0]
        watch = in_front.Watch(OURS, lambda: shown[0], lambda _window: True)
        looks = round(in_front.LONGEST * 1000 / in_front.EVERY)
        self.assertEqual({watch.look() for _ in range(3 * looks)}, {""})
        shown[0] = FOLDER
        self.assertEqual({watch.look() for _ in range(looks - 1)}, {""})
        self.assertEqual(watch.look(), "late")


class Rising(unittest.TestCase):
    def rise(self, *said):
        root, watch = Mock(), Mock(ours=OURS, front=lambda: LETTER)
        watch.look.side_effect = said
        root.after.side_effect = lambda _ms, then: then()
        with patch.object(in_front, "_under") as under:
            in_front.rise(root, watch)
        return [call.args for call in root.attributes.call_args_list], under.call_args_list

    def test_above_the_others_until_then_and_no_longer(self):
        above, under = self.rise("", "", "ours")
        self.assertEqual(above, [("-topmost", True), ("-topmost", False)])
        self.assertEqual(under, [])

    def test_behind_the_window_the_person_has_gone_to(self):
        above, under = self.rise("", "theirs")
        self.assertEqual(above[-1], ("-topmost", False))
        self.assertEqual([call.args for call in under], [(OURS, LETTER)])

    def test_where_nobody_says_what_is_in_front_it_comes_up_once(self):
        root = Mock()
        with patch.object(in_front, "_watch", return_value=None):
            in_front.rise(root)
        (ms, then), _more = root.after.call_args
        then()
        self.assertEqual((ms, root.attributes.call_args.args), (in_front.FIRST, ("-topmost", False)))

    def test_the_setup_window_rises_and_the_small_one_does_not_push(self):
        for quiet in (False, True):
            window = fw.Window.__new__(fw.Window)
            window.root, window.placed, window._least, window._quiet = Mock(), False, 0, quiet
            for name, value in dict(winfo_reqwidth=488, winfo_reqheight=300, winfo_x=0, winfo_y=0, winfo_screenwidth=1536,
                                    winfo_screenheight=864).items():
                getattr(window.root, name).return_value = value
            with self.subTest(quiet=quiet), patch.object(in_front, "rise") as rise, patch.object(fw, "_dark_title"):
                window._place()
                self.assertEqual((rise.called, window.root.focus_force.called), (not quiet, not quiet))


class OneMoment(unittest.TestCase):
    """The rest takes seconds to load, and nothing at all was seen after the double click."""

    def open(self, *words, start=None):
        """What "Roodini setup.pyw" does with these ``words``, in order."""
        did = []
        source = importlib.util.spec_from_loader("roodini_setup", SourceFileLoader("roodini_setup", str(ROOT / "photocraft" / "Roodini setup.pyw")))
        setup = importlib.util.module_from_spec(source)
        user32 = Mock(MessageBoxW=lambda *_words: did.append("message"))
        with patch.object(sys, "platform", "win32"), patch.object(sys, "argv", ["Roodini setup.pyw", *words]), patch.object(sys, "path", list(sys.path)), \
                patch.object(in_front, "taskbar_button"), patch("ctypes.windll", Mock(user32=user32), create=True), \
                patch.object(starting, "show", side_effect=lambda *said, above=False: did.append((said, above))), \
                patch.object(starting, "close", side_effect=lambda: did.append("closed")), \
                patch.object(fw, "start", side_effect=start or (lambda _words: did.append("start") or 0)), contextlib.redirect_stdout(io.StringIO()):
            source.loader.exec_module(setup)
            setup.main()
            setup.say("Roodini's window did not open.")
        return did

    def test_a_small_window_comes_first_and_over_the_folder(self):
        self.assertEqual(self.open(), [(starting.MOMENT, True), "start", "closed", "message"])

    def test_nobody_waits_for_the_one_that_goes_on_after_photocraft(self):
        self.assertEqual(self.open("--still")[0], "start")

    def test_the_setup_s_own_window_takes_its_place(self):
        """What takes long is loaded before the small one goes, and there is never a second Tk beside it."""
        did = []
        with patch.object(fw.importlib, "import_module", side_effect=lambda name: did.append(name.rpartition(".")[2])), \
                patch.object(starting, "close", side_effect=lambda: did.append("closed")), \
                patch.object(fw.scale, "screen_aware", side_effect=InterruptedError), self.assertRaises(InterruptedError):
            fw.Window(Mock())
        self.assertEqual(did, ["setup_draw", "closed"])


if __name__ == "__main__":
    unittest.main()
