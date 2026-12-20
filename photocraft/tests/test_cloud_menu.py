# SPDX-License-Identifier: Apache-2.0
"""Cloud model preferences are per profile and independent of cloud credentials."""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
try:
    from roodini_photocraft import (
        cloud_catalog,
        cloud_menu,
        cloud_settings,
        generate_size,
        web,
    )
finally:
    del sys.path[:3]

MODEL = "cloud:openai:gpt-image-2.5-flare"
REMOTE = {
    "id": "cloud:openrouter:example/paint",
    "provider": "openrouter",
    "name": "Example",
    "tasks": ["generate"],
    "supports_n": False,
    "ratios": ["1:1"],
    "resolution": None,
}
KEY = "offline-placeholder"


class MenuTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(
            os.environ, {v[1]: "" for v in cloud_settings.PROVIDERS.values()}
        )
        env.start()
        self.addCleanup(env.stop)
        os.environ["OPENAI_API_KEY"] = KEY
        self.cloud = cloud_settings.CloudSettings(self.root)
        self.service = SimpleNamespace(
            cloud=self.cloud, app=object(), busy=Mock(return_value=False)
        )
        self.api = web.Api(self.service)

    def enable(self):
        self.cloud.configure(
            {"enabled": True, "providers": {"openai": {"enabled": True}}}
        )

    def test_none_added_browsing_is_offline_and_does_not_change_consent(self):
        with patch.object(cloud_catalog, "discover", side_effect=AssertionError):
            info = self.cloud.model_status()
            self.assertTrue(info["models"])
            self.assertFalse(any(m["added"] for m in info["models"]))
            self.cloud.set_model(MODEL, ["generate", "remove"])
        self.assertFalse(self.cloud.path.exists())
        self.assertEqual(self.cloud.choices("generate"), [])
        with self.assertRaisesRegex(ValueError, "Turn on"):
            self.cloud.manual(MODEL, "generate")
        self.enable()
        self.assertEqual(self.cloud.choices("generate")[0][0], MODEL)
        self.assertIn("OpenAI", self.cloud.choices("generate")[0][1])
        self.assertFalse(self.cloud.choices("remove"))
        with self.assertRaisesRegex(ValueError, "image and mask"):
            self.cloud.manual(MODEL, "remove")
        self.cloud.configure({"allow_images": True})
        reopened = cloud_settings.CloudSettings(self.root)
        self.assertEqual(reopened.manual(MODEL, "remove")["id"], MODEL)
        self.assertFalse(reopened.choices("edit"))
        with self.assertRaises(ValueError):
            reopened.manual(MODEL, "edit")
        before = reopened.snapshot(images=True)[1]
        reopened.set_model(MODEL, [])
        self.assertFalse(cloud_settings.CloudSettings(self.root).choices("generate"))
        self.assertEqual(before, reopened.snapshot(images=True)[1])
        for f in self.root.glob("*.json"):
            self.assertNotIn(KEY, f.read_text("utf-8"))

    def test_revoked_switch_or_key_prevents_reuse(self):
        self.enable()
        self.cloud.set_model(MODEL, ["generate"])
        # The key (saved from OPENAI_API_KEY by the first start's one-time import) is forgotten: the variable,
        # still set, is never read again.
        self.cloud.configure({"providers": {"openai": {"clear": True}}})
        self.assertTrue(os.environ.get("OPENAI_API_KEY"))
        self.assertFalse(self.cloud.choices("generate"))
        with self.assertRaises(ValueError):
            self.cloud.manual(MODEL, "generate")
        self.assertFalse(cloud_settings.CloudSettings(self.root).choices("generate"))
        self.cloud.configure({"providers": {"openai": {"key": KEY}}})
        self.assertTrue(self.cloud.choices("generate"))
        self.cloud.configure({"providers": {"openai": {"enabled": False}}})
        self.assertFalse(self.cloud.choices("generate"))
        with self.assertRaises(ValueError):
            self.cloud.manual(MODEL, "generate")

    def test_corrupt_menu_cannot_damage_credentials_or_add_a_model(self):
        self.enable()
        for raw in (
            "[]",
            '{"version":1}',
            "[null]",
            '{"version":1,"added":{"fake":true}}',
        ):
            (self.root / "cloud-models.json").write_text(raw, encoding="utf-8")
            reopened = cloud_settings.CloudSettings(self.root)
            self.assertFalse(any(m["added"] for m in reopened.model_status()["models"]))
            self.assertTrue(reopened.snapshot()[1])

    def test_offline_starters_cannot_restore_a_delisted_model(self):
        key = next(
            row["id"]
            for row in cloud_catalog.builtin()
            if row["provider"] == "openrouter"
        )
        self.cloud.set_model(key, ["generate"])
        with patch.object(cloud_catalog, "discover", return_value=[REMOTE]):
            self.cloud.refresh_models("openrouter")
        restored = cloud_settings.CloudSettings(self.root)
        self.assertFalse(
            next(
                m["available"]
                for m in restored.model_status()["models"]
                if m["id"] == key
            )
        )
        restored.set_model(key, [])
        self.assertNotIn(
            key,
            [
                m["id"]
                for m in cloud_settings.CloudSettings(self.root).model_status()[
                    "models"
                ]
            ],
        )

    def test_explicit_refresh_persists_selected_ids_and_handles_delisting(self):
        with patch.object(
            cloud_catalog, "discover", return_value=[{**REMOTE, "unknown": KEY}]
        ):
            listing = self.cloud.refresh_models("openrouter")
        self.assertIn(REMOTE["id"], [m["id"] for m in listing["models"]])
        self.assertNotIn(KEY, (self.root / "cloud-models.json").read_text("utf-8"))
        self.cloud.set_model(REMOTE["id"], ["generate"])
        self.cloud = cloud_settings.CloudSettings(self.root)
        self.assertTrue(any(m["added"] for m in self.cloud.model_status()["models"]))
        before = self.cloud.model_status()
        with (
            patch.object(cloud_catalog, "discover", side_effect=OSError(KEY)),
            self.assertRaises(RuntimeError) as err,
        ):
            self.cloud.refresh_models("openrouter")
        self.assertNotIn(KEY, str(err.exception))
        self.assertEqual(self.cloud.model_status(), before)
        with patch.object(
            cloud_catalog,
            "discover",
            return_value=[{**REMOTE, "id": "cloud:openrouter:example/b"}],
        ):
            data = self.cloud.refresh_models("openrouter")
        self.assertFalse(
            next(m["available"] for m in data["models"] if m["id"] == REMOTE["id"])
        )
        with self.assertRaises(ValueError):
            self.cloud.set_model(REMOTE["id"], ["generate"])
        self.cloud.set_model(REMOTE["id"], [])
        self.assertFalse(any(m["added"] for m in self.cloud.model_status()["models"]))

    def test_failed_write_or_forged_choice_does_not_change_state(self):
        before = self.cloud.model_status()
        with (
            patch.object(cloud_menu, "write_json", side_effect=OSError(KEY)),
            self.assertRaisesRegex(RuntimeError, "Could not save the model list"),
        ):
            self.cloud.set_model(MODEL, ["generate"])
        for key, modes in [
            (MODEL, True),
            (MODEL, ["select"]),
            ("cloud:fake:abc", ["generate"]),
            ("cloud:openrouter:example/unknown", ["generate"]),
            (MODEL, ["auto"]),
        ]:
            with self.assertRaises(ValueError):
                self.cloud.set_model(key, modes)
        self.assertEqual(before, self.cloud.model_status())

    def request(self, method, payload=None, auth=True):
        handler = object.__new__(web.make_handler(self.api))
        handler.path = "/api/cloud/models"
        packet = json.dumps(payload or {}).encode()
        handler.rfile = io.BytesIO(packet)
        handler.headers = {
            "X-OpenFill-Key": self.api.key if auth else "",
            "Content-Length": str(len(packet)),
        }
        handler._send = Mock()
        getattr(handler, "do_" + method)()
        code, response = handler._send.call_args.args[:2]
        self.assertNotIn(KEY.encode(), response)
        return code, response

    def test_browser_model_changes_require_auth_and_never_accept_route_or_key(self):
        for method in ("GET", "POST"):
            self.assertEqual(self.request(method, auth=False)[0], 403)
        self.assertEqual(self.request("GET")[0], 200)
        for p in (
            {"id": MODEL, "modes": ["generate"], "key": "x"},
            {"url": "whatever"},
            {"refresh": "anthropic"},
        ):
            self.assertEqual(self.request("POST", p)[0], 400)
        body = {"id": MODEL, "modes": ["generate"]}
        self.service.busy.return_value = True
        self.assertEqual(self.request("POST", body)[0], 400)
        self.service.busy.return_value = False
        code, response = self.request("POST", body)
        self.assertEqual(code, 200)
        chosen = [m for m in json.loads(response)["models"] if m["added"]]
        self.assertEqual([m["id"] for m in chosen], [MODEL])
        self.assertFalse(self.cloud.path.exists())

    def test_cloud_size_preview_works_without_a_local_model(self):
        for ratio in generate_size.RATIOS:
            plan = generate_size.resolve(None, REMOTE["id"], ratio, 2)
            self.assertEqual(plan["width"] % 16, 0)
            self.assertEqual(plan["height"] % 16, 0)
        for mp in (1, 1.1, 2.5):
            plan = generate_size.resolve(None, MODEL, "3:1", mp)
            self.assertLessEqual(plan["width"], 3 * plan["height"])
        with self.assertRaises(ValueError):
            generate_size.resolve(None, MODEL, "1:4", 1)
        with self.assertRaises(ValueError):
            generate_size.resolve(None, MODEL, "1:1", 1, references=1)
