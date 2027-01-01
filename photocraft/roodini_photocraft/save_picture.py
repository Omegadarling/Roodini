# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Save a picture: the picture as it is seen, as a JPG or PNG of its own beside the photo.

Ten of twenty first-time users did not find the way through PhotoCraft's menus: Save As offers no JPG once there are
layers, Export As stands on PNG and proposes the original's own name, and both speak of warnings. So Roodini writes the
file itself: from the merged copy it reads for every run (PhotoCraftBridge.read_whole), in full size, with the photo's
colour profile and camera data. It never writes over a file without being told to.

Only files and pictures here: no Tk and nothing asked of PhotoCraft (canvas_save has the card, Service.read_picture the
picture)."""

from __future__ import annotations

import contextlib
import io
import os
import re
import secrets
import subprocess
import sys
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape, unescape

from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import made_with

JPG, PNG = "jpg", "png"
QUALITY = 95
ENDINGS = {".jpg": JPG, ".jpeg": JPG, ".jpe": JPG, ".jfif": JPG, ".png": PNG}
# What a picture's name may end with, so that "Harbour 2025.jpg" becomes "Harbour 2025 edited" and "v1.2" stays whole.
PICTURES = frozenset({*ENDINGS, ".heic", ".heif", ".webp", ".tif", ".tiff", ".bmp", ".gif", ".psd", ".psb", ".pcraft", ".avif",
                      ".dng", ".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2", ".ora", ".pdn", ".tga"})
BEFORE, AFTER = "Before", "After"  # on the two halves
LAYERED = frozenset({".psd", ".psb", ".tif", ".tiff", ".pcraft"})  # files that can hold layers
EDITED, SIDE_BY_SIDE = "edited", "before and after"  # what the new file's name says behind the photo's
GENERATED = "Generate "  # how the tab of a picture made with Generate begins (bridge.new_image_from_pngs)
UNNAMED = "Picture"
LONGEST = 120  # letters of a name
NAME_ROOM, PATH_ROOM = 255, 259  # what a system takes of one name, and Windows of the whole path (``longest``)
RAW = frozenset({".dng", ".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2"})  # what Pillow sees of them is a small picture at best
RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM\d|LPT\d)(?:\..*)?", re.IGNORECASE)  # Windows' own names for devices
# What Roodini cannot write without loss: it reads pictures with 8 bits for each of red, green and blue.
MODES = {"cmyk": "CMYK colors", "lab": "Lab colors", "multichannel": "several ink channels", "duotone": "duotone inks"}
OTHER_WAY = "This picture has {what}. A file from Roodini would lose part of that. In PhotoCraft: File, Save a Copy."

NO_BEFORE = "Roodini has no file of how this picture was before."

ORIENTATION, DESCRIPTION, SOFTWARE = 0x0112, 0x010E, 0x0131
CAMERA, PLACE, WIDE, HIGH, MAKER, LINKED = 0x8769, 0x8825, 0xA002, 0xA003, 0x927C, 0xA005
# The entries of the photo's own file that go along, besides the camera's and the place's: what it shows, maker, model, which way is up,
# resolution, program, date, artist, computer, stars, copyright, when it was taken, and what Windows lets one write into a file. All others
# say how that file was built, or hold another picture: a TIFF has its layers there, and how it looked before.
TAKEN = frozenset({0x010E, 0x010F, 0x0110, 0x0112, 0x011A, 0x011B, 0x0128, 0x0131, 0x0132, 0x013B, 0x013C, 0x4746, 0x4749, 0x8298, 0x9003,
                   0x9C9B, 0x9C9C, 0x9C9D, 0x9C9E, 0x9C9F})
A_JPG = b"\xff\xd8\xff"  # how one begins
HEIC = frozenset({".heic", ".heif", ".hif"})
ROOM = 65533  # bytes a JPG has for the camera data, and for the note
WIDEST = 65000  # pixels: a JPG can be 65,535 wide

NEWSCODES = "http://cv.iptc.org/newscodes/digitalsourcetype/"
EDITED_WITH_AI = NEWSCODES + "compositeWithTrainedAlgorithmicMedia"
MADE_BY_AI = NEWSCODES + "trainedAlgorithmicMedia"
OURS = re.compile(r"(Edited|Made) with AI: Roodini(?: \(([^()\r\n]*)\))?([^\r\n]*)")  # the sentence ``note`` writes
# What it says was done: what is true of every removal and edit, also where a hole was filled or a scratch taken out.
PAINTED, LARGER, PICTURE = "painted over parts of this photo", "made this photo larger", "painted this picture"
BOTH = f"{PAINTED} and made it larger"


class Exists(Exception):
    """There is a file of that name already. ``path``; ``photo``: it is the very photo that was opened."""

    def __init__(self, path: Path, photo: bool = False) -> None:
        super().__init__(str(path))
        self.path, self.photo = path, photo


class NotSaved(RuntimeError):
    """A sentence for the card: why the file could not be written."""


@dataclass(frozen=True)
class Ready:
    """The picture as it was read for a file of its own (Service.read_picture)."""

    name: str  # its tab's
    image: Image.Image
    photo: Path | None = None  # the file it was opened from, where that is known
    steps: tuple[made_with.Step, ...] = ()  # what Roodini's visible layers did
    made: bool = False  # Generate made all of it: there was no photo
    cut: bool = False  # a cut-out of Select's shows in it
    touched: bool = False  # a result was kept in it since Roodini started, also where its layer has become one with the photo
    dpi: float = 0.0
    see_through: bool = False
    marked: tuple[str, str] = ("", "")  # what the photo's own file says about AI already (``marked``)
    before: tuple[int, int] | None = None  # the size of ``photo`` as it was, where it can stand beside the picture (``pair``)
    tab: Any = None  # bridge.PCImage, and its History as it was read: whether it is still the same (Service.picture_again)
    history: tuple[str, ...] = ()
    revision: int = 0  # its tab's just before
    unsure: bool = False  # PhotoCraft could not be asked whether the picture has changed since
    whose: Any = None  # pictures.Picture: what else is known of it
    own: Path | None = None  # the file PhotoCraft saves it in, which is another one than ``photo`` after a Save As
    moment: Any = None  # after_keep.Moment: how it stood then


def see_through(image: Image.Image) -> bool:
    """Whether some of the picture is not, or not quite, there."""
    return image.mode in ("RGBA", "LA", "PA") and image.getchannel("A").getextrema()[0] < 255


def cannot(mode: str, depth: object) -> str:
    """Why Roodini should not write this picture, with PhotoCraft's own way, or "". ``mode`` and ``depth`` as PhotoCraft
    gives them (bridge._colour_mode)."""
    what = MODES.get(mode, "")
    if not what and isinstance(depth, (int, float)) and depth > 8:
        what = f"{int(depth)} bits per color"
    return OTHER_WAY.format(what=what) if what else ""


# the name ------------------------------------------------------------------------------------------------------------


def stem(name: str) -> str:
    """A picture's name without the ending of a picture's file."""
    base, dot, ending = name.rpartition(".")
    return base if dot and base and f".{ending}".lower() in PICTURES else name


def clean(name: str) -> str:
    """``name`` as a file may be called on every system: "" where nothing of it is left."""
    text = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name).split())[:LONGEST].strip(" .")
    return re.sub(r"^[^.]*", r"\g<0> picture", text) if RESERVED.fullmatch(text) else text


def _units(text: str) -> int:
    """How long ``text`` is for the system: Windows counts an emoji as two letters, the others count an umlaut as two."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2 if sys.platform == "win32" else len(text.encode("utf-8", "surrogateescape"))


