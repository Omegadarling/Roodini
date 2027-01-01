# SPDX-License-Identifier: Apache-2.0
"""0.57, Save a picture: the file itself (save_picture). Real files, written and read back."""

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import ExifTags, Image, ImageChops, ImageCms

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]

from roodini_photocraft import save_picture as s  # noqa: E402
from roodini_photocraft.made_with import CHANGED, LARGER, MADE, REMOVED, Step  # noqa: E402

SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
AI, PATCH, OLD = Step(REMOVED, "RORem"), Step(REMOVED, "Patch without AI"), Step(REMOVED)
CAMERA, PLACE = 0x8769, 0x8825


def picture(mode="RGB", size=(64, 48), **info):
    """Fine red and blue stripes, which a JPG that saves on colours would blur."""
    im = Image.new("RGB", size, "red")
    for x in range(0, size[0], 2):
        im.paste("blue", (x, 0, x + 1, size[1]))
    im = im.convert(mode)
    im.info.update(info)
    return im


def ready(im=None, **more):
    im = picture() if im is None else im
    return s.Ready("Harbour 2025.jpg", im, see_through=s.see_through(im), **more)


class Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def photo(self, name="Harbour 2025.jpg"):
        """A photo as a camera makes it: held upright, so its pixels lie on their side, with a small picture in it."""
        exif = Image.Exif()
        exif[0x0110], exif[0x0112], exif[0x010E] = "Camera X", 6, "On holiday"
        exif[CAMERA] = {0x9003: "2025:06:01 12:00:00", 0xA002: 48, 0xA003: 64, 0x927C: b"maker" * 40}
        exif[PLACE] = {1: "N", 2: (43.0, 17.0, 2.0)}
        path = self.folder / name
        Image.new("RGB", (48, 64), "green").save(path, exif=exif)
        return path


class TheName(Folder):
    def test_what_is_proposed(self):
        for tab, wanted in (("Harbour 2025.jpg", "Harbour 2025 edited"), ("robin.HEIC", "robin edited"), ("v1.2", "v1.2 edited"),
                            ("castle edited.jpg", "castle edited"), ("castle edited 3.psd", "castle edited"),
                            ("a/b: c?.png", "a b c edited"), ("", "Picture edited"), (".jpg", "jpg edited")):
            with self.subTest(tab):
                self.assertEqual(s.proposed(tab, self.folder), wanted)

    def test_never_one_that_is_there_whatever_its_ending(self):
        for name in ("robin.jpg", "Robin Edited.PNG", "robin edited 2.jpg"):
            (self.folder / name).touch()
        self.assertEqual(s.proposed("robin.jpg", self.folder), "robin edited 3")
        self.assertEqual(s.proposed("robin.jpg", self.folder / "gone"), "robin edited")
        self.assertEqual(s.proposed("robin.jpg", None), "robin edited")

    def test_a_picture_made_with_generate_was_never_edited(self):
        self.assertEqual(s.proposed("Generate a fox as a postman.png", self.folder, made=True), "A fox as a postman")
        (self.folder / "A fox as a postman.jpg").touch()
        self.assertEqual(s.proposed("Generate a fox as a postman.png", self.folder, made=True), "A fox as a postman 2")
        self.assertEqual(s.proposed("Generate .png", self.folder, made=True), "Picture")

    def test_what_is_typed(self):
        for text, wanted in (("my photo", ("my photo", "jpg")), (" my photo.PNG ", ("my photo", "png")), ("x.jpeg", ("x", "jpg")),
                             ("a<b>|c", ("a b c", "jpg")), ("v1.2", ("v1.2", "jpg")), ("...", ("", "jpg")), ("", ("", "jpg")),
                             ("con", ("con picture", "jpg")), ("C:\\x", ("C x", "jpg")), ("end. ", ("end", "jpg"))):
            with self.subTest(text):
                self.assertEqual(s.typed(text, "jpg"), wanted)
        self.assertLessEqual(len(s.typed("x" * 400, "jpg")[0]), s.LONGEST)

    def test_the_usual_folder_is_there(self):
        self.assertTrue(s.usual_folder().is_dir())


