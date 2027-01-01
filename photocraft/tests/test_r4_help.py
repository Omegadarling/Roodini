# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 4 #31, "Help inside the app, and a README that matches it": Settings > Help and shortcuts, Go back to the
previous version (in temporary folders only), what is new at the first start after an update, and the README.

Withdrawn windows, test_canvas_bar's stand-in editor, no network, no real installation touched."""

import contextlib
import io
import json
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_canvas_bar as canvas  # noqa: E402
from roodini_photocraft import __version__, canvas_help, canvas_layout, canvas_tools, install, versions  # noqa: E402
from roodini_photocraft.tips import TOGGLE_KEYS  # noqa: E402

OLDEST, PREVIOUS, RUNNING = "0.45.0-fibo.1", "0.46.1-fibo.1", "0.47.0-fibo.1"
STAMP = "20261217-120000"


def widgets(parent, kind=None):
    for child in parent.winfo_children():
        if kind is None or isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


def texts(parent):
    return [str(w.cget("text")) for w in widgets(parent) if isinstance(w, (tk.Label, tk.Button))]


def launcher_for(version, fallback):
    return versions._LAUNCH.format(version=version, fallback=f".versions/{fallback}")


def make_install(root, *, backup=True, receipt=True, names=(OLDEST, PREVIOUS, RUNNING)):
    """A home folder laid out as the release scripts leave it (stage_release): app/.versions/<version>, the launcher,
    backups/before-<running>-<stamp> and installation.json. Returns the running version's folder."""
    home = Path(root) / "home"
    app = home / "app"
    for name in names:
        for package in ("roodini_photocraft", "roodini"):
            (app / ".versions" / name / package).mkdir(parents=True)
            (app / ".versions" / name / package / "__init__.py").write_text("", encoding="utf-8")
    (app / versions.LAUNCHER).write_text(launcher_for(RUNNING, PREVIOUS), encoding="utf-8")
    folder = home / "backups" / f"before-{RUNNING}-{STAMP}"
    if backup:
        folder.mkdir(parents=True)
        (folder / versions.LAUNCHER).write_text(launcher_for(PREVIOUS, OLDEST), encoding="utf-8")
        (folder / versions.RECEIPT).write_text(json.dumps({"version": PREVIOUS, "note": "before"}), encoding="utf-8")
    if receipt:
        (home / versions.RECEIPT).write_text(json.dumps({"version": RUNNING, "backup": str(folder)}),
                                             encoding="utf-8")
    return app / ".versions" / RUNNING


