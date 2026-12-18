# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Toolbar computer menu, using in-memory routes and no live connection."""

import unittest
from unittest.mock import Mock, patch

from openfill_photocraft import canvas_engine as ce


class EngineMenuTests(unittest.TestCase):
    def setUp(self):
        self.ws = Mock(mode="expand")
        bar = self.ws.bar
        bar._model.return_value = "local"
        bar.fonts.body.measure.side_effect = len
        bar.call_soon.side_effect = lambda fn, *args: fn(*args)
        self.service = service = bar.service
        service.app.settings.remote_fibo = True
        service.app.settings.fibo_source = "a"
        service.routes.sources = {"a": True, "b": True}
        self.data = {
            "enabled": False, "shared": "Studio", "routes": dict.fromkeys(ce.MODES, "shared"),
            "choices": [
                {"id": "shared", "name": "Shared · Studio", "modes": ce.MODES},
                {"id": "a", "name": "Studio", "modes": ce.MODES},
                {"id": "b", "name": "Laptop", "modes": ce.MODES},
                {"id": "helper", "name": "Helper", "modes": ["select"]},
            ],
        }
        service.routes.describe.return_value = self.data

    def populate(self):
        menu = Mock()
        with patch.object(ce.tk, "StringVar", side_effect=lambda _, value: value):
            ce.engine_menu(self.ws, menu, lambda action: action)
        self.current = menu.engine_choice
        self.commands = {call.kwargs["label"]: call.kwargs.get("command") for call in (
            menu.add_command.call_args_list + menu.add_radiobutton.call_args_list
        )}

    def test_shared_connection_is_deferred_and_the_current_choice_is_a_noop(self):
        with patch.object(ce.threading, "Thread") as thread:
            self.populate()
            self.assertEqual(self.current, "a")
            self.assertNotIn("Helper", self.commands)
            self.commands["Studio"]()
            thread.assert_not_called()
            self.commands["Laptop"]()
            self.service.select_source.assert_not_called()
            self.service.select_source.return_value = {"name": "Laptop", "ok": True, "detail": "ok"}
            thread.call_args.kwargs["target"]()
        self.service.select_source.assert_called_once_with("b", wait=ce.CHECK_WAIT)
        self.service.configure_engines.assert_not_called()
        self.ws.bar.refresher.wake.set.assert_called_once()
        self.ws.panel.assert_not_called()
        self.ws.notice.assert_called_once_with("Connected to Laptop.")

    def test_expand_routes_edit_only_and_preserves_later_assignments(self):
        self.data["enabled"] = True
        self.populate()
        self.assertEqual(self.current, "shared")
        self.assertNotIn("Helper", self.commands)
        self.service.routes.describe.return_value = {**self.data, "routes": dict(self.data["routes"], remove="a")}
        self.commands["Laptop"]()
        self.service.configure_engines.assert_called_once_with(True, dict(self.data["routes"], edit="b", remove="a"))
        self.service.select_source.assert_not_called()
        self.ws.panel.assert_not_called()

    def test_select_helper_and_stale_routing_guard(self):
        self.ws.mode = "select"
        self.data["enabled"] = True
        self.populate()
        self.data["enabled"] = False
        self.commands["Helper"]()
        self.service.configure_engines.assert_not_called()
        self.service.select_source.assert_not_called()
        self.ws.notice.assert_called_once()

    def test_managed_server_list_and_cloud_model_remain_independent(self):
        self.service.app.settings.remote_fibo = False
        self.ws.bar._model.return_value = "cloud:openai:example"
        self.data.update(sharedId="managed", servers=[{"id": "managed", "name": "Managed ComfyUI"}])
        self.populate()
        self.assertIn("Computer for every tool · OpenAI stays selected", self.commands)
        self.assertEqual(self.current, "managed")
        self.assertIn("Managed ComfyUI", self.commands)
        self.assertNotIn("Laptop", self.commands)
        self.commands["Computer settings…"]()
        self.ws.panel.assert_called_once_with("engine")
        self.service.configure_cloud.assert_not_called()
        self.ws.bar._model_picked.assert_not_called()

    def test_check_uses_active_route_without_leaking_errors(self):
        self.service.app.settings.remote_fibo = False
        self.service.check_backend.side_effect = RuntimeError("secret")
        with patch.object(ce.threading, "Thread") as thread:
            self.populate()
            self.commands["Check connection"]()
            thread.call_args.kwargs["target"]()
        self.service.check_backend.assert_called_once_with("edit", wait=ce.CHECK_WAIT)
        self.service.select_source.assert_not_called()
        self.assertNotIn("secret", self.ws.notice.call_args.args[0])
        self.ws.panel.assert_not_called()