class TheFile(Folder):
    def open(self, path):
        with Image.open(path) as im:
            im.load()
            return im

    def test_a_jpg_as_good_as_it_gets(self):
        path = s.save(ready(picture(icc_profile=SRGB), dpi=300.0), self.folder, "x", "jpg")
        im = self.open(path)
        self.assertEqual((path.name, im.format, im.size, im.mode, im.info["icc_profile"], round(im.info["dpi"][0])),
                         ("x.jpg", "JPEG", (64, 48), "RGB", SRGB, 300))
        self.assertEqual([layer[1:3] for layer in im.layer], [(1, 1)] * 3)  # no colour subsampling
        self.assertLess(max(im.quantization[0]), 13)  # quality 95
        (r, _g, b), (r2, _g2, b2) = im.getpixel((10, 20)), im.getpixel((11, 20))
        self.assertGreater(b - r, 150)
        self.assertGreater(r2 - b2, 150)

    def test_a_png_loses_nothing(self):
        im = picture("RGBA")
        im.putpixel((0, 0), (1, 2, 3, 0))
        path = s.save(ready(im), self.folder, "x", "png")
        self.assertEqual(self.open(path).tobytes(), im.tobytes())
        self.assertEqual(self.open(s.save(ready(picture("RGBA")), self.folder, "y", "png")).mode, "RGB", "nothing is see-through")

    def test_what_is_see_through_becomes_white_in_a_jpg(self):
        im = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        im.paste((255, 0, 0, 255), (16, 0, 32, 32))
        self.assertTrue(ready(im).see_through)
        saved = self.open(s.save(ready(im), self.folder, "x", "jpg"))
        self.assertGreater(min(saved.getpixel((4, 16))), 245)
        self.assertGreater(saved.getpixel((28, 16))[0], 245)
        self.assertFalse(ready(picture("RGBA")).see_through)
        self.assertFalse(ready(picture()).see_through)

    def test_a_grey_picture_stays_grey_and_a_profile_of_other_colours_is_left_out(self):
        for kind in ("jpg", "png"):
            im = self.open(s.save(ready(picture("L", icc_profile=SRGB)), self.folder, kind, kind))
            self.assertEqual((im.mode, im.info.get("icc_profile")), ("L", None))

    def test_the_cameras_data_go_along_upright_and_without_the_old_small_picture(self):
        photo = self.photo()
        for kind in ("jpg", "png"):
            with self.subTest(kind):
                exif = self.open(s.save(ready(photo=photo), self.folder, kind, kind)).getexif()
                camera, place = exif.get_ifd(CAMERA), exif.get_ifd(PLACE)
                self.assertEqual((exif[0x0110], exif[0x0112], exif[0x010E]), ("Camera X", 1, "On holiday"))
                self.assertEqual((camera[0x9003], camera[0xA002], camera[0xA003], place[1]), ("2025:06:01 12:00:00", 64, 48, "N"))
                self.assertFalse(exif.get_ifd(ExifTags.IFD.IFD1))
        self.assertEqual(self.open(photo).size, (48, 64), "the photo is as it was")

    def test_a_photo_without_them_or_gone_or_no_photo(self):
        plain = self.folder / "plain.jpg"
        Image.new("RGB", (4, 4)).save(plain)
        (self.folder / "raw.dng").write_bytes(b"no picture Pillow knows")
        for photo in (None, plain, self.folder / "gone.jpg", self.folder / "raw.dng"):
            with self.subTest(photo):
                self.assertNotIn("exif", self.open(s.save(ready(photo=photo), self.folder, "x", "jpg", replace=True)).info)

    def test_a_makers_long_notes_make_room(self):
        data = s.camera_data(self.photo(), (64, 48))
        data[CAMERA] = {**data[CAMERA], s.MAKER: b"m" * 70000}
        with patch.object(s, "camera_data", return_value=data):
            exif = self.open(s.save(ready(), self.folder, "x", "jpg")).getexif()
        self.assertEqual((exif.get_ifd(CAMERA).get(s.MAKER), exif[0x0110]), (None, "Camera X"))

    def test_what_it_cannot_write_without_loss(self):
        self.assertEqual([s.cannot("rgb", 8), s.cannot("grayscale", 8), s.cannot("indexed", 8), s.cannot("rgb", None), s.cannot("", 8)],
                         [""] * 5)
        for mode, depth, word in (("cmyk", 8, "CMYK"), ("lab", 8, "Lab"), ("rgb", 16, "16 bits"), ("grayscale", 32, "32 bits")):
            said = s.cannot(mode, depth)
            self.assertIn(word, said)
            self.assertIn("File, Save a Copy", said)