def longest(folder: Path | None) -> int:
    """How long the name of a picture in ``folder`` may be, without its ending, as ``_units`` counts."""
    room = NAME_ROOM
    if sys.platform == "win32" and folder is not None:  # Python may write more, but then other programs cannot open it
        room = min(room, PATH_ROOM - _units(os.path.abspath(folder)) - 1)
    return max(1, room - len(f".{JPG}"))


def shortened(text: str, letters: int, units: int) -> str:
    """As much of ``text`` as there is room for. What joins two emoji does not stay behind alone."""
    text = text[:max(0, letters)]
    while _units(text) > max(0, units):
        text = text[:-1]
    return text.rstrip(" .\u200d")


def _alike(name: str) -> str:
    """``name`` as a system compares it: an umlaut can be one letter or two."""
    return unicodedata.normalize("NFC", name).casefold()


def typed(text: str, kind: str) -> tuple[str, str]:
    """(name, format) of what stands in the name's field: whoever writes the ending means it."""
    base, dot, ending = text.strip().rpartition(".")
    said = ENDINGS.get(f".{ending}".lower()) if dot and base else None
    return (clean(base), said) if said else (clean(text), kind)


def proposed(tab: str, folder: Path | None, *, made: bool = False, both: bool = False) -> str:
    """A name for the new file, without its ending: "Harbour 2025 edited", then "Harbour 2025 edited 2". Never one that is
    there already, whatever its ending, and never longer than the folder takes: ``typed`` and ``save`` leave it as it is. ``both``: for
    before and after, side by side."""
    base = clean(stem(tab)) or UNNAMED
    if made:
        base = clean(re.sub(rf"^{GENERATED.strip()}\b[ :]*", "", made_with.NUMBER.sub("", base))) or UNNAMED
        base, word = base[:1].upper() + base[1:], ""
    else:
        base = re.sub(rf" (?:{EDITED}|{SIDE_BY_SIDE})(?: \d+)?$", "", base) or UNNAMED
        word = f" {SIDE_BY_SIDE if both else EDITED}"
    there, room = set(), longest(folder)
    if folder is not None:
        with contextlib.suppress(OSError):
            there = {_alike(stem(entry)) for entry in os.listdir(folder)}
    if room < len(word) + 8:  # deep down in a long path: some of the photo's own name matters more
        word = ""

    def name(n):
        end = f"{word} {n}" if n > 1 else word
        return clean(shortened(base, LONGEST - len(end), room - len(end)) + end) or UNNAMED

    return next((made for made in map(name, range(1, len(there) + 3)) if _alike(made) not in there), UNNAMED)


