# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What the hints say: the small cards that explain a control while the pointer rests on it.

``HINTS`` holds every one of them by name: its title, its text, the picture that shows how (a file in the folder howto,
without its .jpg; "" for none) and the section of the guide that tells more. ``hint`` gives one as a ``Hint``. A text's
{...} is filled in where the hint is made: ``hint("remove.grow", pixels=4)``."""

from __future__ import annotations

import re
import sys
from pathlib import Path


class Hint(str):
    """A hint's text, a str, so whatever takes a tooltip takes it. What else belongs to the hint goes along: its
    ``title``, ``picture``, ``topic`` (the section of the guide) and ``reason``, why its control is off now ("" while it
    is on)."""

    # These hide str.title: tell a text by isinstance(x, str), never by asking for a method of str.
    title = picture = topic = reason = ""

    def __new__(cls, text, title="", picture="", topic="", reason=""):
        self = super().__new__(cls, text)
        self.title, self.picture, self.topic, self.reason = title, picture, topic, reason
        return self

    def but(self, text=None, **fill) -> Hint:
        """The same hint with another text, or with its {...} filled in. A {...} that is not given stays as it is."""
        words = str(self) if text is None else str(text)
        words = re.sub(r"\{(\w+)\}", lambda found: str(fill.get(found[1], found[0])), words)
        return Hint(words, self.title, self.picture, self.topic, self.reason)

    def section(self, topic) -> Hint:
        """The same hint, and F1 opens the guide at another section; "" leaves it at its own."""
        return Hint(str(self), self.title, self.picture, topic or self.topic, self.reason)

    def off(self, reason) -> Hint:
        """The same hint for a control that is off now, and why."""
        return Hint(str(self), self.title, self.picture, self.topic, reason)


HINTS: dict[str, tuple[str, str, str, str]] = {
    # The toolbar -----------------------------------------------------------------------------------------------------
    "mode.generate": (
        "Generate a picture",
        "Describe it in words. It becomes a new picture, or a new layer in this one.", "generate", "generate"),
    "mode.select": (
        "Select an object",
        "What you point at lights up: click it. Or type what you mean, such as the red cup. Remove and Edit then work on it.",
        "select", "select"),
    "mode.select.card": (
        "Select an object",
        "Click it in a small preview, or type what it is. Remove and Edit then work on it.", "select", "select"),
    "mode.fill": (
        "Edit a part",
        "Select it, write what should change and press Enter. The rest stays as it is.", "edit", "edit"),
    "mode.expand": (
        "Expand the picture",
        "Choose a shape, such as 16:9, or drag an edge outward. Roodini paints what could be there.", "expand",
        "expand"),
    "mode.remove": (
        "Remove an object",
        "Paint over it or click on it, then press Remove it. Roodini paints the background where it was.", "remove", "remove"),
    "bar.hide": (
        "Hide Roodini",
        "Only Joey, the small kangaroo, stays. Click him or press {keys} to bring Roodini back. Running jobs "
        "go on.", "", "toolbar"),
    "bar.name": (
        "Roodini",
        "Drag it to move the whole toolbar. A click hides everything: only Joey, the small kangaroo, stays. Click him or "
        "press {keys} to bring Roodini back.", "", "toolbar"),
    "bar.joey": ("Show Roodini", "Click Joey or press {keys}. Drag him to another place.", "", "toolbar"),
    "bar.move": (
        "Move it",
        "Drag to move it. The whole toolbar comes along and stays where you put it, for every tool. Right-click for more, "
        "such as the way back to its usual place.", "", "toolbar"),
    "bar.layout": (
        "Toolbar placement",
        "Where the toolbar lies, and the way back to buttons with words.", "", "toolbar"),
    "bar.computer": ("The computer that does the work", "{sentence} Click to choose another one.", "", "computers"),
    "bar.save": (
        "Save a picture…",
        "Makes a new file, a JPG or PNG, of the picture as you see it now. Your photo's own file stays as it is.", "", "save"),
    "bar.settings": (
        "Settings and help",
        "The computer, models, paid services, the toolbar's place and size, updates, shortcuts and the guide.", "", "settings"),
    "bar.selected": (
        "How much is selected",
        "{size} pixels. Soft edges count in part. Click to correct the edge.", "", "selections"),
    "bar.selected.most": (
        "Something is selected",
        "It lies in {size} pixels of the picture. Click to correct the edge.", "", "selections"),
    "bar.deselect": (
        "Select nothing",
        "Takes the selection away. The picture stays as it is.", "", "selections"),
    "layers": (
        "Which layers Roodini sees",
        "Roodini looks at \u201c{name}\u201d and the layers under it. The result goes directly above it.",
        "layer-below", "layers"),
    "layers.all": (
        "Which layers Roodini sees",
        "Roodini looks at everything you see. The result goes on top of all layers.", "", "layers"),

    # The Remove bar --------------------------------------------------------------------------------------------------
    "remove.method": (
        "How the gap is filled",
        "Automatic tries the methods that did best for a selection this size. Click to choose one yourself.",
        "", "remove-methods"),
    "remove.method.own": ("How the gap is filled", "{model}. Click to choose another method.", "", "remove-methods"),
    "remove.brush": (
        "Mark by painting",
        "Marks what you paint over, with PhotoCraft's Selection Brush. It works with nothing selected yet.",
        "select-paint", "select-paint"),
    "remove.brush.on": (
        "The brush is in your hand",
        "Paint over what should go. Click again to put the brush down.", "select-paint", "select-paint"),
    "remove.less": (
        "Unmark by painting",
        "Unmarks what you paint over. It changes the marking, never your photo.", "brush-less", "select-paint"),
    "remove.exact": (
        "Make it exact",
        "Turns your rough selection into the exact object in it. With a method you chose yourself, press Grow"
        " afterwards.", "select-exact", "select-exact"),
    "remove.grow": (
        "Make the selection larger",
        "Each click makes it {pixels} px wider all round. Good when a rim of the object is left over.",
        "grow", "remove"),
    "remove.pixels": (
        "How much larger",
        "How many pixels wider the selection gets all round with each click on the button beside this.", "", "remove"),
    "remove.go": (
        "Remove it",
        "Takes out what is selected and paints the background behind it. You then choose one of the results."
        + (" After painting, Enter does the same." if sys.platform == "win32" else ""),
        "remove", "remove"),
    "remove.cast": (
        "Shadows and reflections",
        "The object's own shadow and reflection go too. Select a shadow that does not touch the object "
        "yourself.", "shadows", "remove-shadows"),
    "remove.count": (
        "Results to expect",
        "About how many you can choose from. Click to change the method.", "", "results"),

    "remove.click": (
        "Click on it instead",
        "Then one click on the thing marks it, and you press Remove it.",
        "select", "select"),
    "remove.more": (
        "One more thing",
        "The next thing you click is marked too, and what is marked already stays.",
        "select-add", "select"),
    "remove.whole": (
        "The whole thing",
        "Finds the thing under your dot and marks all of it.", "select", "select"),
    "remove.ring": (
        "Only what you painted",
        "PhotoCraft's brush fills a ring by itself. This takes the inside out again and leaves the painted ring.",
        "", "select-paint"),

    # The new Select bar ----------------------------------------------------------------------------------------------
    "select.pick": (
        "Pick on the picture",
        "While this is lit, a click picks what is under the pointer. PhotoCraft's own tool rests. Esc brings it back.",
        "select", "select"),
    "select.replace": ("New selection", "Each pick replaces what was selected.", "", "select-more"),
    "select.add": (
        "Add to the selection",
        "Each pick is added. Quicker: hold Shift while you click.", "select-add", "select-more"),
    "select.subtract": (
        "Take away",
        "Each pick is taken out of the selection. Quicker: hold Alt while you click.",
        "select-subtract", "select-more"),
    "select.intersect": (
        "Keep the overlap",
        "Only what the pick and the selection share stays. Quicker: hold Shift and Alt.",
        "select-overlap", "select-more"),
    "select.depth": (
        "How much a click takes",
        "At the left the whole thing, such as a person. Each step to the right takes a smaller part: the head, then the "
        "face, then an eye.", "select-part", "select-part"),
    "select.words": (
        "Say what to select",
        "Type it and press Enter: the red cup, all chairs, the second window from the left.",
        "select-words", "select-words"),
    "select.find": ("Find it", "Looks in the whole picture for what you typed, and selects it.", "", "select-words"),
    "select.undo": ("Undo", "Takes the last pick back.", "", "select"),
    "select.exact": (
        "Make it exact",
        "Draw roughly around something with any PhotoCraft tool. This selects the exact object in it.",
        "select-exact", "select-exact"),
    "select.brush": (
        "Paint the selection",
        "Switches on PhotoCraft's Selection Brush. Paint to add, hold Alt to take away. [ and ] change its "
        "size.", "select-paint", "select-paint"),
    "select.edges": (
        "Soft edges",
        "Opens PhotoCraft's Select and Mask: hair, fur, and edges a little tighter or wider.",
        "select-edges", "select-edges"),
    "select.parts": (
        "Add what is attached",
        "Adds what hangs on the object, such as a leash or a string. It is lit in green in the picture: look first.", "", "select"),
    "select.both": (
        "Both of them",
        "What you picked before is selected again, together with this one. Quicker: hold Shift while you click.",
        "select-add", "select-more"),
    "select.next": (
        "What to do with it",
        "Remove it, change it, or cut it out: alone, or on white. Or turn the selection around, to everything else.",
        "", "select-next"),
    "select.rect": (
        "All that is in the box",
        "Selects the box as you drew it, without looking for a thing in it. Then press Remove, or write in Edit what should be there.",
        "select-box", "select-more"),
    "select.model": (
        "Select needs a model of its own",
        "It is downloaded once. Select then works on this computer, also without internet.", "", "models"),

    # The Select card of macOS, Linux and turned views, and Refine ----------------------------------------------------
    "select.point": ("Pick in a preview", "Opens a small preview. Click the object there.", "", "select"),
    "select.box": ("Draw a box", "Drag a box around the object, close to its edges.", "select-box", "select"),
    "select.go": (
        "Select",
        "Selects what you typed. With nothing typed, it opens a small preview to pick in.", "", "select-words"),
    "select.whole": (
        "Attached parts",
        "What hangs on the object comes along: a bin's wheel, a skier's skis, a kite's string.", "", "select"),
    "select.overlay": ("Show the selection", "Shows in color what is selected, in a small preview.", "", "select"),
    "select.refine": (
        "Correct the edge",
        "Opens a small preview where you paint, grow or soften the selection.", "", "select-edges"),
    "refine.overlay": ("In color", "Shows the selection in color over the picture.", "", "select-edges"),
    "refine.matte": (
        "Black and white",
        "White is selected, black is not. Gray is selected in part.", "", "select-edges"),
    "refine.split": (
        "Half and half",
        "The picture on the left, the selection in black and white on the right.", "", "select-edges"),
    "refine.paint": ("Paint to add", "Paint in the preview. What you paint is selected.", "", "select-edges"),
    "refine.erase": (
        "Paint to take away",
        "Paint in the preview. What you paint is no longer selected.", "", "select-edges"),
    "refine.add": ("Add a dot", "Each click adds one round dot. It does not look for an object.", "", "select-edges"),
    "refine.subtract": (
        "Take away a dot",
        "Each click takes one round dot away. It does not look for an object.", "", "select-edges"),
    "refine.undo": ("Undo", "Takes the last correction back.", "", "select-edges"),
    "refine.grow": ("Grow", "Makes the selection wider all round, in pixels.", "", "select-edges"),
    "refine.feather": ("Soften", "Makes the edge softer, in pixels.", "", "select-edges"),
    "refine.reset": ("Reset", "Takes all corrections back.", "", "select-edges"),
    "refine.apply": (
        "Use this selection",
        "Puts it into PhotoCraft. One Undo there takes it back.", "", "select-edges"),

    # Edit and Generate -----------------------------------------------------------------------------------------------
    "words.generate": (
        "Describe the picture",
        "What it shows, where, and in what light. Enter runs it, Shift+Enter starts a new line.", "", "generate"),
    "words.fill": (
        "Say what should change",
        "Enter runs it, Shift+Enter starts a new line, Up and Down bring back earlier texts.", "", "edit-words"),
    "words.describe": (
        "Say what should be there",
        "This model paints what you describe: a blue wool coat, not \u201cmake the coat blue\u201d. Name only what is new. "
        "Enter runs it, Shift+Enter starts a new line.", "", "edit-words"),
    "words.expand": (
        "What the new area shows",
        "You can leave it empty. The picture then simply goes on.", "", "expand"),
    "words.next": ("What comes next", "For your next picture or change. It does not run by itself: press the button when this one is finished.", "", "results"),
    "card.recent": ("A picture you made", "Click to open it. Shift-click to use its words, shape and references again. {size} px.", "", "generate"),
    "card.recent.show": (
        "Show this picture",
        "Puts picture {number} of {count} in front. Shift-click to use its words, shape and references again.", "", "generate"),
    "card.history": ("Earlier texts", "What you wrote before. Click one to use it again.", "", "edit"),
    "card.expand": ("Expand", "Opens Expand, which makes the picture larger.", "", "expand"),
    "card.edit": ("Edit", "Opens Edit, which changes a part of the picture.", "", "edit"),
    "card.model": (
        "The AI model that paints",
        "Automatic tries the ones that suit your words, and you keep the best result. Click to choose one "
        "yourself.", "", "models"),
    "card.model.own": ("The AI model that paints", "{model}. Click to choose another one.", "", "models"),
    "card.count": (
        "How many results",
        "Each one is a layer, and you choose one afterwards. More take longer.", "", "results"),
    "card.count.automatic": (
        "How many results",
        "You get {count}. With Automatic the model that suits your words best comes first.", "", "results"),
    "card.count.one": (
        "How many results",
        "This model makes one result. Your number stays for other models.", "", "results"),
    "card.references": (
        "Pictures to follow",
        "Pictures the model should copy from: a face, a pattern, a style. Not every model can use them.",
        "", "references"),
    "card.able": (
        "Models that can use them",
        "Lists the models that take all the pictures you added.", "", "references"),
    "card.settings": ("Settings for every run", "Things to avoid, a fixed seed, and how much may change.", "", "edit"),
    "card.make": (
        "Point at it",
        "Then click the thing in the picture, and Edit goes on with your words. PhotoCraft's own selection tools "
        "work too.", "select", "selections"),
    "card.make.card": (  # where Select is a card with a small preview (canvas_live.possible)
        "Point at it",
        "Opens Select. Click the thing in its small preview, and Edit goes on with your words. PhotoCraft's own selection "
        "tools work too.", "select", "selections"),
    "card.back": (
        "The background",
        "Selects everything around the main thing in the picture, and Edit goes on with your words. What stands in front stays as it is.",
        "", "selections"),
    "card.all": (
        "The whole photo",
        "Selects everything. To change one thing in it, select only that: the rest then stays as it is.",
        "", "edit-whole"),
    "card.whole.generate": (
        "Fill the whole picture",
        "The new layer covers the whole picture. The selection stays as it is.", "", "generate"),
    "card.only.generate": ("Fill only the selection", "The new layer covers only what is selected.", "", "generate"),
    "card.whole.fill": (
        "Change the whole picture",
        "The whole picture and your words go to the model. The result covers everything.", "", "edit-whole"),
    "card.only.fill": ("Change only the selection", "The rest of the picture stays as it is.", "", "edit-whole"),
    "card.ratio": ("The picture's shape", "Wide, square or tall.", "", "generate"),
    "card.size": (
        "How large it gets",
        "In megapixels (MP). Printed, 1 MP is enough for a postcard, 2 MP for half a page and 4 MP for a full page. The figure beside it is "
        "what the model really draws.", "", "generate"),
    "card.target": (
        "New image or new layer",
        "New image opens a picture of its own. New layer puts it into this one.", "new-or-layer", "generate"),
    "card.soft": ("Blurrier than your picture", "{detail} Select a smaller area for more detail.", "", "soft"),
    "go.generate": (
        "Generate",
        "Makes the picture from your words. You then choose one of the results.", "generate", "generate"),
    "go.fill": (
        "Run edit",
        "Changes what is selected the way you wrote it. You then choose one of the results.", "edit", "edit"),
    "run.chosen": ("Set for every run", "These settings stay until you reset them.", "", "edit"),
    "run.reset": (
        "Back to the usual settings",
        "A new chance each time, nothing to avoid, and the usual amount of change.", "", "edit"),
    "run.amount": (
        "How much may change",
        "At 1.00 the selection is painted anew. Lower values keep more of what is there.", "", "edit"),
    "run.seed": (
        "Seed",
        "The number that decides the chance in a result. The same number gives the same result again.", "", "words"),
    "run.random": ("A new chance each time", "Every run then comes out differently.", "", "words"),
    "run.avoid": (
        "Things to avoid",
        "What should not appear, such as text or people. Not every model follows it.", "", "edit"),

    # Expand ----------------------------------------------------------------------------------------------------------
    "expand.canvas": (
        "Drag an edge",
        "Drag an edge or a corner outward. The part with the small squares is what gets added.", "expand", "expand"),
    "expand.shape": (
        "The picture's shape",
        "Wide, square or tall: the four numbers fill themselves in. Also where the new room goes: on both sides, or on "
        "one. Nothing is ever cut off.", "", "expand-shape"),
    "expand.more": (
        "A little more",
        "Adds {pixels} px on this side. The Up key in the field does the same.", "", "expand"),
    "expand.less": (
        "A little less",
        "Takes {pixels} px off this side. The Down key in the field does the same.", "", "expand"),
    "expand.field": ("Pixels on this side", "How much to add here. 0 adds nothing.", "", "expand"),
    "expand.reset": ("Start again", "Sets all four sides back to 0.", "", "expand"),
    "go.expand": (
        "Expand",
        "Makes the picture larger and paints the new area. You then choose one of the results.", "expand", "expand"),

    # Results and running jobs ----------------------------------------------------------------------------------------
    "results.show": ("Show this result", "Puts it into your picture. The others stay hidden.", "", "results"),
    "results.hold": (
        "See the original",
        "While you hold the button down, your photo looks as it did before all of Roodini's changes.", "hold", "results"),
    "results.compare": (
        "Side by side",
        "Shows the original beside this result, or two results. Turn the mouse wheel over them to come closer.",
        "compare", "results"),
    "compare.left": (
        "The left picture",
        "Puts the original, the photo as it was before this step or another result beside the one in your picture.", "", "results"),
    "compare.changed": (
        "Show what changed", "A thin line around what this result paints over. Outside it your photo is as it was.", "", "results"),
    "results.discard": (
        "Discard",
        "Takes all these results out. Bring back returns them until you run again.", "", "results"),
    "results.more": (
        "More results",
        "Makes more to compare, with the same settings and the same selection.", "", "results"),
    "results.like": (
        "More like this one",
        "Makes more pictures that take after the one you see: the same look, another view of it.", "", "results"),
    "results.method": ("Try another method", "Adds one result with a method you choose.", "", "remove-methods"),
    "results.all": (
        "Keep all",
        "Every result stays as a layer. Only the one you chose is visible.", "keep-all", "results"),
    "results.keep": (
        "Keep",
        "Keeps the one you see and takes the others out. Bring back returns them until you run again."
        + (" Enter does the same." if sys.platform == "win32" else ""), "", "results"),
    "results.change": (
        "Change this one",
        "Keeps this picture and opens Edit, to change one thing in it. Bring back returns the others until you run again.", "change-this", "generate"),
    "results.star": (
        "Your rating",
        "For your own records, on this computer. Click the same star again to clear it.", "", "settings"),
    "results.note": ("Your note", "For your own records, on this computer.", "", "settings"),
    "results.before": ("Earlier results", "Shows the ones before these.", "", "results"),
    "results.after": ("Later results", "Shows the ones after these.", "", "results"),
    "job.preview": ("Preview", "Shows the picture while it is being painted.", "", "results"),
    "job.cancel": ("Cancel", "Stops the job. Your picture stays as it is.", "", "results"),
    "job.finished": ("Use what is finished", "Stops the rest and shows you the finished results.", "", "results"),
    "job.show": ("Show the results", "What you have written stays, and is in the box again after you keep or discard.", "", "results"),
    "held.discard": (
        "Discard",
        "Takes the finished results away. Bring back returns them until you run again.", "", "results"),
    "held.new": ("Open as a new picture", "Leaves your picture alone and opens the result beside it.", "", "results"),
    "held.add": ("Add it anyway", "Puts the results into their picture, as new layers, and shows it.", "", "results"),

    # Small cards -----------------------------------------------------------------------------------------------------
    "history.clear": (
        "Forget them all",
        "Deletes these texts from this computer. Undo brings them back while this card is open.", "", "edit"),
    "history.undo": ("Undo", "Brings the deleted texts back.", "", "edit"),
    "refs.add": ("Add a picture", "From your computer: PNG, JPEG or WebP.", "", "references"),
    "refs.clear": ("Empty the list", "Takes every picture off the list. The files stay.", "", "references"),
    "refs.remove": ("Take it off the list", "The file stays.", "", "references"),
    "refs.up": ("Move it up", "The order decides its number, which you can use in your words.", "", "references"),
    "refs.down": ("Move it down", "The order decides its number, which you can use in your words.", "", "references"),
    "grow.field": ("Pixels for each click", "How much one click on Grow adds, from 1 to {most}.", "", "remove"),
    "grow.set": ("Use this amount", "Each click on Grow then adds this much.", "", "remove"),
    "view.command": ("PhotoCraft's view", "Changes only how you see the picture, never the picture.", "", "toolbar"),
    "method.choose": ("Use this one", "{about}", "", "models"),
    "method.manage": ("Manage models", "Get more models, or remove some.", "", "models"),

    # The ways to the setup of the AI, on the cards and in Settings ---------------------------------------------------
    "setup.open": ("Set up Roodini", "Puts the AI on this computer, and shows how far that is.", "", "install"),
    "setup.first": ("Get it first", "This part is downloaded next. The others wait for it.", "", "install"),
    "setup.go_on": ("Go on", "It goes on where it stopped. Nothing is downloaded twice.", "", "install"),

    # Settings --------------------------------------------------------------------------------------------------------
    "settings.guide": (
        "The guide",
        "Opens the guide in your browser. It is on this computer and needs no internet.", "", "top"),
    "settings.computer": (
        "Computer",
        "Which computer does the AI work.", "", "computers"),
    "settings.cloud": ("Cloud services", "Paid services on the internet. Off until you turn them on.", "", "cloud"),
    "settings.models": (
        "Manage models",
        "Get models, remove them, and choose which ones each tool lists.", "", "models"),
    "settings.generation": (
        "Generation",
        "How long a model works on a picture, how closely it follows your words, and how the edges blend in.",
        "", "settings"),
    "settings.layout": ("Toolbar placement", "Where the toolbar lies, and a smaller one.", "", "toolbar"),
    "settings.help": (
        "Help and shortcuts",
        "What each tool does, the keys, the guide and the version.", "", "shortcuts"),
    "settings.privacy": (
        "Privacy and uninstalling",
        "Opens the guide: what leaves this computer, what is kept where, and how to get rid of it.", "", "privacy"),
    "settings.rate": (
        "Rate results",
        "Adds stars and a note to the results, for your own records on this computer.", "", "settings"),
    "settings.hints": ("Hints", "These small cards: with pictures, with words only, or none at all.", "", "settings"),
    "settings.size": (
        "Interface size",
        "Larger or smaller toolbars, cards and text, at once. Automatic follows your screen.",
        "", "settings"),
    "size.larger": (
        "Larger letters", "Makes all of Roodini one size larger, at once. Every size is in Settings, Interface size.", "", "settings"),
    "size.smaller": ("Smaller letters", "Makes all of Roodini one size smaller again.", "", "settings"),
    "layout.place": ("Put it here", "Moves the toolbar to this place.", "", "toolbar"),
    "layout.clear": (
        "The photo makes room",
        "When a photo opens, Roodini shows it smaller and higher up, so that the toolbar lies beside it. A view you "
        "choose yourself stays.", "", "toolbar"),
    "layout.compact": ("Smaller toolbar", "Shows the tools as icons. Only the one in use has its name.", "", "toolbar"),
    "layout.remember": ("Remember positions", "Toolbars and cards come back where you left them.", "", "toolbar"),
    "layout.restore": ("Usual places", "Puts every toolbar and card back where it was at first.", "", "toolbar"),
    "settings.update": (
        "Updates",
        "Whether there is a newer Roodini, and the one click that installs it.", "", "updates"),
    "update.go": (
        "Update now",
        "Downloads the new version, tries it and opens it. If it does not work here, the version you have now comes back.",
        "", "updates"),
    "update.later": ("Later", "It stays in Settings.", "", "updates"),
    "update.stop": ("Stop", "What is downloaded already is kept for the next time.", "", "updates"),
    "update.look": ("Look now", "Asks GitHub which version of Roodini is the newest.", "", "updates"),
    "update.daily": (
        "Look once a day",
        "Roodini asks GitHub which version is the newest. It sends nothing else.", "", "updates"),
    "update.by_itself": (
        "Install by itself",
        "A new version is downloaded while you work, and installed after you close PhotoCraft.", "", "updates"),
    "help.back": (
        "Go back a version",
        "Brings back the version you had before. Your settings and models stay.", "", "updates"),
    "help.stay": ("Stay on this version", "Roodini then keeps the version you are using now.", "", "updates"),

    # Computers and the AI engine -------------------------------------------------------------------------------------
    "computer.add": (
        "Add a computer",
        "One in your network where ComfyUI runs. You need its address.", "", "computers"),
    "computer.choose": ("Choose the computer", "It then does the AI work for every tool.", "", "computers"),
    "computer.tool": ("Choose the computer", "It then does the AI work for this tool.", "", "computers"),
    "computer.each": (
        "One for each tool",
        "Select, Remove, Edit and Generate can then work on different computers.", "", "computers"),
    "computer.check": ("Check", "Asks the computer whether it is there, and what it can do.", "", "computers"),
    "computer.logs": (
        "View logs",
        "Opens the folder with Roodini's records. Useful when something fails.", "", "trouble"),
    "computer.setup": (
        "AI engine settings",
        "Roodini's own AI engine: where it is, when it starts and when it stops.", "", "computers"),
    "computer.settings": ("Computer settings", "All your computers, and a new one.", "", "computers"),
    "computer.address": ("The address", "Its name or number and the port, such as studio:8188.", "", "computers"),
    "computer.name": ("A name for it", "What the menus show. Left empty, they show the address.", "", "computers"),
    "computer.save": ("Save it", "Adds it to the list. Nothing changes until you choose it.", "", "computers"),
    "computer.remove": ("Remove it", "Takes it off the list. Nothing changes on that computer.", "", "computers"),
    "computer.again": ("Try again", "Asks the same computer once more.", "", "trouble"),
    "computer.other": ("Choose another computer", "The tools then work on that one.", "", "computers"),
    "computer.back": ("Go back", "Returns to the computer you used before.", "", "computers"),
    "stored.what": (
        "Stored copies",
        "Copies of your pictures that earlier runs left with the AI engine. Your PhotoCraft files are not "
        "among them.", "", "privacy"),
    "stored.delete": ("Delete the copies", "Asks once more first. Your PhotoCraft files stay.", "", "privacy"),
    "stored.keep": ("Keep them", "Nothing changes.", "", "privacy"),
    "stored.confirm": (
        "Delete for good",
        "The copies cannot be brought back. Your PhotoCraft files stay.", "", "privacy"),
    "engine.folder": (
        "ComfyUI's folder",
        "Where the AI engine is. For a ComfyUI of your own, the folder that holds main.py.", "", "computers"),
    "engine.browse": ("Browse", "Choose the folder in a window.", "", "computers"),
    "engine.autostart": (
        "Start it with PhotoCraft",
        "The first run then does not wait about a minute for it. Without the tick it stays off until you start it.", "", "computers"),
    "engine.idle": (
        "Stop it when idle",
        "Frees the graphics card after this many minutes without work. 0 keeps it running.", "", "computers"),
    "engine.extra": (
        "Extra options",
        "For people who know ComfyUI, such as --lowvram for a small graphics card.", "", "computers"),
    "engine.start": (
        "Start the AI engine",
        "It starts now, and stays on until you close PhotoCraft or it has nothing to do. Your settings stay as they are.", "", "computers"),
    "engine.stop": (
        "Stop the AI engine",
        "Frees the graphics card now. It starts again with the next run.", "", "computers"),
    "engine.save": ("Save", "Keeps these settings.", "", "computers"),

    # Paid services ---------------------------------------------------------------------------------------------------
    "cloud.use": (
        "Use cloud services",
        "Paid companies can then do the AI work. A run that costs money says so first.", "", "cloud"),
    "cloud.automatic": (
        "Let Automatic use them",
        "Automatic may then choose a paid service by itself. Models you choose work either way.", "", "cloud"),
    "cloud.pictures": (
        "Send pictures",
        "A company may then receive the whole picture, not only the selection.", "", "privacy"),
    "cloud.provider": ("What it can do", "{role} Ticked, Roodini may use it.", "", "cloud"),
    "cloud.key": (
        "Your key",
        "You get it from the company. It is stored on this computer, protected for you.", "", "cloud"),
    "cloud.key.save": ("Save the key", "Stores it on this computer, protected for you.", "", "cloud"),
    "cloud.key.forget": ("Forget the key", "Deletes it from this computer.", "", "cloud"),
    "cloud.local": ("Your computers only", "Takes all three ticks away. Save to keep it so.", "", "cloud"),
    "cloud.save": ("Save", "Keeps these ticks. Keys are saved at once.", "", "cloud"),
    "cloud.open": ("Cloud services", "The ticks and your keys.", "", "cloud"),
    "cloud.model.add": (
        "Add this model",
        "Puts it in the model list of {tools}. This does not turn cloud services on.", "", "cloud"),
    "cloud.model.remove": ("Take it off", "The tools then no longer offer it.", "", "cloud"),
    "cloud.model.tool": ("Offer it here", "Ticked, this tool's list offers the model.", "", "cloud"),
    "cloud.model.details": ("About this model", "{detail}", "", "cloud"),
    "cloud.refresh": ("Look for new models", "Fetches the public list. No picture and no key is sent.", "", "cloud"),
    "cloud.catalog": ("All of them", "This company's picture models that Roodini can use.", "", "cloud"),
    "cloud.added": ("Added", "The ones you added to your tools.", "", "cloud"),

    # Models ----------------------------------------------------------------------------------------------------------
    "models.installed": ("Installed", "The models this computer has.", "", "models"),
    "models.available": ("Available", "Models you can get, what each is for, and its size.", "", "models"),
    "models.source": ("Whose models", "Those of your computer, or of a paid service.", "", "models"),
    "models.find": ("Find a model", "Type a part of its name.", "", "models"),
    "models.tool": ("Only for one tool", "Lists the models that tool can use.", "", "models"),
    "models.show": ("Offer it", "Ticked, every tool it works in offers it.", "", "models"),
    "models.scope": (
        "Where it is offered",
        "Global: in every tool it works in. Per mode: only in the tools you tick.", "", "models"),
    "models.mode": ("Offer it here", "Ticked, this tool's list offers the model.", "", "models"),
    "models.all": (
        "Per mode for all",
        "Every installed model is then offered only in the tools you tick.", "", "models"),
    "models.get": (
        "Get it",
        "Downloads the model, and the extra parts it needs in ComfyUI. You can go on working meanwhile.", "", "models"),
    "models.stop": ("Stop", "What is already here stays, so you can go on later.", "", "models"),
    "models.parts": ("Install its parts", "This model needs extra parts in ComfyUI. Roodini adds them.", "", "models"),
    "models.delete": (
        "Uninstall it",
        "Deletes the model from this computer. Roodini asks first, and names the files that go and those that stay.", "",
        "models"),
    "models.details": ("About this model", "{detail}", "", "models"),
    "models.key": (
        "Hugging Face key",
        "Free. A few models need it, because you accept their license there first.", "", "models"),
    "models.key.save": (
        "Save the key",
        "Stores it on this computer, protected for you. It is sent only to Hugging Face.", "", "models"),
    "models.key.forget": ("Forget the key", "Deletes it from this computer.", "", "models"),
    "models.refresh": (
        "Look again", "Also finds model files you have put into ComfyUI's folders yourself.", "", "models"),
    "models.before": ("Earlier in the list", "Shows the models before these.", "", "models"),
    "models.after": ("Further down the list", "Shows the models after these.", "", "models"),
    "models.size": ("Larger or smaller", "Drag either bottom corner to resize this list.", "", "models"),

    # Generation ------------------------------------------------------------------------------------------------------
    "gen.steps": ("Steps", "More add detail and take longer. 20 to 30 is usual.", "", "settings"),
    "gen.cfg": (
        "How closely it follows",
        "How strictly the result keeps to your words. 5 to 8 is usual. Higher can look harsh.", "", "settings"),
    "gen.grow_percent": (
        "How far it may paint",
        "How far past the selection it may paint, so that the edges blend. At 15, with the softness at 6, Roodini goes by the shape of what you marked.",
        "", "settings"),
    "gen.feather_percent": ("Soft edge", "How softly the new layer fades into the picture. At 6, with the margin at 15, Roodini decides.", "", "settings"),
    "gen.auto_feather": (
        "Soften the edge",
        "Softens the selection's edge inward before an edit, so that no seam shows.", "", "settings"),
    "gen.auto_feather_percent": (
        "How much is soft",
        "A higher share blends more, and keeps less of the edit near the edge.", "", "settings"),
    "gen.fibo_edit_mode": (
        "How FIBO works",
        "Preserve keeps the shapes and changes their look. For a new object FIBO always uses Replace.", "", "settings"),
    "gen.fibo_context_mode": (
        "What FIBO sees",
        "The area around the selection keeps fine detail. The full image matches the light better.", "", "settings"),
    "gen.fibo_context_percent": (
        "How much around it",
        "More helps the result fit in. Less keeps finer detail.", "", "settings"),
    "gen.fibo_boundary_match": (
        "Match the colors",
        "Shifts the result's colors to those at the selection's edge.", "", "settings"),
    "gen.fibo_boundary_strength": ("How strongly", "High values can tint the whole result.", "", "settings"),
    "gen.save": ("Save", "Keeps these settings for the next runs.", "", "settings"),

    # Save a picture -----------------------------------------------------------------------------------------------------
    "save.one": ("The picture", "The new version alone, as you see it now.", "", "save"),
    "save.both": (
        "Before and after",
        "One picture with the photo as it was at the left and the new version at the right.", "", "save"),
    "save.words": ("Before and After", "Small words in a corner of each half, so that everybody knows which is which.", "", "save"),
    "save.name": ("The new file's name", "Your photo keeps its own. A name that is taken is never used without asking.", "", "save"),
    "save.jpg": ("JPG", "Opens everywhere. The usual choice for a photo. Saved in very high quality, {quality} of 100.", "", "save"),
    "save.png": ("PNG", "Larger, without any loss, and it keeps see-through parts.", "", "save"),
    "save.folder": ("Another folder", "Choose where the new file goes. Else it lies beside your photo.", "", "save"),
    "save.ai": (
        "A note about AI",
        "Goes into the file, not onto the picture: picture programs and some web sites show it.", "", "save"),
    "save.go": ("Save", "Writes the picture as you see it now, in full size, as a new file.", "", "save"),
    "save.replace": ("Replace it", "The file that is there is gone afterwards.", "", "save"),
    "save.other": ("Use another name", "Puts a free name into the field.", "", "save"),

    # The line under a tool -------------------------------------------------------------------------------------------
    "line.close": ("Close this message", "It also goes when you run again.", "", "results"),
    "line.details": ("Details", "The technical text, for a report.", "", "trouble"),
    "line.copy": ("Copy", "Copies the technical text.", "", "trouble"),
    "line.more": ("More", "Shows what else there is to say about this run.", "", "results"),
    "edit.photocraft": (
        "PhotoCraft does this", "Opens it in PhotoCraft. There you move a slider, and nothing else in your photo changes.", "", "edit"),
    "edit.plain": (
        "Cut out, not painted", "Cuts the thing out exactly and puts it on a plain color, or on nothing. Everything else is only hidden, and Undo beside the line here brings it back.", "", "edit-plain"),
    "edit.anyway": (
        "Run it all the same", "The chosen model does not see what is there now. It paints something new from your words, and you can discard it.", "", "edit"),
    "card.mine": ("Change my photo", "Opens Edit with your words. There you choose what changes.", "", "edit"),
    "card.new": ("Make a new picture", "Paints something new from your words. Your photo stays as it is.", "", "generate"),
    "edit.select": ("Select what you wrote", "Selects it in place of what is selected now, and the edit runs.", "", "edit"),
    "edit.keep": ("Keep this selection", "Runs the edit on what is selected now.", "", "edit"),
    "do.start": ("Start it", "Starts the AI engine now. Your settings stay as they are.", "", "computers"),
    "do.computer": ("Choose another computer", "Shows the computers you can use.", "", "computers"),
    "do.setup": ("Computer settings", "Roodini's own AI engine on this computer.", "", "computers"),
    "do.models": ("Manage models", "Get the model that is missing.", "", "models"),
    "do.model": ("Choose model", "Take another model for this tool.", "", "models"),
    "do.cloud": ("Cloud services", "The ticks and keys for paid services.", "", "cloud"),
    "do.box": ("Draw a box", "Drag a box around the object instead of clicking it.", "select-box", "select"),
    "do.log": ("View logs", "Opens the folder with Roodini's records.", "", "trouble"),
    "do.again": ("Try again", "Runs the same thing once more.", "", "trouble"),
    "do.bring": ("Bring back", "Puts the results that were taken out back into the picture.", "", "results"),
    "do.save": ("Save a picture", "Makes a new file, a JPG or PNG. Your photo's own file stays as it is.", "", "save"),
    "do.soft": (
        "Soft shadow", "Draws a soft gray shadow where it stands, without AI. Undo takes it away.", "", "edit-plain"),
    "do.hold": (
        "Hold for original",
        "While you hold it, the photo looks as it did before Roodini's changes. Let go, and they are back. "
        "On the keyboard hold the space bar or Enter.", "", "results"),
    "do.folder": ("Show in folder", "Opens the folder with the new file.", "", "save"),
    "do.next": ("Next photo", "Opens another photo from the same folder. This one stays open in its tab.", "", "save"),
    "do.person": ("The whole person", "Selects all of the person instead. Your words stay.", "", "selections"),
    "do.all": ("All of it", "Selects the larger thing you clicked on. Your words stay.", "", "selections"),
    "do.else": ("Something else", "Lets you click once more. Your words stay.", "", "selections"),
    "do.point": (
        "Point at it", "Takes these results out and lets you click what should change. Your words stay, and the results can be "
        "brought back.", "", "selections"),
    "do.tour": ("The other tools", "Shows in four short steps what else Roodini can do.", "", "toolbar"),
    "do.better": ("Get one more part", "Roodini downloads it, and Remove uses it from then on.", "", "install"),
    "do.shadow": ("Leave it in the photo", "Adds one more result that takes out only what you marked.", "", "remove-shadows"),
    "do.strip": (
        "Hide PhotoCraft's strip",
        "The gray strip with Deselect goes. PhotoCraft's Window menu brings it back: Contextual Task Bar.", "", "toolbar"),
    "do.mark": (
        "Mark them", "Puts these results away and marks what stands behind as well. Click one more then adds the next thing.",
        "select-add", "select"),
    "do.outline": ("Show it", "Switches PhotoCraft's outline around selections on again.", "", "selections"),
    "do.unmask": (
        "Leave Quick Mask",
        "The same as pressing Q in PhotoCraft. What you painted becomes the selection.", "", "selections"),
}


def hint(name: str, /, **fill) -> Hint:
    """The hint called ``name``, its {...} filled in. A name that is not in the table raises KeyError."""
    title, text, picture, topic = HINTS[name]
    return Hint(text, title, picture, topic).but(**fill)


def picture(name: str) -> Path:
    """The file of the picture ``name``, drawn at twice the size the hints show it."""
    return Path(__file__).with_name("howto") / f"{name}.jpg"