class NothingIsWrittenOver(Folder):
    def test_a_name_that_is_taken_is_a_question(self):
        photo = self.photo()
        before = photo.read_bytes()
        (self.folder / "other.jpg").write_bytes(b"theirs")
        with self.assertRaises(s.Exists) as asked:
            s.save(ready(photo=photo), self.folder, "Harbour 2025", "jpg")
        self.assertEqual((asked.exception.path, asked.exception.photo), (photo, True))
        with self.assertRaises(s.Exists) as asked:
            s.save(ready(photo=photo), self.folder, "other", "jpg")
        self.assertFalse(asked.exception.photo)
        self.assertEqual((photo.read_bytes(), (self.folder / "other.jpg").read_bytes()), (before, b"theirs"))
        s.save(ready(photo=photo), self.folder, "other", "jpg", replace=True)
        self.assertTrue((self.folder / "other.jpg").read_bytes().startswith(b"\xff\xd8"))
        self.assertEqual({p.name for p in self.folder.iterdir()}, {"Harbour 2025.jpg", "other.jpg"}, "nothing else is left")

    def test_a_file_that_comes_up_while_it_is_written(self):
        real = s.encode

        def slow(*args):
            (self.folder / "x.jpg").write_bytes(b"theirs")
            return real(*args)

        with patch.object(s, "encode", slow), self.assertRaises(s.Exists):
            s.save(ready(), self.folder, "x", "jpg")
        self.assertEqual([(p.name, p.read_bytes()) for p in self.folder.iterdir()], [("x.jpg", b"theirs")])

    def test_a_folder_that_takes_nothing(self):
        for err, word in ((PermissionError(13, "no"), "may not write"), (OSError(28, "full"), "full"), (OSError(5, "?"), "could not")):
            with self.subTest(word), patch.object(Path, "write_bytes", side_effect=err), self.assertRaises(s.NotSaved) as told:
                s.save(ready(), self.folder, "x", "jpg")
            self.assertIn(word, str(told.exception))
        with self.assertRaises(s.NotSaved) as told:
            s.save(ready(), self.folder / "gone", "x", "jpg")
        self.assertIn("not there any more", str(told.exception))


class TheNote(Folder):
    """Say in the file that AI was used."""

    def test_only_when_it_is_wanted_and_only_what_is_true(self):
        for more, wanted in (
            ({"steps": (AI,)}, (s.EDITED_WITH_AI, "Edited with AI: Roodini (RORem) painted over parts of this photo")),
            ({"steps": (OLD, PATCH)}, (s.EDITED_WITH_AI, "Edited with AI: Roodini painted over parts of this photo")),
            ({"steps": (AI, Step(CHANGED, "Qwen", "a red door"))},
             (s.EDITED_WITH_AI, "Edited with AI: Roodini (RORem, Qwen) painted over parts of this photo")),
            ({"steps": (Step(LARGER, "FIBO"),)}, (s.EDITED_WITH_AI, "Edited with AI: Roodini (FIBO) made this photo larger")),
            ({"steps": (Step(LARGER, "Qwen (paid)"), AI, Step(REMOVED, "RORem"))},
             (s.EDITED_WITH_AI, "Edited with AI: Roodini (Qwen paid, RORem) painted over parts of this photo and made it larger")),
            ({"steps": (Step(MADE, "FLUX 3", "a fox"),), "made": True},
             (s.MADE_BY_AI, "Made with AI: Roodini (FLUX 3) painted this picture")),
            ({"steps": (PATCH,), "touched": True}, ("", "")),
            ({"touched": True}, (s.EDITED_WITH_AI, "Edited with AI: Roodini")),  # its layers have become one: nobody knows what they did
            ({}, ("", "")),  # a photo nobody has worked on
        ):
            with self.subTest(more):
                self.assertEqual(s.note(ready(**more)), wanted)

    def test_it_is_in_the_file_where_programs_look(self):
        said = Step(CHANGED, "Zoë & <co>", "a red door")
        for kind in ("jpg", "png"):
            for say in (True, False):
                with self.subTest(kind, say=say):
                    path = s.save(ready(steps=(said,), photo=self.photo()), self.folder, "x", kind, say=say, replace=True)
                    with Image.open(path) as im:
                        im.load()
                        xmp = im.info.get("xmp") or im.info.get("XML:com.adobe.xmp") or b""
                        xmp = xmp if isinstance(xmp, str) else xmp.decode("utf-8")
                        about = im.getexif()[0x010E]
                        texts = getattr(im, "text", {})
                    if not say:
                        self.assertEqual((xmp, about, texts), ("", "On holiday", {}))
                        continue
                    self.assertIn(f"<Iptc4xmpExt:DigitalSourceType>{s.EDITED_WITH_AI}</Iptc4xmpExt:DigitalSourceType>", xmp)
                    self.assertIn("Zoë &amp; &lt;co&gt;", xmp)
                    self.assertNotIn("a red door", xmp, "what was asked for is nobody's business")
                    self.assertTrue(about.startswith("On holiday Edited with AI: Roodini (Zo? & <co>)"), about)
                    if kind == "png":
                        self.assertIn("Zoë & <co>", texts["Description"])
                    from xml.dom import minidom

                    body = re.sub(r"<\?xpacket.*?\?>", "", xmp).strip()
                    self.assertEqual(minidom.parseString(body.encode()).documentElement.tagName, "x:xmpmeta")

    def test_words_too_long_for_a_jpg(self):
        path = s.save(ready(steps=(Step(CHANGED, "x" * 80000),)), self.folder, "x", "jpg", say=True)
        with Image.open(path) as im:
            im.load()
        self.assertEqual(im.size, (64, 48))