def usual_folder() -> Path:
    """The person's Pictures folder, for a picture whose own folder is not known. Wherever they have moved it."""
    home, found = Path.home(), None
    if sys.platform == "win32":
        with contextlib.suppress(OSError, ValueError):
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                found = Path(os.path.expandvars(str(winreg.QueryValueEx(key, "My Pictures")[0])))
    elif sys.platform != "darwin":
        with contextlib.suppress(OSError, ValueError):
            said = (Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "user-dirs.dirs").read_text("utf-8")
            line = re.search(r'^XDG_PICTURES_DIR="(.+)"', said, re.MULTILINE)
            found = Path(line.group(1).replace("$HOME", str(home))) if line else None
    return next((folder for folder in (found, home / "Pictures") if folder is not None and folder.is_dir()), home)


# what goes into the file beside the picture ----------------------------------------------------------------------------


def camera_data(photo: Path | None, size: tuple[int, int]) -> Image.Exif | None:
    """The camera's data (EXIF) of the photo the picture was made from, right for the new file: upright, as PhotoCraft has
    turned it already, of its new size, and without any small picture of how it looked before: also a maker's own notes can hold
    one. None where there is none."""
    if photo is None:
        return None
    try:
        if photo.suffix.lower() in HEIC:
            data = _from_heic(photo)
            camera, place = dict(data.get_ifd(CAMERA)), dict(data.get_ifd(PLACE))
        else:
            with Image.open(photo) as im:
                data = im.getexif()
                camera, place = dict(data.get_ifd(CAMERA)), dict(data.get_ifd(PLACE))
        if not data:
            return None
    except Exception:  # noqa: BLE001 - a file Pillow does not know, moved or damaged: the picture matters more
        return None
    for tag in (LINKED, MAKER):  # the first only says where something lies in the old file
        camera.pop(tag, None)
    out = Image.Exif()
    for tag, value in data.items():
        if tag in TAKEN and not _holds_a_picture(value):
            out[tag] = value
    if ORIENTATION in out:
        out[ORIENTATION] = 1
    for tag, value in ((WIDE, size[0]), (HIGH, size[1])):
        if tag in camera:
            camera[tag] = value
    for tag, entries in ((CAMERA, camera), (PLACE, place)):
        if entries:
            out[tag] = {key: value for key, value in entries.items() if not _holds_a_picture(value)}
    return out


def _holds_a_picture(value: object) -> bool:
    return isinstance(value, bytes) and A_JPG in value


