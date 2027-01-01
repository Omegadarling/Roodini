# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The guide (photocraft/README.md) and the pages it leads to: their links, pictures and fixed anchors, and that every
control they name is a text in the app. A name that changes in the app fails here until the guide says it too."""

import re
import unittest
from pathlib import Path
from urllib.parse import unquote

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "photocraft" / "README.md"
APP = ROOT / "photocraft" / "roodini_photocraft"
PICTURES = APP / "help"
HOWTO = APP / "howto"  # the hints' pictures (howto.py). The guide may show them too
PAGES = (GUIDE, ROOT / "README.md", ROOT / "SECURITY.md", *(ROOT / "docs" / name for name in (
    "install.md", "models.md", "security.md", "photocraft-design.md", "photocraft-models.md", "screenshots/README.md")))
# The repository's own web address: the guide is copied without docs/, so it links there in full.
WEB = "https://github.com/Omegadarling/Roodini/blob/main/"

# What a help key or button may open. These stay when a heading is reworded.
TOPICS = ("top", "how", "install", "first-removal", "first-edit", "first-picture", "toolbar", "keyboard", "selections", "select",
          "select-next", "select-part", "select-more", "select-words", "select-exact", "select-paint", "select-edges", "remove", "remove-shadows",
          "remove-methods", "dust", "edit", "edit-words", "edit-plain", "edit-whole", "expand", "expand-shape", "generate", "results", "soft", "layers", "save",
          "references", "settings", "models", "computers", "privacy", "cloud", "trouble", "shortcuts", "words",
          "limits", "updates", "old-photos", "photocraft", "companies")
# Old addresses that release notes and other pages still link to.
OLD = ("before-you-start", "choose-a-cloud-model", "cloud-providers-and-models", "edit-the-whole-picture",
       "optional-cloud-services-for-automatic", "if-a-cloud-model-is-missing-or-a-run-stops", "generate-a-picture",
       "select-an-object", "find-or-add-a-comfyui-server", "use-a-different-engine-for-each-mode",
       "edit-with-an-existing-comfyui", "outpaint-a-grown-canvas", "remove-an-object", "existing-server-models",
       "reference-images-and-panel-layout", "what-you-need", "use-comfyuis-python", "managed-engine-models",
       "known-limits", "how-it-works", "technical-details", "where-results-go", "help-shortcuts-and-versions",
       "automatic-edit", "flux-3-image-klein", "qwen-image-21", "fibo-20", "minimax-h3-image", "ideogram-46-dev",
       "moss-anypaint", "moss-image", "sdxl")

# Bold words that are not Roodini's controls: PhotoCraft's own, the system's, and plain emphasis.
PHOTOCRAFT = {"Subject", "Sky", "Inverse", "Select and Mask", "All", "Sample All Layers", "Image", "Mode", "RGB Color",
              "Filter", "Plug-ins", "Select", "View", "Show", "Selection Edges", "Don’t Save", "Adjustments", "Brightness/Contrast", "Vibrance",
              "Photo Filter", "Black & White", "Image Rotation", "Arbitrary", "Crop Tool", "Image Size", "Sharpen", "Smart Sharpen", "Noise",
              "Reduce Noise", "Dust & Scratches", "Auto Color", "Clone Stamp", "Layer", "Flatten Image", "Fit on Screen", "Hide bar", "Contextual Task Bar"}
EMPHASIS = {
    "You show where", "You pick a tool", "An AI model paints", "You get new layers", "and shadow", "whole picture",
    "The five tools", "The computer", "The bar or card", "Move it", "Your photo makes room",
    "Icons without words", "It disappears for a moment", "The gray strip on your photo is PhotoCraft’s", "To get the picture onto your phone,", "PhotoCraft’s shortcuts", "Left", "Right", "Down", "Up", "Page Up", "Page Down",
    "After you keep a result,", "By words (1)", "By a click (2)", "By a box (3)", "The method", "The brush",
    "The words in the text box are for Enter and the green Select only", "The eraser", "The wand", "Only the AI", "What is sent", "The model",
    "draw around the shadow yourself", "Results 1–5", "The sliders button", "An amber line", "change", "be there",
    "On your computer", "With a cloud model", "Some models have no such switch and always change the whole picture",
    "On Roodini’s own engine", "On a ComfyUI of your own", "Between PhotoCraft and Roodini", "Installing", "Room", "What goes out", "Licenses", "Uninstalling",
    "After Keep the selection is gone,", "To look back after Keep,",
    "When you close the picture, PhotoCraft still asks whether to save",
    "The small pictures", "While results wait, PhotoCraft’s dotted outline is hidden,",
    "Did you throw away too much?", "Fewer names in the lists", "Model files of your own", "To uninstall a model", "FLUX.1 Fill needs a Hugging Face login",
    "Newer and larger models", "By SSH", "On this computer", "On another computer", "On another computer of yours", "off", "Your pictures stay on this computer", "Look at every face before you keep a result,", "Only the company itself names the price",
    "(cloud)", "How sharp it is", "Where keys are kept", "To be sure that nothing is sent",
    "one paid picture request", "Generate, edits in a selection and removals", "An edit of the whole picture",
    "References", "A selection has no dotted line", "The log", "Selection", "Mask", "AI engine", "Model", "Prompt",
    "MP", "Seed", "INT8, BF16", "Know what was hidden", "Paint large areas at full sharpness",
    "Keep 16 bits in a result", "Always find a shadow", "Work with PhotoCraft hidden on Linux with Wayland",
    "Update", "Go back", "Uninstall", "Runware · FLUX 3.1",
    "A cable on a wall, a wire before the sky, a scratch", "When Roodini has found a line,",
}
SYSTEM = {"Command Prompt", "Task Manager", "Install Roodini for PhotoCraft", "PhotoCraft with Roodini", "Uninstall Roodini for PhotoCraft"}
KEYS = re.compile(r"^(Ctrl|Cmd|Control|Shift|Alt|Option|Enter|Esc|Up|Down|Tab|click|[A-Z])([+-]\w+)*$")


def slug(heading):
    """GitHub's address for a heading."""
    text = re.sub(r"[*`]|<[^>]+>", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def prose(text):
    """``text`` without its code blocks."""
    return re.sub(r"```.*?```", "", text, flags=re.DOTALL)


def anchors(path):
    text = prose(path.read_text("utf-8"))
    found = re.findall(r'<a id="([^"]+)"></a>', text)
    seen = {}
    for heading in re.findall(r"^#{1,6} +(.+?)\s*$", text, flags=re.MULTILINE):
        name = slug(heading)
        found.append(name if not seen.get(name) else f"{name}-{seen[name]}")
        seen[name] = seen.get(name, 0) + 1
    return found


def links(text):
    return re.findall(r"!?\[[^\]]*\]\(([^)\s]+)\)", text) + re.findall(r'(?:href|src)="([^"]+)"', text)


class Links(unittest.TestCase):
    def test_every_link_to_our_own_pages_leads_somewhere(self):
        for page in PAGES:
            for link in links(prose(page.read_text("utf-8"))):
                with self.subTest(page=page.relative_to(ROOT).as_posix(), link=link):
                    if link.startswith(WEB):
                        target, _, anchor = link[len(WEB):].partition("#")
                        target = ROOT / unquote(target)
                    elif re.match(r"[a-z]+:", link):
                        continue
                    else:
                        target, _, anchor = link.partition("#")
                        target = (page.parent / unquote(target)).resolve() if target else page
                    self.assertTrue(target.exists(), target)
                    if anchor and target.suffix == ".md":
                        self.assertIn(anchor, anchors(target))

    def test_download_on_the_projects_page_means_a_file(self):
        """"Download for Mac" led to a page of steps with Terminal and a program to set up by hand."""
        page = (ROOT / "README.md").read_text(encoding="utf-8")
        links = [link for link in re.findall(r"\[(Download[^\]]*)\]\(([^)]+)\)", page)]
        self.assertTrue(links)
        self.assertEqual([link for link in links if not link[1].endswith((".zip", ".exe", ".dmg", ".AppImage"))], [])
        self.assertEqual(re.search(r"!?\[[^\]]*\]\(([^)]+)\)", page)[1], links[0][1], "the first link of the page")
        self.assertLess(page.index("on Linux]("), page.index("<img"), "two people scrolled past the list of files and still had to look for it")
        for system in ("Windows", "Mac", "Linux"):
            self.assertRegex(page[:page.index("Guide with pictures")], rf"\[[^\]]*{system}\]\(")

    def test_no_link_sends_readers_to_the_older_projects_instructions(self):
        for page in PAGES:
            for link in links(page.read_text("utf-8")):
                if "beckettharriman/openfill" in link:
                    self.assertNotIn("/docs/install", link, page.name)

    def test_each_address_is_there_once(self):
        have = anchors(GUIDE)
        for name in (*(f"help-{topic}" for topic in TOPICS), *OLD):
            self.assertEqual(have.count(name), 1, name)
        self.assertEqual({n for n in have if n.startswith("help-")} - {f"help-{t}" for t in TOPICS},
                         {"help-shortcuts-and-versions"})


class Pictures(unittest.TestCase):
    def test_the_guide_shows_them_and_says_what_they_show(self):
        text = GUIDE.read_text("utf-8")
        shown = re.findall(r"!\[([^\]]*)\]\(roodini_photocraft/help/([^)]+)\)", text)
        self.assertEqual({name for _alt, name in shown}, {p.name for p in PICTURES.iterdir()})
        for alt, name in shown:
            self.assertGreater(len(alt.split()), 3, name)
            with Image.open(PICTURES / name) as picture:
                self.assertLessEqual(picture.width, 1100, name)
            self.assertLess((PICTURES / name).stat().st_size, 200 * 1024, name)
        borrowed = re.findall(r"!\[([^\]]*)\]\(roodini_photocraft/howto/([^)]+)\)", text)
        self.assertGreater(len(borrowed), 5)
        for alt, name in borrowed:
            self.assertGreater(len(alt.split()), 3, name)
            self.assertTrue((HOWTO / name).is_file(), name)

    def test_the_guide_links_no_picture_the_installed_app_lacks(self):
        # README.md is copied beside roodini_photocraft/ in the zip and by the installer; docs/ is not.
        for link in links(GUIDE.read_text("utf-8")):
            if not re.match(r"[a-z]+:|#", link):
                self.assertTrue(link.startswith(("roodini_photocraft/help/", "roodini_photocraft/howto/"))
                                or link == "CHANGELOG.md", link)


class Names(unittest.TestCase):
    """Bold is for what is on the screen."""

    @classmethod
    def setUpClass(cls):
        sources = [*APP.glob("*.py"), *(ROOT / "gimp-roodini" / "roodini").glob("*.py"), ROOT / "models" / "catalog.json"]
        code = "\n".join(p.read_text("utf-8") for p in sources)
        # A sentence written over several source lines, and an f-string's {parts}, read as one text.
        code = re.sub(r'"\s*\n\s*f?"', "", code)
        cls.code = code.replace("’", "'").casefold()

    def on_screen(self, name):
        plain = name.replace("’", "'").casefold()
        if plain in self.code:
            return True
        # "Keep only 1" is written "Keep only {i + 1}".
        words = re.sub(r"\d+", "{", plain).split("{")[0]
        return bool(re.search(r"\d", plain)) and len(words) > 5 and words in self.code

    def test_every_control_the_guide_names_is_in_the_app(self):
        text = prose(GUIDE.read_text("utf-8"))
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
        missing = set()
        for bold in re.findall(r"\*\*(.+?)\*\*", text):
            for name in re.split(r" › ", bold.strip("*").strip()):
                name = name.strip().rstrip(".:")
                if (not name or name in PHOTOCRAFT | EMPHASIS | SYSTEM
                        or name.rstrip(",") in EMPHASIS):
                    continue
                if all(KEYS.match(part) for part in name.split()) or self.on_screen(name):
                    continue
                missing.add(name)
        self.assertEqual(missing, set())

    def test_nothing_is_listed_twice_over(self):
        text = GUIDE.read_text("utf-8")
        for name in sorted(EMPHASIS):
            self.assertIn(name.rstrip(","), text, "an exception nobody needs any more")

    def test_retired_names_stay_out(self):
        text = GUIDE.read_text("utf-8")
        for old in ("Kind of removal", "With its shadow and reflection", "Variations", "Open model manager", "Local text",
                    "Local color", "Local background repair", "Managed ComfyUI", "OpenFill panel",
                    "AI engine not found", "No models installed", "Grow selection", "Show selection overlay"):
            self.assertNotIn(old, text)


class FirstPage(unittest.TestCase):
    def setUp(self):
        self.raw = GUIDE.read_bytes()
        self.text = self.raw.decode("utf-8")
        self.top = self.text.partition("# Every tool")[0]

    def test_newcomers_first_and_the_details_below(self):
        self.assertNotEqual(self.top, self.text)
        for heading in ("## How Roodini works", "## Set it up", "## Your first removal", "## Your first edit",
                        "## Your first picture"):
            self.assertIn(heading, self.top)
        for tool in ("Remove", "Select", "Edit", "Expand", "Generate"):
            self.assertIn(f"**{tool}**", self.top)
        # About a page and a half: what a reader sees, without addresses, pictures, links and the words for the search.
        seen = re.sub(r'<!--.*?-->|<a id="[^"]*"></a>|!\[[^\]]*\]\([^)]*\)|(?<=\])\([^)]*\)', "", self.top)
        self.assertLess(len(re.findall(r"\w[\w’'.-]*", seen)), 850)

    def test_what_holds_for_every_repaired_photo_does_not_stand_under_photocraft_s_filter(self):
        """The steps for dust have no results, no Hold for original and no Discard."""
        dust = self.text.partition('<a id="help-dust">')[2].partition('<a id="help-edit">')[0]
        self.assertIn("Dust & Scratches", dust)
        self.assertNotIn("Discard", dust)
        self.assertIn("**Look at every face before you keep a result,**", self.text.partition('<a id="help-dust">')[0])

    def test_its_line_endings_stay_lf(self):
        self.assertNotIn(b"\r\n", self.raw)


if __name__ == "__main__":
    unittest.main()