class WhatThePhotosFileSaysAlready(Folder):
    """A file with the mark was opened again: the card said that no AI was used, and the new file had lost it."""

    def again(self, first, *steps):
        return s.Ready(first.name, picture(), photo=first, steps=steps, marked=s.marked(first))

    def test_it_is_carried_on(self):
        said = "Edited with AI: Roodini (RORem) painted over parts of this photo"
        for kind in (s.JPG, s.PNG):
            with self.subTest(kind):
                first = s.save(ready(steps=(AI,)), self.folder, "castle edited", kind, say=True)
                self.assertEqual(s.marked(first), (s.EDITED_WITH_AI, said))
                for say in (True, False):  # without the tick Roodini adds nothing, and takes nothing away
                    second = s.save(self.again(first), self.folder, f"castle {say}", kind, say=say)
                    self.assertEqual(s.marked(second), (s.EDITED_WITH_AI, said))
                    with Image.open(second) as im:
                        self.assertEqual(im.getexif()[s.DESCRIPTION], said, "once, not twice")

    def test_what_has_come_since_stands_behind_it(self):
        first = s.save(ready(steps=(AI,)), self.folder, "castle edited", s.JPG, say=True)
        more = Step(CHANGED, "Qwen", "a red door")
        source, words = s.note(self.again(first, more))
        self.assertEqual((source, words),
                         (s.EDITED_WITH_AI, "Edited with AI: Roodini (RORem, Qwen) painted over parts of this photo"))
        self.assertEqual(s.note(self.again(first, AI))[1], "Edited with AI: Roodini (RORem) painted over parts of this photo")
        flat = s.save(ready(touched=True), self.folder, "flat", s.JPG, say=True)
        self.assertEqual([s.note(self.again(flat, *steps))[1] for steps in ((), (AI,))],
                         ["Edited with AI: Roodini", "Edited with AI: Roodini (RORem) painted over parts of this photo"])
        larger = s.save(self.again(first, Step(LARGER, "FIBO")), self.folder, "larger", s.JPG, say=True)
        self.assertEqual(s.note(self.again(larger, AI))[1],
                         "Edited with AI: Roodini (RORem, FIBO) painted over parts of this photo and made it larger")
        made = s.save(ready(steps=(Step(MADE, "FLUX 3"),), made=True), self.folder, "made", s.JPG, say=True)
        self.assertEqual(s.note(self.again(made, AI)), (s.MADE_BY_AI, "Made with AI: Roodini (FLUX 3, RORem) painted this picture"))

    def test_the_mark_of_another_program(self):
        path = self.photo()
        with Image.open(path) as im:
            im.save(path, exif=im.getexif(), xmp=s.packet(s.MADE_BY_AI, "A lake & a boat"))
        self.assertEqual(s.marked(path), (s.MADE_BY_AI, "A lake & a boat"))
        second = s.save(self.again(path), self.folder, "second", s.JPG)
        self.assertEqual(s.marked(second), (s.MADE_BY_AI, "A lake & a boat"))
        self.assertEqual(s.note(self.again(path, AI)), (s.MADE_BY_AI, "Edited with AI: Roodini (RORem) painted over parts of this photo"))

    def test_a_file_that_says_nothing(self):
        self.assertEqual([s.marked(path) for path in (None, self.photo(), self.folder / "gone.jpg", self.folder)], [("", "")] * 4)