def _from_heic(photo: Path) -> Image.Exif:
    """The camera's data of an iPhone's photo. Pillow does not know that kind of file, but they lie in it in one piece."""
    found, whole = Image.Exif(), photo.read_bytes()
    at = min((at for at in (whole.find(b"Exif\0\0" + order) for order in (b"II*\0", b"MM\0*")) if at >= 0), default=None)
    if at is not None:
        found.load(whole[at:at + 2 ** 20])  # they say themselves where they end
    return found


def marked(photo: Path | None) -> tuple[str, str]:
    """What the photo's own file says about AI already: (IPTC's word, the sentence beside it), as ``note`` gives them;
    ("", "") where it says nothing. Roodini's own files say it, and those of other programs."""
    if photo is None:
        return "", ""
    try:
        with Image.open(photo) as im:
            xmp = im.info.get("xmp") or im.info.get("XML:com.adobe.xmp") or b""
    except Exception:  # noqa: BLE001 - as in camera_data
        return "", ""
    text = xmp.decode("utf-8", "replace") if isinstance(xmp, bytes) else str(xmp)
    words = re.findall(r"digitalsourcetype/(\w+)", text)
    source = next((word for word in (EDITED_WITH_AI, MADE_BY_AI) if word.rpartition("/")[2] in words), "")
    said = re.search(r"<dc:description>.*?<rdf:li[^>]*>(.*?)</rdf:li>", text, re.DOTALL) if source else None
    return source, " ".join(unescape(said.group(1)).split()) if said else ""


def note(ready: Ready) -> tuple[str, str]:
    """(IPTC's word for how the picture came about, a sentence for people) for "Say in the file that AI was used"; ("", "")
    where no AI had a part in what is seen, as far as Roodini knows: a patch without AI is none. What the photo's own file
    says already is said again, with what has come since behind it."""
    done = [step for step in ready.steps if step.ai]
    if not done and not ready.made and (ready.steps or not ready.touched):
        return ready.marked
    source, before = ready.marked
    earlier = OURS.fullmatch(before)
    made = ready.made or bool(earlier and earlier.group(1) == "Made")
    names = [name for name in (earlier.group(2) or "").split(", ") if name] if earlier else []
    names += [" ".join(re.sub(r"[(),]", " ", step.method).split()) for step in done]
    by = ", ".join(dict.fromkeys(name for name in names if name))
    larger = any(step.does == made_with.LARGER for step in done) or bool(earlier and "larger" in earlier.group(3))
    painted = any(step.does != made_with.LARGER for step in done) or bool(earlier and PAINTED in earlier.group(3))
    # Of layers that have become one with the photo (Flatten Image) nobody knows any more what they did: then it says nothing of it.
    did = PICTURE if made else BOTH if painted and larger else LARGER if larger else PAINTED if painted else ""
    return (MADE_BY_AI if made or source == MADE_BY_AI else EDITED_WITH_AI), (
        f"{'Made' if made else 'Edited'} with AI: Roodini{f' ({by})' if by else ''} {did}".rstrip())


def packet(source: str, words: str) -> bytes:
    """The note as XMP, where picture programs and web sites look for it."""
    return (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/"'
        ' xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/">'
        f"<Iptc4xmpExt:DigitalSourceType>{escape(source)}</Iptc4xmpExt:DigitalSourceType>"
        f'<dc:description><rdf:Alt><rdf:li xml:lang="x-default">{escape(words)}</rdf:li></rdf:Alt></dc:description>'
        "</rdf:Description></rdf:RDF></x:xmpmeta>\n"
        '<?xpacket end="w"?>'
    ).encode()


def _plate(image: Image.Image, kind: str) -> Image.Image:
    """The picture in a mode the format has. A JPG knows nothing see-through: that becomes white, as paper."""
    if image.mode == "P":
        image = image.convert("RGBA")
    clear = see_through(image)
    if kind == PNG and clear:
        return image if image.mode in ("RGBA", "LA") else image.convert("RGBA")
    grey = image.mode in ("L", "LA", "1")
    mode = "L" if grey else "RGB"
    if not clear:
        return image if image.mode == mode else image.convert(mode)
    plate = Image.new(mode, image.size, 255 if grey else (255, 255, 255))
    plate.paste(image.convert(mode), (0, 0), image.getchannel("A"))
    return plate