class Folders(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Roodini going back ")))


class GoingBack(Folders):
    def test_versions_are_ordered_by_their_numbers(self):
        self.assertLess(versions.version_key(PREVIOUS), versions.version_key(RUNNING))
        self.assertLess(versions.version_key("0.9.0-fibo.1"), versions.version_key("0.10.0-fibo.1"))
        self.assertLess(versions.version_key("0.47.0-fibo.1"), versions.version_key("0.47.0-fibo.2"))

    def test_the_layout_names_the_running_version_the_one_before_and_the_release_backup(self):
        runtime = make_install(self.root)
        where = versions.layout(runtime)
        self.assertEqual((where.running, where.starts, where.previous), (RUNNING, RUNNING, PREVIOUS))
        self.assertEqual(where.backup.name, f"before-{RUNNING}-{STAMP}")
        self.assertFalse(where.gone_back)

    def test_no_versions_folder_or_a_launcher_of_another_form_cannot_go_back(self):
        self.assertIsNone(versions.layout())  # this checkout: not a .versions folder
        self.assertIsNone(versions.layout(self.root / "app"))
        runtime = make_install(self.root)
        (runtime.parents[1] / versions.LAUNCHER).write_text("from roodini_photocraft.__main__ import main\n",
                                                            encoding="utf-8")
        self.assertIsNone(versions.layout(runtime))

    def test_going_back_brings_back_the_release_launcher_and_receipt_and_stay_undoes_it(self):
        runtime = make_install(self.root)
        home = runtime.parents[2]
        launcher, receipt = home / "app" / versions.LAUNCHER, home / versions.RECEIPT
        before_launcher, before_receipt = launcher.read_bytes(), receipt.read_bytes()
        where = versions.layout(runtime)
        kept = versions.go_back(where)
        backup = home / "backups" / f"before-{RUNNING}-{STAMP}"
        self.assertEqual(launcher.read_bytes(), (backup / versions.LAUNCHER).read_bytes())
        self.assertEqual(receipt.read_bytes(), (backup / versions.RECEIPT).read_bytes())
        self.assertTrue(kept.name.startswith(f"{versions.GOING_BACK}{RUNNING}-"))
        self.assertEqual((kept / versions.LAUNCHER).read_bytes(), before_launcher)
        now = versions.layout(runtime)
        self.assertEqual((now.starts, now.gone_back), (PREVIOUS, True))
        self.assertEqual(versions.last_going_back(now), kept)
        versions.stay(now, kept)
        self.assertEqual((launcher.read_bytes(), receipt.read_bytes()), (before_launcher, before_receipt))
        self.assertIsNone(versions.last_going_back(versions.layout(runtime)))
        self.assertEqual(sorted(p.name for p in launcher.parent.iterdir() if p.is_file()), [versions.LAUNCHER])

    def test_without_a_release_backup_a_launcher_of_the_same_form_starts_the_newest_older_version(self):
        runtime = make_install(self.root, backup=False, receipt=False)
        where = versions.layout(runtime)
        self.assertEqual((where.previous, where.backup), (PREVIOUS, None))
        versions.go_back(where)
        text = (runtime.parents[1] / versions.LAUNCHER).read_text(encoding="utf-8")
        compile(text, versions.LAUNCHER, "exec")
        self.assertIn(f'runtime = app / ".versions" / "{PREVIOUS}"', text)
        self.assertIn(f"previous = app / '.versions/{RUNNING}'", text)  # this version if that one is broken
        self.assertFalse((runtime.parents[2] / versions.RECEIPT).exists())

    def test_a_receipt_that_names_another_backup_is_left_alone(self):
        runtime = make_install(self.root)
        receipt = runtime.parents[2] / versions.RECEIPT
        receipt.write_text(json.dumps({"version": RUNNING, "backup": "elsewhere"}), encoding="utf-8")
        raw = receipt.read_bytes()
        versions.go_back(versions.layout(runtime))
        self.assertEqual(receipt.read_bytes(), raw)

    def test_an_incomplete_older_folder_is_not_offered(self):
        runtime = make_install(self.root, backup=False, receipt=False)
        (runtime.parent / PREVIOUS / "roodini" / "__init__.py").unlink()
        self.assertEqual(versions.layout(runtime).previous, OLDEST)
        runtime = make_install(self.root / "only", backup=False, receipt=False, names=(RUNNING,))
        self.assertIsNone(versions.layout(runtime).previous)
        with self.assertRaises(ValueError):
            versions.go_back(versions.layout(runtime))

    def test_stay_leaves_a_launcher_that_changed_since(self):
        runtime = make_install(self.root)
        where = versions.layout(runtime)
        kept = versions.go_back(where)
        launcher = where.launcher
        launcher.write_text(launcher_for("0.48.0-fibo.1", RUNNING), encoding="utf-8")  # a newer release meanwhile
        with self.assertRaises(ValueError):
            versions.stay(versions.layout(runtime), kept)
        self.assertIn("0.48.0-fibo.1", launcher.read_text(encoding="utf-8"))


class WhatIsNew(unittest.TestCase):
    TEXT = ("# Changelog\r\n\r\n## 0.48.0-fibo.1 · 2026-12-20\r\n\r\n- Not out yet.\r\n\r\n"
            "## 0.47.0-fibo.1 · 2026-12-17\r\n\r\n"
            "- OpenFill is one bar. The five tools sit on top of the picture. More here.\r\n"
            "- Use **Per mode for all** in `Manage models` to switch every model now. And more.\r\n\r\n"
            "## 0.46.1-fibo.1 · 2026-12-17\r\n\r\n- Say it plainly, in a sentence that is long enough to stand alone. "
            "Then more.\r\n- Second.\r\n\r\n## 0.46.0-fibo.1 · 2026-12-17\r\n\r\n- Older.\r\n")

    def test_three_short_lines_from_this_version_then_the_versions_not_seen(self):
        first = ["OpenFill is one bar. The five tools sit on top of the picture.",
                 "Use Per mode for all in Manage models to switch every model now."]
        self.assertEqual(versions.news(self.TEXT, RUNNING, seen=PREVIOUS), first)
        self.assertEqual(versions.news(self.TEXT, RUNNING, seen="0.46.0-fibo.1"),
                         [*first, "Say it plainly, in a sentence that is long enough to stand alone."])
        self.assertEqual(versions.news("", RUNNING), [])

    # Keep a Changelog's form, as photocraft/CHANGELOG.md has it: the versions under [Unreleased] as "###" headings,
    # released ones as "## [x.y.z] - date" with the same version again as "###".
    KEEP_A_CHANGELOG = ("# Changelog\n\nAll notable changes.\n\n## [Unreleased]\n\n### 0.48.0\n\n"
                        "- Expand has its own button on the toolbar, right after Edit. The Edit card links to it.\n"
                        "- Settings > Help and shortcuts lists what each tool does. More here.\n\n"
                        "### 0.47.0\n\n- OpenFill is one bar. The five tools sit on top of the picture.\n"
                        "- Second of 0.47.0.\n\n### 0.46.1\n\n- Older, already seen.\n\n"
                        "## [0.43.1] - 2026-12-16\n\n### 0.43.1\n\n- Much older.\n")

    def test_the_keep_a_changelog_form_reads_the_same(self):
        both = ["Expand has its own button on the toolbar, right after Edit.",
                "Settings > Help and shortcuts lists what each tool does."]
        self.assertEqual(versions.news(self.KEEP_A_CHANGELOG, "0.48.0", seen="0.47.0"), both)
        self.assertEqual(versions.news(self.KEEP_A_CHANGELOG, "0.48.0", seen="0.46.1"),
                         [*both, "OpenFill is one bar. The five tools sit on top of the picture."])
        # A version not in the changelog yet shows the newest section at or below it; the date is never a version.
        self.assertEqual(versions.news(self.KEEP_A_CHANGELOG, "0.47.5", seen="0.46.1"),
                         ["OpenFill is one bar. The five tools sit on top of the picture.", "Second of 0.47.0."])
        self.assertEqual(versions.news(self.KEEP_A_CHANGELOG, "0.43.2", seen="0.43.0"), ["Much older."])
        self.assertEqual(versions._section("## [Unreleased]"), None)
        self.assertEqual(versions._section("## [0.43.1] - 2026-12-16"), "0.43.1")
        self.assertEqual(versions._section("## 0.48.0-fibo.1 · 2026-12-18"), "0.48.0-fibo.1")
        self.assertEqual(versions._section("- 0.48.0 is not a heading"), None)

    def test_the_real_changelog_has_three_lines_for_this_version(self):
        lines = versions.news(versions.changelog(), __version__, seen="0.0.1")
        self.assertEqual(len(lines), 3)
        for line in lines:
            self.assertNotIn("**", line)
            self.assertLess(len(line), 200, line)

    def test_due_after_an_update_not_at_a_first_start_or_going_back(self):
        prefs = {}
        self.assertFalse(versions.news_due(prefs, RUNNING))      # a first start: recorded, nothing shown
        self.assertEqual(prefs[versions.SEEN], RUNNING)
        self.assertFalse(versions.news_due(prefs, RUNNING))
        self.assertTrue(versions.news_due({"canvasTool": "remove"}, RUNNING))   # an update from before this card
        self.assertTrue(versions.news_due({versions.SEEN: PREVIOUS}, RUNNING))
        prefs = {versions.SEEN: "0.48.0-fibo.1"}
        self.assertFalse(versions.news_due(prefs, RUNNING))      # started an older version: nothing to tell
        self.assertEqual(prefs[versions.SEEN], RUNNING)


class Installer(Folders):
    def test_the_plain_installer_copies_the_changelog_for_the_news(self):
        source = self.root / "release"
        (source / "roodini_photocraft").mkdir(parents=True)
        (source / "roodini").mkdir()
        (source / "models").mkdir()
        for name in ("catalog.json", "comfy_setup.json"):
            (source / "models" / name).write_text("{}", encoding="utf-8")
        (source / "CHANGELOG.md").write_text("## 1.0\n- New.\n", encoding="utf-8")
        with patch.object(install, "source_root", return_value=source), contextlib.redirect_stdout(io.StringIO()):
            install.copy_app(self.root / "app")
        self.assertEqual((self.root / "app" / "CHANGELOG.md").read_text(encoding="utf-8"), "## 1.0\n- New.\n")


class PublicInstaller(Folders):
    """What install.py lays down (install_windows; install_linux and install_mac copy the same way with copy_app):
    app/ holds this version itself, with a launcher that imports it from there. No .versions, no backups: there is
    no earlier version to go back to, so the Help card says so and nothing is changed."""

    def install(self):
        home = self.root / "home"
        with (patch.object(install, "windows_home", return_value=home),
              patch("roodini_photocraft.__main__.find_photocraft", return_value=["PhotoCraft.exe"]),
              patch.object(install, "make_shortcut", side_effect=self.made),
              patch.object(install, "common_shortcut_folders", return_value=[]),
              patch.object(install, "windows_shortcut_paths", return_value=[self.root / "links" / "a.lnk"]),
              patch.object(install, "windows_uninstall_shortcut", return_value=self.root / "links" / "u.lnk"),
              patch.object(sys, "path", list(sys.path)),
              contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(install.install_windows(sys.executable), 0)
        return home / "app"

    @staticmethod
    def made(link, *_args):
        link.parent.mkdir(parents=True, exist_ok=True)
        link.write_bytes(b"")

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_the_installers_copy_has_no_earlier_version(self):
        kept = self.root / "home" / install.UPDATE / "previous" / "roodini"  # of an update before this version was installed by hand
        kept.mkdir(parents=True)
        app = self.install()
        self.assertFalse((self.root / "home" / install.UPDATE).exists())
        self.assertTrue((app / "roodini_photocraft" / "__init__.py").is_file())
        self.assertTrue((app / "CHANGELOG.md").is_file())
        self.assertFalse((app / versions.VERSIONS).exists())
        self.assertIsNone(versions._starts(app / versions.LAUNCHER))  # not a launcher of the versioned form
        self.assertIsNone(versions.layout(app))
        self.assertEqual(len(versions.news((app / "CHANGELOG.md").read_text(encoding="utf-8"), __version__,
                                           seen="0.0.1")), versions.NEWS_LINES)

    def test_the_help_card_says_so_and_changes_nothing(self):
        app = self.install()
        before = self.snapshot()
        rig = Rig("run")  # the Canvas rig of the cards below, built by hand
        self.addCleanup(rig.doCleanups)
        rig.setUp()
        self.addCleanup(rig.tearDown)
        real = versions.layout
        with patch.object(versions, "layout", lambda runtime=None: real(app)):
            rig.ws.panel("settings")
            (button,) = [b for b in widgets(rig.ws.side.body, tk.Button)
                         if str(b.cget("text")).startswith(canvas_help.HELP_TITLE)]
            button.invoke()
            card = rig.ws.side
            (go_back,) = [b for b in widgets(card.body, tk.Button) if b.cget("text") == canvas_help.GO_BACK_PLAIN]
            self.assertEqual(str(go_back.cget("state")), "disabled")
            self.assertIn(canvas_help.NO_BACK, texts(card.body))
            self.assertEqual(canvas_help.NO_BACK, "No earlier version is kept on this computer.")
            go_back.invoke()
            card.go_back["offer"]()
        self.assertEqual(self.snapshot(), before)
        with self.assertRaises(ValueError):
            versions.go_back(versions.Layout(app, __version__, __version__, None, None))
        self.assertEqual(self.snapshot(), before)


class Rig(unittest.TestCase):
    def setUp(self):
        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service = fixture.bar, fixture.canvas, fixture.service
        self.service.state.cancel_requested = False

    def tearDown(self):
        del self.bar, self.ws, self.service, self.fixture


class HelpCard(Rig):
    def open_help(self):
        self.ws.panel("settings")
        (button,) = [b for b in widgets(self.ws.side.body, tk.Button)
                     if str(b.cget("text")).startswith(canvas_help.HELP_TITLE)]
        button.invoke()
        self.assertEqual(self.ws.side_key, "help")
        return self.ws.side

    def test_settings_opens_help_with_the_tools_shortcuts_results_and_version(self):
        self.assertIn("help", canvas_layout.PANELS)
        card = self.open_help()
        words = texts(card.body)
        for name, line in canvas_help.TOOLS:
            self.assertIn(name, words)
            self.assertIn(line, words)
        for keys, line in canvas_help.SHORTCUTS:
            self.assertIn(keys, words)
            self.assertIn(line, words)
        self.assertIn(TOGGLE_KEYS, words)
        self.assertIn(canvas_help.RESULTS, words)
        self.assertEqual(card.version_label.cget("text"), f"Roodini for PhotoCraft {__version__}")
        self.assertLessEqual(len(canvas_help.TOOLS) + len(canvas_help.SHORTCUTS) + 1, 15)  # it stays a card, not a book

    def test_a_copy_without_earlier_versions_says_so(self):
        card = self.open_help()
        (button,) = [b for b in widgets(card.body, tk.Button) if b.cget("text") == canvas_help.GO_BACK_PLAIN]
        self.assertEqual(str(button.cget("state")), "disabled")
        self.assertEqual(button.why, canvas_help.NO_BACK)
        self.assertIn(canvas_help.NO_BACK, texts(card.body))

    def test_going_back_asks_first_then_offers_to_stay(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Roodini going back ")))
        runtime = make_install(root)
        real = versions.layout
        self.enterContext(patch.object(versions, "layout", lambda runtime_=None: real(runtime)))
        launcher = runtime.parents[1] / versions.LAUNCHER
        before = launcher.read_bytes()
        card = self.open_help()
        go_back = canvas_help.GO_BACK.format(version=PREVIOUS)
        (button,) = [b for b in widgets(card.body, tk.Button) if b.cget("text") == go_back]
        button.invoke()
        self.assertEqual(launcher.read_bytes(), before)                  # nothing yet: it asks
        self.assertIn(canvas_help.CONFIRM.format(previous=PREVIOUS), texts(card.body))
        (cancel,) = [b for b in widgets(card.body, tk.Button) if b.cget("text") == canvas_help.CANCEL]
        cancel.invoke()
        self.assertEqual(launcher.read_bytes(), before)
        card.go_back["ask"]()
        (yes,) = [b for b in widgets(card.body, tk.Button) if b.cget("text") == canvas_help.CONFIRM_GO]
        yes.invoke()
        self.assertIn(f'"{PREVIOUS}"', launcher.read_text(encoding="utf-8"))
        self.assertIn(canvas_help.GONE_BACK.format(previous=PREVIOUS), texts(card.body))
        # Opened again, the card still knows, and Stay on puts the launcher back.
        self.ws.panel(None)
        card = self.open_help()
        stay_on = canvas_help.STAY.format(running=RUNNING)
        (stay,) = [b for b in widgets(card.body, tk.Button) if b.cget("text") == stay_on]
        with patch.object(self.ws, "notice") as notice:
            stay.invoke()
        self.assertEqual(launcher.read_bytes(), before)
        notice.assert_called_once()
        self.assertTrue(any(b.cget("text") == go_back for b in widgets(card.body, tk.Button)))

    def test_settings_lists_help_after_the_other_entries(self):
        self.ws.panel("settings")
        labels = [str(b.cget("text")) for b in widgets(self.ws.side.body, tk.Button) if "›" in str(b.cget("text"))]
        self.assertEqual(labels[-2:], [canvas_help.HELP_TITLE + "   ›", canvas_tools.PRIVACY + "   ›"])
        self.assertIs(canvas_tools.HELP_TITLE, canvas_help.HELP_TITLE)


class NewsCard(Rig):
    def test_a_first_start_shows_nothing_and_remembers_the_version(self):
        self.assertFalse(canvas_help.show_news(self.ws))
        self.assertIsNone(self.ws.side)
        self.assertEqual(json.loads(self.bar.settings_file.read_text(encoding="utf-8"))[versions.SEEN], __version__)

    def test_somebody_who_never_kept_a_result_gets_no_news_of_a_program_they_do_not_know(self):
        """Four people met "What's new in 0.57.0" before their first photo: Roodini had been started once on their computer, and updated."""
        profile = self.bar.profile
        reviews = profile / "canvas-reviews"
        for name, rows, knows in (("removal-choices.jsonl", ['{"t": 1, "kept": "discard", "offered": ["RORem"]}', '{"t": 2, "ke'], False),
                                  ("removal-choices.jsonl", ['{"t": 1, "kept": "discard"}', '{"t": 2, "kept": "RORem"}'], True),
                                  ("removal-choices.jsonl", ['{"t": 1, "kept": "RO', '[1, "kept"]', '{"t": 2, "kept": "RORem"}'], True),
                                  ("edit-choices.jsonl", ['{"t": 2, "kept": "all"}'], True), (None, [], False)):
            with self.subTest(name, rows=rows):
                for old in versions.CHOICES:
                    (profile / old).unlink(missing_ok=True)
                if name:
                    (profile / name).write_text("\n".join(rows), encoding="utf-8")
                self.bar.prefs.update({"canvasTool": "remove", versions.SEEN: "0.0.1"})
                self.ws.news_planned = False
                with patch.object(self.bar.root, "after"):
                    canvas_help.on_open(self.ws)
                (profile / "removal-choices.jsonl").write_text('{"kept": "RORem"}', encoding="utf-8")  # kept with this version already
                self.assertEqual(canvas_help.show_news(self.ws), knows)
                self.assertEqual(self.bar.prefs[versions.SEEN], __version__)
                self.ws.panel(None)
        (profile / "removal-choices.jsonl").unlink()
        self.assertFalse(versions.has_kept(profile))
        reviews.mkdir()
        (reviews / "1.json").write_text("{}", encoding="utf-8")
        self.assertTrue(versions.has_kept(profile))

    def test_help_leads_to_what_is_new_for_everybody(self):
        self.ws.panel("help")
        (new,) = [b for b in widgets(self.ws.side.body, tk.Button) if str(b.cget("text")).startswith(canvas_help.NEWS_LINK)]
        new.invoke()
        self.assertEqual(self.ws.side_key, "news")
        self.assertTrue([t for t in texts(self.ws.side.body) if t.startswith("•")])

    def test_after_an_update_three_lines_once_then_help(self):
        self.ws.knows_roodini = True  # has kept results with the version before
        self.bar.prefs.update({"canvasTool": "remove", versions.SEEN: "0.0.1"})
        self.assertTrue(canvas_help.show_news(self.ws))
        card = self.ws.side
        self.assertEqual(self.ws.side_key, "news")
        lines = [t for t in texts(card.body) if t.startswith("•")]
        self.assertEqual(len(lines), 3)
        self.assertIn(canvas_help.NEWS_TITLE.format(version=__version__), texts(card.body))
        self.assertEqual(self.bar.prefs[versions.SEEN], __version__)
        self.assertEqual(json.loads(self.bar.settings_file.read_text(encoding="utf-8"))[versions.SEEN], __version__)
        (more,) = [b for b in widgets(card.body, tk.Button) if str(b.cget("text")).startswith(canvas_help.NEWS_MORE)]
        more.invoke()
        self.assertEqual(self.ws.side_key, "help")
        self.ws.panel(None)
        self.assertFalse(canvas_help.show_news(self.ws))   # once only
        self.assertIsNone(self.ws.side)

    def test_it_waits_while_another_card_is_open(self):
        self.ws.knows_roodini = True  # has kept results with the version before
        self.bar.prefs.update({"canvasTool": "remove", versions.SEEN: "0.0.1"})
        self.ws.panel("settings")
        with patch.object(self.bar.root, "after") as after:
            self.assertFalse(canvas_help.show_news(self.ws, 2))
        self.assertEqual(after.call_args.args[0], canvas_help.NEWS_RETRY_MS)
        self.assertEqual(self.ws.side_key, "settings")
        self.assertEqual(self.bar.prefs[versions.SEEN], "0.0.1")   # not seen yet
        self.ws.panel(None)
        after.call_args.args[1]()
        self.assertEqual(self.ws.side_key, "news")

    def test_opening_the_bars_plans_the_look_once(self):
        self.ws.news_planned = False
        with patch.object(self.bar.root, "after") as after:
            canvas_help.on_open(self.ws)
            canvas_help.on_open(self.ws)
        after.assert_called_once()
        self.assertEqual(after.call_args.args[0], canvas_help.NEWS_DELAY_MS)

    def test_the_workspace_plans_it_when_it_opens(self):
        self.assertTrue(getattr(self.ws, "news_planned", False))


class Readme(unittest.TestCase):
    """What the guide says about starting, Settings and versions. Its links, pictures and names: test_guide.py."""

    PATH = ROOT / "photocraft" / "README.md"

    def setUp(self):
        self.text = self.PATH.read_text("utf-8")

    def test_it_matches_the_app_as_it_is_now(self):
        for button in ("**Set it up**", "**Other ways**", "**Show me**"):  # of the setup and its first removal
            self.assertIn(button, self.text)
        for stale in ("0.29.4", "does not offer Expand", "Engine** section", "Engine section", "Image Edit** panel"):
            self.assertNotIn(stale, self.text)
        for entry in ("Computer", "Cloud services", "Manage models", "Generation", "Toolbar placement",
                      "Interface size", canvas_help.HELP_TITLE):
            self.assertIn(f"Settings › {entry}", self.text)
        self.assertIn("Ctrl+Alt+O", self.text)

    def test_it_says_when_there_is_no_version_to_go_back_to(self):
        self.assertIn("**Update now** installs it, but not while a job runs or results wait for you", self.text)
        self.assertIn("After you installed a version by hand there is none to go back to.", self.text)
        self.assertIn("**Install Roodini for PhotoCraft**", self.text)
        self.assertIn("sh install.sh", (ROOT / "docs" / "install.md").read_text("utf-8"))  # Linux and macOS


if __name__ == "__main__":
    unittest.main()
