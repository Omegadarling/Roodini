# SPDX-License-Identifier: Apache-2.0
"""Qwen Image 2.1's decoder can hand out a picture with see-through parts. In an edit they show the photo, never the
colours hidden under them, and a picture that is full stays as the decoder made it, to the last bit."""

import unittest

from roodini import png, workflow
from roodini.backend import H3_IMAGE_EDIT_TEMPLATE, InpaintRequest, ModelSpec, Sampling

PHOTO = [(0.1, 0.4, 0.2)] * 5
HIDDEN = (1.0, 0.0, 1.0)  # what lies under a see-through place
NEW = (0.25, 0.5, 0.75)
FILES = {
    "lightning": "qwen_image_2.1_lightning_v2_rl_bf16.safetensors",
    "full": "qwen_image_2.1_bf16.safetensors",
}


def graph(size=(640, 480), variations=1, references=(), whole_picture=False, model="lightning", **spec):
    spec = {"arch": "qwen_image", "template": "qwen21_edit", "unet": FILES[model], **spec}
    req = InpaintRequest(
        png.encode(2, 2, b"\xff" * 12, 3),
        png.encode(2, 2, b"\xff" * 4, 1),
        *size,
        1024,
        1024,
        "make the coat blue",
        "",
        ModelSpec(clip1="encoder.safetensors", vae="vae.safetensors", **spec),
        reference_images=tuple(b"" for _ in references),
        sampling=Sampling(batch=variations),
        whole_picture=whole_picture,
    )
    return workflow.build_fill(req, "photo.png", "mask.png", 7, workflow.Capabilities(), reference_refs=references)


