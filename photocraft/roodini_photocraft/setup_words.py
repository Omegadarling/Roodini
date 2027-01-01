# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Every sentence of the setup, in one place. A screen: a title, lines, at most one bright button, other buttons, small links.
A button is (action, words); setup_run and first_window know the actions. {x} is filled in by setup_view.view.

``tests/test_setup_words.py`` holds the rules: short sentences, no technical words, one bright button, room on the card."""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Screen:
    title: str
    lines: tuple[str, ...] = ()
    main: tuple[str, str] | None = None
    more: tuple[tuple[str, str], ...] = ()
    links: tuple[tuple[str, str], ...] = ()
    auto: str = ""  # what goes on without a click
    below: tuple[str, ...] = ()  # small, under the table: where things lie, for whoever wants to know


def s(title: str, *lines: str, main=None, more=(), links=(), auto: str = "", below=()) -> Screen:
    return Screen(title, lines, main, tuple(more), tuple(links), auto, tuple(below))


# What a part is called: by what one can do with it, never by a model's name.
ABILITY = {"engine": "The AI engine", "small": "Remove small things", "people": "Remove people and large things",
           "select": "Select with a click or a word", "change": "Change things, make new pictures"}
TOOL = {"small": "removing small things", "people": "removing people and large things", "select": "selecting things", "change": "changes to your photos"}  # in a sentence

BACK, PAUSE, NOW, AGAIN = ("back", "Back"), ("pause", "Pause"), ("now", "Try now"), ("again", "Try again")
WAYS, WHAT, DETAILS = ("ways", "Other ways"), ("what", "What gets installed"), ("details", "Details")
SHOW, SKIP = ("show", "Show me"), ("skip", "Skip")
COMPUTER, PAID = ("computer", "Use another computer"), ("paid", "Use a paid service")
OPEN_PC, DEMO = ("photocraft", "Open PhotoCraft"), ("demo", "Show me a removal")

# ---- before the window -------------------------------------------------------------------------------------------------------
# On the download page beside one link and two pictures; the same lines are "Read me.txt" in the zip.
PAGE = ("Download Roodini for Windows, 40 MB.", "Open the downloaded file, then the folder in it, and double-click Install Roodini for PhotoCraft.",
        "If Windows asks whether to run it, click Run.", "That is all. Roodini gets everything else and opens by itself.")
PAGE_BLOCKED = ("Windows says it blocked the file, and there is no Run button? Right-click the downloaded file, choose Properties, "
                "tick Unblock, click OK, and open it again.")
CONSOLE = "Roodini is getting ready. A window opens in a few seconds."
# What the black window says when the setup window cannot open. Each ends with "Press any key to close this window."
CONSOLE_FAILS = {
    "unzip": "Please unzip the whole folder first: right-click the zip file, Extract All. Then open this file there again.",
    "windows": "Roodini needs Windows 10 version 1803 or newer. Please install the Windows updates first.",
    "damaged": "A part of Roodini is damaged. Please download Roodini again and open the new file.",
    "offline": "Roodini could not reach the internet. Please check the connection and open this file again.",
    "running": "Roodini is open. Please close PhotoCraft first, then open this file again.",
    "refused": "Windows did not let Roodini start. On a company computer, ask the person who looks after it.",
}

# ---- the one question ----------------------------------------------------------------------------------------------------------
PITCH = "Take people and things out of your photos, change them, or make new pictures. It is free, and your photos stay on this computer."
KIND = {  # {can}: the bold sentence, by Proposal.kind
    "all": "This computer can do all of it.",
    "most": "This computer can do most of it. Removing people and other large things works too, but comes out less clean here.",
    "memory": "This computer can do most of it. Removing people and other large things needs more memory to come out clean.",
    "unread": "This computer can do most of it. Whether its graphics card can do the rest shows once the AI has started.",
    "shared": "This computer can remove things. Whether its graphics chip can do more shows once the AI has started.",
    "small": "This computer can remove things. It takes a little longer, because it has no graphics card that the AI can use. "
             "Changes and new pictures need another computer or a paid service. You can add one later.",
    "small-card": "This computer can remove things. Changes and new pictures need a graphics card with more memory, another computer "
                  "or a paid service. You can add one later.",
}
LINE = {  # {amber}: at most two of these, by Proposal.lines
    "driver": "Your graphics card also needs a newer driver. Roodini shows you where to get it while the rest downloads.",
    "room": "Drive {drive} has no room for all of it. Left out for now: {names}.",
    "new-card": "Roodini is new on {brand} cards. It tries yours out early and tells you if it does not work.",
    "letters": "It goes into {folder}, because one part cannot read a letter in your user name.",
    "moved": "Drive {full} is too full, so it goes on drive {drive}.",
    "tight": "Drive {drive} is nearly full. Some more room would help the whole computer.",
    "costs": "This connection may cost money for every gigabyte.",
    "plug": "Please plug the computer in.",
}
WITH_PC = "PhotoCraft, the free photo editor Roodini works in, comes along."  # {pc}, when it is not there yet
NEW_PC = "Your PhotoCraft is brought up to date as well."  # {pc}, when it is too old
S: dict[str, Screen] = {}
S["look"] = s("Set up Roodini", "Looking at this computer…", auto="2 to 3 seconds")
S["plan"] = s("Set up Roodini", PITCH, "{can}", "{get} to download, about {time} on a normal home line. You can try your first removal after {first}.",
              "{pc}", "{amber}", "It goes on drive {drive}, which has {free} free.",
              main=("start", "Set it up"), more=[("place", "Change the place"), WAYS], links=[WHAT])
S["place"] = s("Where should it go?", "The AI needs {n} in one folder that stays on this computer.", "{no}", main=("use", "Use drive {drive}"),
               more=[("folder", "Choose a folder"), BACK])
PLACE_NO = {  # {no}: why a chosen folder cannot work
    "cloud": "This folder is copied to the internet by {name}. The AI needs one that stays on this computer.",
    "usb": "This drive can be unplugged. The AI needs one that is always there.",
    "network": "This folder is on another computer. The AI needs a drive inside this one.",
    "format": "This drive cannot hold files this large. It would have to be formatted with NTFS.",
    "letters": "One part cannot open a folder with the letter {letter} in its name. Choose another one.",
    "long": "This folder lies inside too many others. Choose one directly on the drive.",
    "room": "This drive has {free} free, and the AI needs {n}.",
    "filled": "Drive {drive} has only {free} free now, and the AI needs {n}.",
    "write": "Windows does not let Roodini write there.",
}
S["ways"] = s("Other ways", "You can change this later in Settings.", main=("use", "Use this"), more=[BACK])
WAY = {  # the rows of "ways", each with a dot; the way in use is chosen
    "here": ("This computer does the AI work", "Free, and your photos stay here. What Roodini suggests."),
    "theirs": ("I already have ComfyUI", "Roodini uses it, and adds its own parts to it. Found: {path}"),
    "computer": ("Another computer of mine", "One in the same network, with ComfyUI running on it."),
    "paid": ("A paid service", "You pay it for each picture, and it gets to see the photos you work on."),
    "none": ("No AI for now", "PhotoCraft and Roodini only. Simple removals work without AI."),
}
HERE_BLOCKED = "Windows will probably block it."  # the second line of "here" while Smart App Control is on
THEIRS_TOO_OLD = "Selecting things needs ComfyUI 0.45 or newer, so that part is left out."  # the first {amber} of the question then
THEIRS_UNFOUND = "Roodini uses it, and adds its own parts to it."  # the second line of "theirs" while none was found
S["plan_way"] = s("Set up Roodini", "{way}", "{says}", "{get} to download, about {time} on a normal home line. You can try your first removal after {first}.",
                  "{pc}", "{amber}", main=("start", "Set it up"), more=[WAYS], links=[WHAT])  # the question once "ways" was answered; {way}, {says}: WAY
WAY_THEN = {"computer": "Roodini asks for its address once PhotoCraft is open.", "paid": "Roodini asks for the service and your key once PhotoCraft is open."}
DRIVE = ("Drive {drive}", "{free} free")  # the rows of "place"; a chosen folder stands there with its own name
S["theirs"] = s("Use your ComfyUI", "Roodini found it in {path}. It adds its own parts there and leaves everything else as it is.", "{says}",
                main=("use", "Use this one"), more=[("folder", "Choose a folder"), BACK])
THEIRS = {  # {says}
    "good": "It is version {version}, on your {card}. It still needs {n} for the parts you do not have.",
    "old": "It is version {version}. Selecting things needs 0.45 or newer, everything else works.",
    "nothing": "There is no ComfyUI in this folder. Choose the one that holds the file main.py.",
    "complete": "It is version {version}, on your {card}, and it has every part already.",
    "unknown": "Roodini cannot tell its version. Selecting things needs 0.45 or newer, everything else works.",
    "no-python": "This folder has a ComfyUI, but not the Python it runs with. Start it yourself. Then choose Another computer of mine here, and Local ComfyUI in PhotoCraft.",
}
S["what"] = s("What gets installed", "It is free, needs no account and leaves your other programs alone.",
              "Together {load} to download. On the drive the AI then takes {n}, and you can take it off again in Settings.",  # n: as "Take the AI off" says it
              more=[BACK], below=("Every file comes from the address named here and is checked before it is used.", "The AI goes into {folder}.", "{besides}"))
# {besides}
BESIDES = ("Roodini itself is in {program}, and your settings are in {settings}." if sys.platform == "win32" else "Your settings are in {settings}.")
WHAT_ROWS = (  # part, what it is, from, license; size from the lists; name and license open their pages
    ("photocraft", "PhotoCraft, the photo editor, in its newest version", "its makers, on GitHub", "MIT or Apache 2.0"),
    ("engine", "The AI engine, a free program called ComfyUI", "its makers, on GitHub", "GPL 3.0"),
    ("add-ons", "Two add-ons for it: inpaint nodes and OpenCV", "GitHub, pypi.org", "GPL 3.0, Apache 2.0"),
    ("small", "Remove small things: LaMa", "GitHub, a copy by Sanster", "Apache 2.0"),
    ("people", "Remove people and large things: RORem", "Hugging Face", "Apache 2.0"),
    ("select", "Select, and find shadows for Remove: WeVisOne", "Hugging Face", "Apache 2.0"),
    ("change", "Change things, make new pictures: DreamShaper 8", "Hugging Face", "CreativeML OpenRAIL-M"),
    ("python", "Python with Tcl/Tk, and Pillow. Came with Roodini", "python.org, pypi.org", "PSF, BSD, MIT-CMU"),
)
WHAT_NEEDED = {  # two more, only on computers that need them
    "unpacker": ("unpacker", "A small program that opens the engine's file: 7-Zip", "its maker, on GitHub", "LGPL 2.1"),
    "runtime": ("runtime", "Microsoft's Visual C++ runtime. Windows asks for your permission first", "Microsoft", "Microsoft's terms"),
}

# ---- the setup window at work --------------------------------------------------------------------------------------------------
S["getting"] = s("Getting things ready", "PhotoCraft, the photo editor, opens by itself in about {first}, with a sample picture to try.",
                 "Next time, open “PhotoCraft with Roodini” on your desktop or in the Start menu.", "{step}",
                 more=[PAUSE], auto="goes on by itself")
STEP = {"copy": "Installing Roodini", "photocraft": "Downloading PhotoCraft, {percent}", "install": "Installing PhotoCraft", "open": "Opening PhotoCraft"}
S["close_pc"] = s("Please close PhotoCraft", "It is open without Roodini. Save your work and close it. Roodini then opens it again, with its tools.",
                  more=[("later", "Not now")], auto="goes on when PhotoCraft is closed")
S["still"] = s("Roodini is still setting up", "{done} of {get}, {left_for_all}. {keep}", "If you close the window, the setup pauses until you open “PhotoCraft with Roodini” again.",
               main=OPEN_PC, auto="closes when PhotoCraft opens")
KEEP = {"laptop": "Leave this window and the lid open, and the computer plugged in.", "desktop": "Leave this window open."}
S["here"] = s("Everything is here", "Open PhotoCraft to use it.", main=OPEN_PC)
S["update"] = s("Update Roodini", "You have {old}. This is {new}. Your settings, computers and AI parts stay as they are.", main=("start", "Update"))
S["updated"] = s("Roodini {new} is installed", "It is there the next time you open PhotoCraft with Roodini.", main=OPEN_PC)

# ---- the guided first removal ----------------------------------------------------------------------------------------------------
CHIPS = ("1 Paint", "2 Remove", "3 Keep")
SKY, PERSON = "Your first removal", "Now a person and the shadow"
S["sky.paint"] = s(SKY, "Paint over the balloon, string and all, and a little over its edge. Hold the mouse button down while you paint.", more=[SHOW, SKIP])
S["sky.more"] = s(SKY, "Almost. Paint over the string too.", more=[SHOW, SKIP])
S["sky.beside"] = s(SKY, "That is beside it. Paint over the red balloon in the sky.", more=[SHOW, SKIP])
S["sky.too_much"] = s(SKY, "That is much more than the balloon. Start again and paint only over the balloon.", main=("restart", "Start again"), more=[SKIP])
S["sky.press"] = s(SKY, "Good. Now press the green button, Remove it.", more=[SHOW, SKIP])
S["sky.working"] = s(SKY, "Roodini paints the sky where the balloon was.", "PhotoCraft shows a helper tab for a moment. It goes by itself.", auto="a moment")
S["sky.keep"] = s(SKY, "The balloon is gone. Hold down “Hold for original” to see it again. Then press the green Keep button.", more=[SHOW, SKIP])
S["sky.again"] = s(SKY, "The picture is as it was. Paint over the balloon to try again.", more=[SHOW, SKIP])
S["person.paint"] = s(PERSON, "Paint over the person and the shadow, a little over the edge. In your own photos, keep off what should stay.", more=[SHOW, SKIP])
S["person.more"] = s(PERSON, "Almost. Take the shadow too.", more=[SHOW, SKIP])
S["person.beside"] = s(PERSON, "That is beside it. Paint over the person on the sand.", more=[SHOW, SKIP])
S["person.too_much"] = s(PERSON, "That is much more than the person. Start again and paint closer.", main=("restart", "Start again"), more=[SKIP])
S["person.press"] = s(PERSON, "Good. Now press the green button, Remove it.", more=[SHOW, SKIP])
S["person.working"] = s(PERSON, "The AI paints the beach behind the person. The first time takes a little longer.", auto="a moment")
S["person.keep"] = s(PERSON, "Gone, with the shadow. Press the green Keep button.", more=[SHOW, SKIP])
S["person.again"] = s(PERSON, "The picture is as it was. Paint over the person to try again.", more=[SHOW, SKIP])
for _task, _title in (("sky", SKY), ("person", PERSON)):
    S[f"{_task}.wrong_tool"] = s(_title, "This is another tool. Go back to Remove first.", main=("remove_tool", "Back to Remove"), more=[SKIP])
    S[f"{_task}.failed"] = s(_title, "That did not work. Your picture is unchanged.", main=("go", "Try again"), more=[SKIP])
    S[f"{_task}.closed"] = s(_title, "The sample picture is closed.", main=("sample", "Open it again"), more=[SKIP])
    S[f"{_task}.other_picture"] = s(_title, "This is another picture. The sample is still open.", main=("activate", "Show the sample"), more=[SKIP])
S["waiting"] = s("That is all there is to it", "The sky was easy. For people and busy places Roodini uses AI. Its first part will be here in {soon}.", "{people}",
                 main=("own", "Open a photo of mine"), more=[("hide", "Close")], auto="becomes “Now a person and the shadow” when the first part is ready")
S["own"] = s("Now a photo of yours", "Remove takes things out, Edit changes them, Expand makes the photo larger, Generate makes a new picture.",
             main=("own", "Open a photo"), more=[("later", "Later")])
FOR_PEOPLE = "The part for people comes in {time}."  # {people}: the first part is not that one, and somebody waited for it
# Above the bar, once it is open. The second where Remove does not look for the shadow itself: beside a tick that says it does, it was a riddle.
OWN_FIRST = "Paint over all of it, then press Remove it. To change something instead, click Edit."
SHADOW_FIRST = "Paint its shadow too, then press Remove it. To change something instead, click Edit."
TOOLS = (("Select", "Click a thing, or type what it is. Then every tool works on just that."),
         ("Edit", "Say what should be there instead: a red door, no glasses, a bluer sky."),
         ("Expand", "Make the photo larger. Roodini paints what lies beyond the edge."),
         ("Generate", "Describe a new picture, and Roodini makes it."))
S["tools"] = s("{tool}", "{does}", main=("next", "Next"), more=[("close", "Close")])

# ---- the card "Set up Roodini" (after the lesson, from the Computer bar and from Settings) -------------------------------------
HOME = "Set up Roodini"
S["run"] = s(HOME, "{done} of {get}, {left_for_all}.", more=[PAUSE, DEMO], links=[WHAT, WAYS], auto="goes on by itself")
S["paused"] = s(HOME, "Paused at {done} of {get}. Nothing is lost.", main=("go_on", "Go on"), more=[DEMO], links=[WHAT, WAYS])
S["testing"] = s(HOME, "Everything is here. Roodini tries each tool once, at moments when you are not working in PhotoCraft.", more=[DEMO], auto="about a minute")
S["ready"] = s("Roodini is ready", "Roodini tried it: the AI runs on {device}, and every part worked on a small test picture.",
               main=("close", "Close"), more=[DEMO, ("check", "Check everything")], links=[("service", "Repair or remove"), WHAT])
S["ready_slow"] = s("Roodini is ready", "Roodini tried it: Remove works. One removal takes about {seconds} seconds, because the AI runs without a graphics card.",
                    main=("close", "Close"), more=[DEMO, ("check", "Check everything")], links=[("service", "Repair or remove"), WAYS])
# While the engine is off, or has only just begun to start: "Roodini is ready" stood beside "AI is off".
START_IT = ("start_engine", "Start it")
S["ready_off"] = s("Roodini is set up", "Every part is here. The AI engine is off, and the tools need it.",
                   main=START_IT, more=[("close", "Close"), DEMO], links=[("service", "Repair or remove"), WHAT])
S["ready_soon"] = s("Roodini is set up", "Every part is here. The AI engine is starting, which takes about half a minute.",
                    main=("close", "Close"), more=[DEMO], links=[("service", "Repair or remove"), WHAT], auto="half a minute")
S["adopt"] = s(HOME, "{works}{click}", main=START_IT, more=[("check", "Check everything"), DEMO], links=[("service", "Repair or remove"), WHAT])
CLICK_A_LINE = " Click a line to get a part or to take it off."  # {click}: where one can be
WORKS = {"all": "Every part that suits this computer is here.", "some": "These parts are here, and Roodini can get the others.",  # {works}
         "older": "Select needs a newer AI engine. Click Repair or remove, then Repair the AI engine. Your parts stay."}
S["more_now"] = s("Your graphics card can do more", "It has {memory}. Roodini can also get: {names}, {size}.", main=("more", "Get it, {size}"), more=[("later", "Not now")])
S["check"] = s("Checking everything", "Roodini reads every file and tries each tool once. That takes about {time}.", more=[("stop", "Stop")], auto="goes on by itself")
S["checked"] = s("Everything is in order", "All files are complete, and every tool made its test picture.", main=("close", "Close"))
S["service"] = s("Repair or remove", "A repair gets the AI engine once more, {size}. The old one works until the new one is here, and your parts stay.", "{all}",
                 main=BACK, more=[("repair", "Repair the AI engine"), ("off", "Take the AI off")])
# In Settings, Help and shortcuts, and in short on the setup's card ({all}): somebody who wanted to know how to get rid of Roodini found it in the guide alone.
REMOVE_ALL = ("To remove Roodini, close PhotoCraft and open “Uninstall Roodini for PhotoCraft” in "
              + ("the Start menu. It asks whether the AI engine should go too." if sys.platform == "win32" else "your applications.")
              + " PhotoCraft, your photos and your settings stay. The settings are in {settings}.")
REMOVE_SHORT = ("To remove Roodini too, open “Uninstall Roodini for PhotoCraft” " + ("in the Start menu." if sys.platform == "win32" else "in your applications.")
                + " Your photos stay, and your settings in {settings}.")
S["off"] = s("Take the AI off this computer?", "This deletes the AI engine and its parts, {n}. PhotoCraft, Roodini, your settings and your photos stay.",
             "{gimp}", main=("back", "Keep it"), more=[("off_yes", "Delete {n}")])
GIMP_TOO = "Roodini in GIMP uses them too, and could no longer work."  # {gimp}
S["taking"] = s("Taking the AI off", "Roodini deletes the AI engine and its parts. Everything that is yours stays.", auto="a minute or two")
S["gone"] = s("The AI is off this computer", "That freed {n}. You can set it up again at any time in Settings, Set up Roodini.", "{kept}", main=("close", "Close"),
              more=[("open_folder", "Open the folder")])
KEPT_HERE = "What may be yours is kept in {folder}."  # {kept}
S["elsewhere"] = s(HOME, "The setup is open in another window of Roodini. It goes on there.", main=("close", "Close"))
STATE = {  # the right side of a row
    "ready": "ready", "here": "here", "idle": "off", "starts": "starting", "getting": "{percent}", "checking": "being checked", "unpacking": "{count} of {files} files", "parts": "nearly in place",
    "trying": "being tried out", "next": "next, {size}", "waiting": "later, {size}", "paused": "paused", "stuck": "waits", "needs": "needs you",
    "driver": "waits for the new driver", "held": "waits for your answer", "card": "needs a stronger graphics card", "memory": "needs more memory", "slow": "not installed, slow here",
    "room": "needs {n} more room", "old": "needs a newer ComfyUI", "renew": "needs a newer AI engine", "nocard": "needs the graphics card", "off": "does not work here", "none": "not installed",
}
ROW = {  # what a click on a row offers
    "next": ("first", "Get it first"), "waiting": ("first", "Get it first"), "none": ("get", "Get it, {size}"), "slow": ("get", "Get it, {size}"), "off": ("retest", "Try again"),
    "nocard": ("retest", "Try again"), "renew": ("service", "Get a newer one"),
    "ready": ("remove", "Take it off, {size}"),
}

# ---- one reason, one button --------------------------------------------------------------------------------------------------------
KEPT = "What you downloaded is kept."
S["sac_first"] = s("Windows will probably block the AI here", "Smart App Control is on. It stops programs without a signature, and parts of the AI engine have none yet.",
                   "Nothing was downloaded, and your computer is fine.", main=WAYS, more=[("start", "Try it here anyway")], links=[("sac", "What is Smart App Control?")])
S["no_room"] = s("There is not enough room", "Roodini needs at least {n}, and no drive has that much. Make some room, and this goes on by itself.",
                 main=("storage", "Show what takes room"), more=[("folder", "Choose a folder"), WAYS], auto="looks every 5 s")
S["offline"] = s("No internet right now", "Roodini tries again by itself and goes on where it stopped.{so_far}", main=NOW, more=[PAUSE],
                 auto="2, 5, 10, 30, 60 s, then every 60 s")
S["signin"] = s("This network wants you to sign in first", "Open your browser, sign in or accept its terms, and come back. Roodini then goes on by itself.",
                main=("browser", "Open the browser"), more=[PAUSE], auto="asks again every 10 s")
S["blocked"] = s("Still cannot reach {host}", "Some networks in companies, schools and hotels block it. Another network usually helps, for example your phone's.",
                 main=NOW, more=[PAUSE, WAYS], auto="every 60 s")
S["busy"] = s("{host} is busy", "Roodini tries again at {at} and goes on where it stopped.{so_far}", main=NOW, more=[PAUSE], auto="at the time named")
S["room"] = s("Drive {drive} is full", "Roodini needs {n} more there. Make some room, and it goes on by itself.", main=("storage", "Show what takes room"),
              more=[PAUSE], auto="looks every 5 s")
S["drive_gone"] = s("Drive {drive} is not there", "Roodini was setting up the AI on it. Connect the drive, and it goes on by itself.", more=[WAYS], auto="looks every 5 s")
S["file_held"] = s("Another program is holding a file", "Most likely your virus scanner looks at it. Roodini waits and tries again.", more=[PAUSE], auto="as for a lost line")
if sys.platform != "win32":  # an open file is no obstacle there
    S["file_held"] = s("Roodini may not write there", "This computer does not let it write to the folder with the AI’s files. Once it does, this goes on by itself.", more=[PAUSE], auto="as for a lost line")
S["other"] = s("Another Roodini is setting up the AI", "Both use the same one, so this one waits until it is done.", more=[("hide", "Close")], auto="goes on by itself")
S["taken"] = s("A part of the AI engine was taken away", "Virus scanners do that by mistake with new files. Roodini can put it back.",
               main=("redo", "Put it back"), more=[WAYS], links=[DETAILS])
S["sac"] = s("Windows blocks the AI engine", "Smart App Control stops programs without a signature, and parts of the engine have none yet.",
             "Another computer or a paid service can do the AI work.", main=WAYS, more=[AGAIN], links=[("sac", "What is Smart App Control?"), DETAILS])
S["driver"] = s("Your graphics card needs a newer driver", "The driver is the program that runs the card. Yours is {have}, the AI needs {need} or newer.",
                "{unread}", "Choose {card} on NVIDIA's page, download the driver and open it. The screen may go black for a moment.", main=("nvidia", "Open NVIDIA's page"), more=[("no_card", "Go on without the card")],
                links=[("later", "Later")], auto="asks the card every 5 s")
DRIVER_UNREAD = "The driver is the program that runs the card. The AI needs {need} or newer."  # {unread}: in place of the first line while the card does not answer
S["runtime"] = s("One file from Microsoft is missing", "The AI engine needs it. Windows asks for your permission, because it is installed for all programs.",
                 main=("runtime", "Get it, 18 MB"), links=[DETAILS])
S["nocard"] = s("The AI cannot see your graphics card", "Removing small things works without it. For the rest, restart the computer once, then try again.",
                main=AGAIN, more=[("no_card", "Go on without the card")], links=[DETAILS])
S["oldcard"] = s("This AI engine does not fit your card", "Its makers have another one for cards like yours. The parts you have stay.",
                 main=("other_build", "Get the other one, {size}"), more=[("no_card", "Go on without the card")], links=[DETAILS])
S["memory"] = s("There is not enough memory right now", "Close other programs, such as the browser, and try again. " + KEPT, main=AGAIN, links=[DETAILS])
S["damaged"] = s("The AI engine is not complete", "Windows cannot open a part of it. Roodini can put it in place again. " + KEPT, main=("redo", "Do it again"),
                 more=[WAYS], links=[DETAILS])
S["unknown"] = s("The AI engine did not start", "Roodini could not find out why. A second try often helps. " + KEPT, main=AGAIN,
                 more=[("redo", "Put it in place again"), WAYS], links=[DETAILS])
S["changed"] = s("A download arrived damaged twice", "Something on the way changes it, often a filter in a company or school. Another network usually helps.",
                 main=AGAIN, more=[PAUSE], links=[DETAILS], auto="the first time silently")
S["moved"] = s("This download has moved", "A newer Roodini probably knows the new address. Everything you have stays.", main=("release", "Get the newest Roodini"),
               more=[("without", "Go on without it")], links=[DETAILS])
S["exists"] = s("Another file has this name", "{file} is there already, but it is not the file Roodini needs. Move it away or rename it.",
                main=("open_folder", "Open the folder"), more=[AGAIN, ("without", "Go on without it")])
S["part"] = s("“{name}” does not work here", "{reason} {others}", main=("close", "All right"), more=[("retest", "Try again")], links=[DETAILS])
S["fault"] = s("That did not work", "Roodini could not find out why. Nothing is lost, and a second try often helps.", main=AGAIN, links=[DETAILS])
REASON = {"memory": "Your graphics card ran out of memory in the test.", "wrong": "The test picture did not come out right.", "empty": "No picture came back.",
          "time": "The test took far too long.", "load": "It could not be downloaded, and Roodini does not know why.",
          "virus": "A virus scanner took it away.", "scanner": "A virus scanner took it away."}
OTHERS = "Everything else works."
NOTE = {  # one more line on the screen that shows: what a press has led to
    "restart": "Please restart the computer.",
    "installer": "Microsoft's installer stopped with the number {code}. Nothing was changed.",
    "signer": "Roodini did not open the file, because it does not carry Microsoft's signature.",
    "offline": "Microsoft could not be reached. Please check the connection and try again.",
    "damaged": "A file for {names} was damaged. Roodini downloads it again.",
    "renamed": "Not deleted, only renamed: {files}. If that is not yours, you can delete it.",
    "stayed": "“{name}” is still here. {reason}",
    "asleep": "This waits until the AI engine is running.",
    "idle": "The AI engine is off.",
    "nothing": "There is nothing to show yet.",
}
# Before PhotoCraft
S["sac_self"] = s("Windows blocks a part of Roodini", "Smart App Control stopped it, because it has no signature. Roodini cannot run here while that is on.",
                  "Nothing else on this computer was changed.", main=("sac", "What is Smart App Control?"), links=[DETAILS])
S["pc_failed"] = s("PhotoCraft could not be installed", "Get it from its own page. As soon as it is there, this goes on by itself.", main=("pc_page", "Open PhotoCraft's page"),
                   more=[AGAIN, ("find", "Choose where it is")], links=[DETAILS], auto="looks every 3 s")
S["pc_signer"] = s("Roodini did not open this file", "It should be signed by PhotoCraft's makers, and it is not. Get PhotoCraft from its own page.",
                   main=("pc_page", "Open PhotoCraft's page"), auto="looks every 3 s")
S["pc_old"] = s("Your PhotoCraft is too old for Roodini", "You have {have}, and Roodini needs {need} or newer. Windows asks for your permission once.",
                main=("pc_update", "Update PhotoCraft"), more=[("later", "Later")])
S["pc_quits"] = s("PhotoCraft closed right after it started", "Start it once by itself. If that works, close it and come back here.",
                  main=("pc_alone", "Start PhotoCraft alone"), more=[AGAIN], links=[DETAILS], auto="once more by itself first")
S["pc_slow"] = s("PhotoCraft takes very long to start", "Roodini keeps waiting for it.", more=[("again", "Start it again")], links=[DETAILS], auto="goes on when it is there")
S["copy"] = s("Roodini could not be installed", "{reason} Your settings and photos were not touched.", main=AGAIN, links=[DETAILS])

# ---- macOS and Linux ------------------------------------------------------------------------------------------------------------------
S["comfy_app"] = s("One more program is needed", "The AI runs in ComfyUI, a free program. Its makers offer it as an app, Comfy Desktop.",
                   "Install it and start it once. Roodini then goes on by itself. If it does not, click “I already have ComfyUI”.", main=("comfy_page", "Open its page"),
                   more=[("theirs", "I already have ComfyUI"), WAYS], links=[("guide", "Set it up by hand")], auto="looks every 4 s")
S["intel_mac"] = s("This Mac cannot run the AI", "It needs a Mac with an Apple chip, M1 or later. Another computer or a paid service can do the AI work.",
                   "Simple removals work without AI.", main=WAYS, more=[("close", "Go on without AI")])

# ---- one line, elsewhere in the app -----------------------------------------------------------------------------------------------------
BAR = {"getting": "setting up · {percent}", "trying": "testing · {percent}", "paused": "paused · {percent}", "needs": "needs you", "stuck": "waiting · {percent}", "ready": "ready"}
FOOT = {  # the line under the thin bar at the foot of a lesson's card; the last three in amber
    "first": "The AI: first part in {soon}", "getting": "Setting up: {percent}, {left}", "trying": "The AI is being tried out on this computer",
    "paused": "Paused at {percent}", "stuck": "Waiting: {title}", "needs": "The setup needs you: click “needs you” in Roodini's toolbar",
}
ONCE = {  # beside the bar, once each, while the card is closed
    "small": "The AI is here. Remove uses it from now on.", "people": "People and large things come out much better from now on.",
    "select": "New: click Select, then a thing in your photo.", "change": "New: Edit changes things, Expand makes a photo larger, Generate makes a new picture.",
    "more": "The AI is here. Press + More, and it tries the same spot.", "slow": "The AI is here. On this computer one removal takes about {seconds} seconds.",
    "all": "Roodini is completely set up."
           + (" Next time, open “PhotoCraft with Roodini” on your desktop." if sys.platform == "win32" else ""),  # there is an icon
    "back": "Welcome back. The setup goes on where it stopped, at {percent}.", "closed": "It goes on by itself. You find it again in Settings, Set up Roodini.",
    "rests": "The setup stays paused until you press Go on in Settings, Set up Roodini.",
    "needs": "The setup needs you. Click “needs you” in Roodini's toolbar.",
}
# In place of the first of these while the part for people is still to come. Somebody who read "Remove uses it from now on" took out a
# whole person at once, and got fog.
SMALL_FIRST = "Small things: ready. People and large things: in {soon}."
# Beside Remove while something large is marked and that part is still to come: the line, and its hint. Remove works all the same.
BETTER_SOON = ("Comes out better in {soon}", "This is large, and the part of the AI that does large things well will be here in {soon}. "
               "Wait for it, or press Remove it now: the place may then look smeared.")
# The same where edges and quite different colors meet the marked place. "Better" than what, asked somebody whose balloon had come out
# perfectly; then half a table was gone with the cable. Where all around is plain nothing is said: it comes out well. The words are few, so
# that the share of the picture and the cross beside it keep their place.
ROUGH_SOON = ("Rough now, good in {soon}", "This place would look rough now: several things meet there. The part of the AI that does such places well will be here in {soon}. "
              "Wait for it, or press Remove it now: you can discard what comes out.")
BETTER_LATER = "Comes out better with one more part"
READY_NOW = ("Ready now", "The part of the AI that does such places well is here. Press Remove it.")  # after either of them, when it has come
WITHOUT_AI = "Made without AI. That suits plain places, such as sky or walls. The AI will be here in {soon}."
# The same under something large, with the time that stood beside Remove: whoever had waited for the first part would have got fog again.
WITHOUT_AI_LARGE = "Made without AI. That suits plain places, such as sky or walls. The AI for people and large things will be here in {soon}."
# Beside Remove's tick for the shadow while the part that finds one is not there yet: it can do nothing till then. The words
# on the two bars, and the hint by how it stands with that part (Setup.on_its_way).
NO_SHADOW_YET = ("For now, paint shadows yourself", "Paint shadows yourself")
WHY_NO_SHADOW = {
    "coming": "The part that finds shadows is still on its way. It will be here in {soon}. Until then, paint over the shadow as well.",
    "paused": "The part that finds shadows is not here yet, and the setup is paused. To go on, press Go on in Settings, Set up Roodini. Until then, paint over the shadow as well.",
    "needs": "The part that finds shadows is not here yet, and the setup needs you. Open Settings, Set up Roodini. Until then, paint over the shadow as well.",
}
SHADOW = "Shadows are not looked for yet. If you see one, keep the result first, then paint over the shadow and press Remove it."  # once, in place of "The AI engine ... is not running, so no shadow was looked for."
LATER = ("This needs one more part, {size}. It will be here in {soon}.", "Get it first")
BETTER = ("For something this large, one more part does better. It is {size}.", "Get it")  # an artist who came before the wizard; once
HINT = {  # howto.py gets them as "setup.<action>"; a button that says it all by itself has none
    "place": "The AI and its parts live in one folder. Choose another drive here when this one is nearly full.",
    "ways": "Use a ComfyUI you already have, another computer, or a paid service instead.",
    "what": "Every file with its size, its source and its license.",
    "pause": "Stops the download now and keeps every byte. Go on continues at the same place.",
    "show": "Roodini does this step for you.",
    "skip": "Ends the lessons. You find them again in Settings, Set up Roodini: Show me a removal.",
    "demo": "Opens the sample picture and leads through a removal.",
    "check": "Reads every file and tries each tool once on a small test picture.",
    "no_card": "The AI then works without the graphics card. Removing small things still works, more slowly.",
    "first": "This part is downloaded next. The others wait for it.",
    "repair": "Puts the AI engine in place again. Your parts, pictures and settings stay.",
    "off": "Deletes the AI engine and its parts, which frees {n}. Roodini asks once more before it does.",
    "details": "What the AI engine said itself, to copy for whoever helps you.",
    "start_engine": "Starts the AI engine now. Your settings stay as they are.",
}
MENU = "Set up Roodini…"  # Settings and the Computer bar's menu