def _camera_bytes(data: Image.Exif | None, words: str, kind: str) -> bytes:
    """The camera's data as the file holds it, with ``words`` in the description. A JPG has little room: where they are too long, the
    longest entry goes, and then the next, until the rest fits."""
    if words:
        data = data if data is not None else Image.Exif()
        before = OURS.sub("", str(data.get(DESCRIPTION) or "")).strip("\x00 ")  # ``words`` say that part anew
        plain = (before if words in before else f"{before} {words}".strip()).replace("“", '"').replace("”", '"')  # this entry knows only the plainest letters
        data[DESCRIPTION] = plain.encode("ascii", "replace").decode("ascii")
    while data is not None and len(data):
        made = _as_bytes(data)
        if made and (kind == PNG or len(made) <= ROOM):
            return made
        inside = [data, *(data[tag] for tag in (CAMERA, PLACE) if tag in data)]
        entries = [(entries, tag) for entries in inside for tag in list(entries) if entries is not data or tag not in (CAMERA, PLACE)]
        if not made:  # an entry Pillow can read but not write
            entries = [(entries, tag) for entries, tag in entries if not _as_bytes({tag: entries[tag]})]
        long = {(at, tag): len(value) for at, (entries, tag) in enumerate(entries) if hasattr(value := entries[tag], "__len__")}
        if not entries or (made and not long):
            break
        entries, tag = entries[max(long, key=long.get)[0]] if long else entries[0]
        del entries[tag]
    return b""


def _as_bytes(entries: Any) -> bytes:
    """``entries`` as a file holds them, b"" where that cannot be."""
    data = entries if isinstance(entries, Image.Exif) else Image.Exif()
    try:
        if data is not entries:
            data.update(entries)
        return data.tobytes()
    except Exception:  # noqa: BLE001 - whatever stands in an old file
        return b""


def _in_colours_of(picture: Image.Image, theirs: bytes) -> Image.Image:
    """``picture`` in the colour profile ``theirs``, so that it can lie beside one that has it."""
    mine = picture.info.get("icc_profile") or b""
    rgb = picture.convert("RGBA" if see_through(picture) else "RGB")
    if mine == theirs:
        return rgb
    try:
        from PIL import ImageCms

        plain = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
        one, two = (ImageCms.ImageCmsProfile(io.BytesIO(profile)) if profile else plain for profile in (mine, theirs))
        return ImageCms.profileToProfile(rgb, one, two)
    except Exception:  # noqa: BLE001 - a profile for other colours than red, green and blue, or a damaged one
        return rgb


def as_it_was(photo: Path, profile: bytes = b"") -> Image.Image:
    """The photo's own file, the right way up and in the colours of ``profile``. Raises where it cannot be read any more."""
    with Image.open(photo) as im:
        was = ImageOps.exif_transpose(im)
        was.info["icc_profile"] = im.info.get("icc_profile")
        return _in_colours_of(was, profile)


def size_before(photo: Path | None) -> tuple[int, int] | None:
    """The size of the photo's own file as it is seen, or None where Roodini cannot read it."""
    if photo is None or photo.suffix.lower() in RAW:
        return None
    try:
        with Image.open(photo) as im:
            wide, high = im.size
            # Of a TIFF that lies on its side Pillow gives the size as it is seen.
            return (high, wide) if im.format != "TIFF" and im.getexif().get(ORIENTATION) in (5, 6, 7, 8) else (wide, high)
    except Exception:  # noqa: BLE001 - moved, damaged, or of a kind Pillow does not know
        return None


def pair_size(before: tuple[int, int], after: tuple[int, int], kind: str = PNG) -> tuple[int, int, int, int]:
    """Before and after, side by side: (the height of both, the width of each, the gap between them). Neither is
    enlarged: the lower one of two gives the height."""
    high = min(before[1], after[1])
    gap = max(2, round(high / 60))
    wide = [max(1, round(w * high / h)) for w, h in (before, after)]
    if kind == JPG and sum(wide) + gap > WIDEST:
        share = WIDEST / (sum(wide) + gap)
        high, gap, wide = max(1, int(high * share)), int(gap * share), [max(1, int(w * share)) for w in wide]
    return high, wide[0], wide[1], gap


LEAST = 9  # pixels: smaller letters cannot be read