class BeforeAndAfter(Folder):
    def test_side_by_side_as_tall_as_the_lower_of_the_two(self):
        photo = self.photo()  # on its side: 64 x 48 as it is seen
        self.assertEqual(s.size_before(photo), (64, 48))
        for size, wanted in (((64, 48), (130, 48)), ((128, 48), (194, 48)), ((32, 24), (66, 24))):  # as it was; expanded; smaller
            with self.subTest(size):
                now = s.Ready("Harbour 2025.jpg", Image.new("RGB", size, "red"), photo=photo, before=(64, 48))
                path = s.save(now, self.folder, "both", s.JPG, replace=True, both=True)
                with Image.open(path) as im:
                    high = im.height
                    self.assertEqual((im.size, im.getexif().get(s.ORIENTATION)), (wanted, 1))
                    left, right = im.getpixel((high // 2, high // 2)), im.getpixel((im.width - high // 2, high // 2))
                self.assertTrue(left[1] > 100 > left[0] and right[0] > 200 > right[1], (left, right))
                high, one, two, gap = s.pair_size((64, 48), size)
                self.assertEqual((one + gap + two, high), wanted)

    def test_the_words_before_and_after(self):
        """Jonas: "which side is real, only I know"."""
        for size in ((200, 140), (600, 400), (1536, 1024), (300, 1200)):
            for ground in ("white", "black"):
                with self.subTest(size, ground=ground):
                    path = self.folder / f"{ground}.png"
                    Image.new("RGB", size, ground).save(path)
                    now = s.Ready("x.png", Image.new("RGB", size, ground), photo=path)
                    plain, said = s.pair(now, s.PNG, worded=False).image, s.pair(now, s.PNG).image
                    changed = ImageChops.difference(plain, said).convert("L")
                    halves = [changed.crop((at, 0, at + size[0], size[1])).getbbox() for at in (0, said.width - size[0])]
                    for box in halves:  # in the lower left corner of each half, and small
                        self.assertLess((box[2] - box[0]) * (box[3] - box[1]), 0.25 * size[0] * size[1])
                        self.assertTrue(box[0] < size[0] / 8 and box[1] > size[1] / 2 and box[2] <= size[0], box)
                    self.assertGreater(halves[0][2], halves[1][2], "Before is the longer word")
                    self.assertGreater(said.convert("L").getextrema()[1], 240)  # bright letters
                    self.assertLess(said.convert("L").getextrema()[0], 130)  # on a dark plate
        tiny = s.Ready("x.png", Image.new("RGB", (16, 16)), photo=self.photo())
        self.assertEqual(s.pair(tiny, s.PNG).image.tobytes(), s.pair(tiny, s.PNG, worded=False).image.tobytes())

    def test_the_words_can_be_read_on_every_shape(self):
        """By the height of one half they were 5.6 pixels high on a panorama that fits the screen, and 54 beside 108 on halves of
        two widths."""
        for before, after in (((6000, 1000),) * 2, ((800, 2400),) * 2, ((800, 2400), (3200, 2400)), ((4000, 3000),) * 2, ((1200, 800),) * 2):
            with self.subTest(before=before, after=after):
                path = self.folder / "was.png"
                Image.new("RGB", before, "white").save(path)
                now = s.Ready("x.png", Image.new("RGB", after, "white"), photo=path)
                with patch.object(s, "_write", wraps=s._write) as write:
                    both = s.pair(now, s.PNG).image
                sizes = [call.args[-1] for call in write.call_args_list]
                self.assertEqual(len(sizes), 2)
                self.assertEqual(sizes[0], sizes[1])
                seen = sizes[0] * min(1, 1500 / both.width, 800 / both.height)
                self.assertTrue(20 <= seen <= 30, seen)

    def test_both_in_the_colours_of_the_picture(self):
        self.photo()
        other = ImageCms.ImageCmsProfile(ImageCms.createProfile("XYZ")).tobytes()  # not one of red, green and blue
        for profile in (SRGB, other, b""):
            now = ready(Image.new("RGB", (64, 48), "red"), photo=self.folder / "Harbour 2025.jpg")
            now.image.info["icc_profile"] = profile
            made = s.pair(now, s.JPG)
            self.assertEqual((made.image.size, made.image.info.get("icc_profile") or b""), ((130, 48), profile))

    def test_what_is_see_through_stays_so_in_a_png(self):
        self.photo()
        now = ready(Image.new("RGBA", (64, 48)), photo=self.folder / "Harbour 2025.jpg")
        made = s.pair(now, s.PNG)
        self.assertEqual((made.see_through, made.image.getpixel((120, 20))[3], made.image.getpixel((5, 5))[3]), (True, 0, 255))

    def test_no_wider_than_a_jpg_can_be(self):
        high, left, right, gap = s.pair_size((40000, 1000), (40000, 1000), s.JPG)
        self.assertLessEqual(left + right + gap, s.WIDEST)
        self.assertEqual((left, high < 1000), (right, True))
        self.assertEqual(s.pair_size((40000, 1000), (40000, 1000), s.PNG)[:3], (1000, 40000, 40000))

    def test_a_photo_that_is_gone_meanwhile(self):
        now = ready(photo=self.folder / "gone.jpg", before=(64, 48))
        self.assertIsNone(s.size_before(now.photo))
        with self.assertRaisesRegex(s.NotSaved, "no before"):
            s.save(now, self.folder, "both", s.JPG, both=True)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_its_name(self):
        for tab in ("Lake.jpg", "Lake edited.jpg", "Lake before and after 2.jpg"):
            self.assertEqual(s.proposed(tab, self.folder, both=True), "Lake before and after")
        self.assertEqual(s.proposed("Lake before and after.jpg", self.folder), "Lake edited")


class NearlyAllNoise(Folder):
    def test_it_is_saved_all_the_same(self):
        """Pillow keeps too little room for such a picture, and the card said "Press Save to try again" for ever."""
        im = Image.frombytes("RGB", (400, 300), os.urandom(400 * 300 * 3))
        path = s.save(ready(im, steps=(AI,)), self.folder, "noise", s.JPG, say=True)
        with Image.open(path) as back:
            back.load()
            self.assertEqual((back.size, s.marked(path)[0]), ((400, 300), s.EDITED_WITH_AI))


class ShowInFolder(unittest.TestCase):
    def test_each_system(self):
        path = Path("folder") / "a picture.jpg"
        for system, wanted in (("win32", f'"{os.environ.get("SYSTEMROOT") or "C:" + chr(92) + "Windows"}{chr(92)}explorer.exe" /select,"{path}"'), ("darwin", ["open", "-R", str(path)]),
                               ("linux", ["xdg-open", "folder"])):
            with self.subTest(system), patch.object(s.sys, "platform", system), patch.object(s.subprocess, "Popen") as run:
                s.show(path)
            run.assert_called_once_with(wanted)


class TheUsualFolder(Folder):
    def test_linux_may_call_it_something_else(self):
        (self.folder / "Bilder").mkdir()
        (self.folder / "user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/x"\nXDG_PICTURES_DIR="$HOME/Bilder"\n', "utf-8")
        with patch.object(s.sys, "platform", "linux"), patch.object(Path, "home", return_value=self.folder), \
                patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.folder)}):
            self.assertEqual(s.usual_folder(), self.folder / "Bilder")
            (self.folder / "Bilder").rmdir()
            self.assertEqual(s.usual_folder(), self.folder)
            (self.folder / "Pictures").mkdir()
            self.assertEqual(s.usual_folder(), self.folder / "Pictures")


if __name__ == "__main__":
    unittest.main()