def handed_out(g, decoded, selection=(1.0,) * 5, node=workflow.OUTPUT_NODE):
    """What the graph saves when the decoder gives ``decoded`` (pictures of RGBA pixels): ComfyUI's own sums, on a photo of
    five pixels. Scaling is left out, a picture keeps its pixels."""

    def ask(link):
        node, index = g[link[0]], link[1]
        kind, given = node["class_type"], node["inputs"]

        def its(name):
            return ask(given[name])

        if link[0] == "decode":
            return decoded
        if kind == "LoadImage":
            return [[(level,) * 3 for level in selection] if given["image"] == "mask.png" else PHOTO]
        if kind == "ImageScale" and given["upscale_method"] == "area":  # to a few pixels: here to one
            return [[tuple(sum(levels) / len(one) for levels in zip(*one, strict=True))] for one in its("image")]
        if kind == "ImageScale":
            return its("image")
        if kind == "MaskToImage":
            return [[(level,) * 3 for level in one] for one in its("mask")]
        if kind == "GrowMask":
            return [[max(one[max(0, at - given["expand"]) : at + 1 + given["expand"]]) for at in range(len(one))] for one in its("mask")]
        if kind == "SolidMask":
            return [[given["value"]] * len(PHOTO)]
        if kind == "RepeatImageBatch":
            return its("image") * given["amount"]
        if kind == "ImageToMask":
            return [[pixel[0] for pixel in one] for one in its("image")]
        if kind == "ThresholdMask":
            return [[float(level > given["value"]) for level in one] for one in its("mask")]
        if kind == "SplitImageWithAlpha":
            return [[(pixel[:3], 1.0 - pixel[3])[index] for pixel in one] for one in its("image")]
        if kind == "InvertMask":
            return [[1.0 - level for level in one] for one in its("mask")]
        if kind == "MaskComposite" and given["operation"] == "subtract":
            return [
                [max(0.0, a - b) for a, b in zip(one, two, strict=False)]
                for one, two in zip(its("destination"), its("source"), strict=False)
            ]
        if kind == "ImageCompositeMasked":
            under, over, mask = its("destination"), its("source"), its("mask")
            over, mask = (many * (len(under) // len(many)) for many in (over, mask))
            return [
                [
                    tuple(m * x + (1.0 - m) * y for x, y in zip(a, b, strict=False))
                    for a, b, m in zip(*three, strict=False)
                ]
                for three in zip(over, under, mask, strict=False)
            ]
        raise AssertionError(f"{link[0]}: {kind} is not known here")

    return ask(g[node]["inputs"]["images"])


class SeeThroughTests(unittest.TestCase):
    def assert_pixels(self, picture, wanted):
        for number, (pixel, right) in enumerate(zip(picture, wanted, strict=True)):
            for level, should in zip(pixel, right, strict=True):
                self.assertAlmostEqual(level, should, 6, f"pixel {number}")

    def test_the_photo_shows_where_the_picture_is_see_through(self):
        cut_out = [(*NEW, 1.0), (*NEW, 1.0), (*NEW, 1.0), (*HIDDEN, 0.0), (*HIDDEN, 0.0)]
        # 1024 x 1024 is the model's own size: that graph scales nothing.
        for more in ({}, {"model": "full"}, {"size": (1024, 1024)}, {"references": ("two.png", "three.png")}):
            for whole in (False, True):
                with self.subTest(whole_picture=whole, **more):
                    (picture,) = handed_out(graph(whole_picture=whole, **more), [cut_out])
                    # Also on the outermost pixel of what was drawn: enlarged, it fades into the hidden colours.
                    self.assert_pixels(picture, [NEW, NEW, *PHOTO[2:]])

    def test_a_full_picture_stays_as_it_is(self):
        # Such pictures have places that are not quite opaque; 230 of 255 was the least on seven edits.
        full = [(*NEW, level / 255) for level in (255, 254, 253, 247, 230)]
        for more in ({}, {"model": "full"}, {"variations": 2}):
            with self.subTest(**more):
                for picture in handed_out(graph(**more), [full] * more.get("variations", 1)):
                    self.assertEqual(picture, [NEW] * 5)  # equal, not nearly

    def test_an_edge_goes_over_into_the_photo(self):
        (picture,) = handed_out(graph(), [[(*NEW, 0.25)] * 5])
        self.assert_pixels(picture, [tuple((a + b) / 2 for a, b in zip(NEW, PHOTO[0], strict=False))] * 5)

    def test_of_several_results_only_the_see_through_one_shows_the_photo(self):
        full, empty = [(*NEW, 1.0)] * 5, [(*HIDDEN, 0.0)] * 5
        pictures = handed_out(graph(variations=3), [full, empty, full])
        self.assertEqual(len(pictures), 3)
        for picture, wanted in zip(pictures, ([NEW] * 5, PHOTO, [NEW] * 5), strict=False):
            self.assert_pixels(picture, wanted)

    def test_outside_the_selection_nothing_changes(self):
        cut_out = [(*HIDDEN, 0.0), (*NEW, 1.0), (*NEW, 1.0), (*NEW, 1.0), (*NEW, 1.0)]
        (picture,) = handed_out(graph(), [cut_out], selection=(1.0, 0.0, 1.0, 0.0, 0.2))
        self.assert_pixels(picture, [PHOTO[0], PHOTO[1], NEW, PHOTO[3], NEW])

    def test_it_is_scaled_before_it_is_taken_apart(self):
        # Scaled without its see-through channel, the hidden colours would run into the edges of what is kept.
        g = graph()
        self.assertEqual(g["out_scale"]["inputs"]["image"], ["decode", 0])
        self.assertEqual(g["selection_composite"]["inputs"]["source"], ["out_scale", 0])

    def test_with_a_large_photo_only_one_more_picture_is_as_large(self):
        """Five results of 24 megapixels: each full-size copy is 288 MB more, for every one of them."""
        g = graph(size=(6000, 4000), variations=5)
        small = {"decode"}
        for name in ("picture_parts", "opacity", "photo_weight", "photo_weight_grown", "photo_weight_image", "photo_weight_small"):
            made_of = {link[0] for link in g[name]["inputs"].values() if isinstance(link, list)}
            self.assertLessEqual(made_of, small, name)
            small.add(name)
        self.assertEqual(g[workflow.OUTPUT_NODE]["inputs"]["images"], ["photo_shows", 0])
        self.assertEqual(g["photo_shows"]["inputs"]["destination"], ["selection_composite", 0])

    def test_how_much_of_each_result_is_the_photo_is_handed_out_beside_it(self):
        pictures = [[(*NEW, 1.0)] * 2 + [(*HIDDEN, 0.0)] * 3, [(*NEW, 230 / 255)] * 5]
        shares = handed_out(graph(variations=2), pictures, node=workflow.SEE_THROUGH_NODE)
        self.assertEqual([round(one[0][0], 6) for one in shares], [0.6, 0.0])
        self.assertEqual(graph()[workflow.SEE_THROUGH_NODE]["class_type"], "PreviewImage")

    def test_a_model_whose_decoder_gives_full_pictures_keeps_its_graph(self):
        g = graph(arch="minimax_h3", template=H3_IMAGE_EDIT_TEMPLATE, unet="h3.safetensors")
        self.assertNotIn("SplitImageWithAlpha", {node["class_type"] for node in g.values()})


if __name__ == "__main__":
    unittest.main()