def _plate_size(text: str, size: int) -> tuple[int, int, int, int]:
    """(width, height) of the plate for ``text`` in letters of ``size`` pixels, and where the text begins on it."""
    x1, y1, x2, y2 = ImageFont.load_default(size).getbbox(text)
    across, up = round(size * 0.55), round(size * 0.38)
    return x2 - x1 + 2 * across, y2 - y1 + 2 * up, across - x1, up - y1


def letters(size: tuple[int, int], halves: tuple[int, int]) -> int:
    """How large Before and After are written on a file of ``size`` whose halves are so wide, in pixels; 0 on one as small as an
    icon. The same for both words, and by the whole file: whoever sees all of it on a screen reads them as well on a panorama
    as on a portrait."""
    wide, high = size
    many = max(LEAST, round(max(wide / 60, high / 32)))
    while many >= LEAST:
        plates = [_plate_size(text, many) for text in (BEFORE, AFTER)]
        over = max(*(plate[0] / (half / 2) for plate, half in zip(plates, halves, strict=True)), *(plate[1] / (high / 3) for plate in plates))
        if over <= 1:
            return many
        many = min(many - 1, int(many / over))
    return 0


def _write(both: Image.Image, text: str, left: int, wide: int, size: int) -> None:
    """``text`` in letters of ``size`` pixels on a dark plate in the lower left corner of the half that begins at ``left`` and is
    ``wide``: it is read on a bright and on a dark photo."""
    high, font = both.height, ImageFont.load_default(size)
    across, up, x, y = _plate_size(text, size)
    plate = Image.new("L", (across * 4, up * 4), 0)
    ImageDraw.Draw(plate).rounded_rectangle((0, 0, plate.width - 1, plate.height - 1), size * 1.4, 255)
    plate = plate.resize((across, up), Image.Resampling.LANCZOS)
    away = min(round(size * 0.7), wide - plate.width, high - plate.height)
    at = left + away, high - away - plate.height
    solid = plate.point([round(n * 0.72) for n in range(256)])  # what is under it still shines through a little
    under = both.crop((*at, at[0] + plate.width, at[1] + plate.height))
    if under.mode == "RGBA":  # on nothing it is as dark
        plain = Image.new("RGBA", under.size, (24, 24, 24, 0))
        plain.putalpha(solid)
        under.alpha_composite(plain)
    else:
        under.paste((24, 24, 24), (0, 0), solid)
    ImageDraw.Draw(under).text((x, y), text, font=font, fill=(255,) * len(under.getbands()))
    both.paste(under, at)


def pair(ready: Ready, kind: str, worded: bool = True) -> Ready:
    """``ready`` with the photo as it was at the left of it: what one shows a customer. ``worded``: with Before and After on
    them. Raises NotSaved."""
    try:
        was = as_it_was(ready.photo, ready.image.info.get("icc_profile") or b"")
    except Exception as err:  # noqa: BLE001 - it was there when the picture was read
        raise NotSaved("Roodini cannot read your photo's own file any more, so there is no before.") from err
    high, left, right, gap = pair_size(was.size, ready.image.size, kind)
    clear = see_through(ready.image) or see_through(was)
    both = Image.new("RGBA" if clear else "RGB", (left + gap + right, high), (255,) * (4 if clear else 3))
    for picture, wide, at in ((was, left, 0), (ready.image, right, left + gap)):
        picture = picture.convert(both.mode)
        both.paste(picture if picture.size == (wide, high) else picture.resize((wide, high), Image.Resampling.LANCZOS), (at, 0))
    size = letters(both.size, (left, right)) if worded else 0
    if size:
        for text, wide, at in ((BEFORE, left, 0), (AFTER, right, left + gap)):
            _write(both, text, at, wide, size)
    if ready.image.info.get("icc_profile"):
        both.info["icc_profile"] = ready.image.info["icc_profile"]
    return replace(ready, image=both, see_through=clear)


def encode(ready: Ready, kind: str, say: bool) -> bytes:
    """The whole file. ``say``: with the note about AI (``note``). Without it the file still says what the photo's own file
    says already: Roodini adds nothing then, and takes nothing away."""
    source, words = note(ready) if say else ready.marked
    plate = _plate(ready.image, kind)
    profile = ready.image.info.get("icc_profile") or b""
    if profile[16:20] != (b"GRAY" if plate.mode in ("L", "LA") else b"RGB "):
        profile = b""  # it belongs to colours this file does not have
    options: dict = {"icc_profile": profile or None}
    if ready.dpi > 0:
        options["dpi"] = (ready.dpi, ready.dpi)
    camera = _camera_bytes(camera_data(ready.photo, plate.size), words, kind)
    if camera:
        options["exif"] = camera
    out = io.BytesIO()
    if kind == JPG:
        if source and len(packet(source, words)) < ROOM - 64:
            options["xmp"] = packet(source, words)
        try:
            plate.save(out, "JPEG", quality=QUALITY, subsampling=0, optimize=True, **options)
        except OSError:  # Pillow keeps too little room to look for the best way where nearly every pixel is noise
            out = io.BytesIO()
            plate.save(out, "JPEG", quality=QUALITY, subsampling=0, **options)
    else:
        if source:
            from PIL.PngImagePlugin import PngInfo

            texts = PngInfo()
            texts.add_itxt("XML:com.adobe.xmp", packet(source, words).decode("utf-8"))
            texts.add_itxt("Description", words)
            options["pnginfo"] = texts
        plate.save(out, "PNG", compress_level=6, **options)
    return out.getvalue()


# the file ----------------------------------------------------------------------------------------------------------------


def stamp(path: object) -> tuple[int, int] | None:
    """What tells whether the file ``path`` was written since: its time and size. None where there is none."""
    try:
        found = os.stat(str(path)) if path else None
    except (OSError, ValueError):
        return None
    return (found.st_mtime_ns, found.st_size) if found is not None else None


def same(a: Path, b: Path | None) -> bool:
    if b is None:
        return False
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def save(ready: Ready, folder: Path, name: str, kind: str, *, say: bool = False, replace: bool = False,
         both: bool = False, worded: bool = True) -> Path:
    """Write the picture into ``folder`` as ``name``: the new file. Exists where there is one of that name and ``replace``
    was not said. All of it is written beside the place first, so a file that was there is never left half written.
    ``both``: before and after, side by side, ``worded``: with these words on them."""
    target = Path(folder) / f"{shortened(name, LONGEST, longest(folder))}.{kind}"
    if both and ready.before is None:  # it was there when the card was opened, and the photo's own file was written since
        raise NotSaved(NO_BEFORE)
    its_own = same(target, ready.photo) or same(target, ready.own)
    if not replace and target.exists():
        raise Exists(target, its_own)
    data = encode(pair(ready, kind, worded) if both else ready, kind, say)
    beside = target.with_name(f".{secrets.token_hex(3)}.tmp")  # no longer than the shortest name there
    try:
        beside.write_bytes(data)
        if replace:
            os.replace(beside, target)
        else:
            _place(beside, target)
    except FileExistsError:
        raise Exists(target, its_own) from None
    except OSError as err:
        raise NotSaved(_why(err, Path(folder))) from err
    finally:
        with contextlib.suppress(OSError):
            beside.unlink(missing_ok=True)
    return target


def _place(beside: Path, target: Path) -> None:
    """``beside`` becomes ``target``, unless something of that name has come up meanwhile (FileExistsError)."""
    if sys.platform == "win32":
        os.rename(beside, target)  # refuses there by itself
        return
    try:
        os.link(beside, target)
    except FileExistsError:
        raise
    except OSError:  # a disk without links
        if target.exists():
            raise FileExistsError(target) from None
        os.replace(beside, target)


def _why(err: OSError, folder: Path) -> str:
    if not folder.is_dir():
        return "That folder is not there any more. Choose another one."
    if err.errno == 28 or getattr(err, "winerror", 0) in (39, 112):
        return "The disk is full. Make some room, or choose another folder."
    if isinstance(err, PermissionError):
        return "Roodini may not write there. Choose another folder, or close the program that has the file open."
    return "The file could not be written there. Choose another folder."


def show(path: Path) -> None:
    """The folder of ``path``, with the file chosen in it where the system can do that."""
    path = Path(path)
    if sys.platform == "win32":
        windows = os.environ.get("SYSTEMROOT") or "C:\\Windows"
        subprocess.Popen(f'"{windows}\\explorer.exe" /select,"{path}"')  # noqa: S603 - Explorer reads its own line, not a list of words
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent)])
