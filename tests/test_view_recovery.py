# SPDX-License-Identifier: Apache-2.0
"""An interrupted download can resume without submitting another prompt."""

import io
import json
import sys
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gimp-roodini"))

from roodini.comfy_api import SEND_RESTS, VIEW_RESTS, ComfyApiError, ComfyClient


class Download(unittest.TestCase):
    def test_one_repeat_for_interrupted_reads_only(self):
        for error in (URLError(TimeoutError()), ConnectionResetError(), IncompleteRead(b"part")):
            with self.subTest(exc=error), patch("roodini.comfy_api.urlopen") as fetch:
                fetch.side_effect = [error, io.BytesIO(b"complete")]
                with patch("roodini.comfy_api.time.sleep"):
                    self.assertEqual(ComfyClient().view("file #3.png", "run 2", "temp"), b"complete")
                self.assertEqual(fetch.call_count, 2)
                first, retry = fetch.call_args_list
                self.assertEqual(first.args[0].get_method(), "GET")
                self.assertEqual(retry.args[0].get_method(), "GET")
                self.assertEqual(first.args[0].full_url, retry.args[0].full_url)
                self.assertIn("/view?filename=file+%233.png&subfolder=run+2&type=temp", first.args[0].full_url)
                self.assertLessEqual(retry.kwargs["timeout"], 30)

    def test_a_finished_picture_outlives_a_connection_that_breaks_more_than_once(self):
        """Tried live: the connection to a studio computer was closed twice within a second, and a finished result was lost."""
        closed, refused = ConnectionResetError(), ConnectionRefusedError()
        for errors in ([closed, closed], [closed, refused, refused], [closed, IncompleteRead(b"part"), URLError(closed), refused]):
            with (self.subTest(errors=errors), patch("roodini.comfy_api.urlopen") as fetch,
                  patch("roodini.comfy_api.time.sleep") as rest):
                fetch.side_effect = [*errors, io.BytesIO(b"complete")]
                self.assertEqual(ComfyClient().view("file.png"), b"complete")
                self.assertEqual([c.args[0] for c in rest.call_args_list], list(VIEW_RESTS[:len(errors)]))

    def test_a_connection_that_stays_closed_is_given_up_after_half_a_minute(self):
        """Seven seconds were too short: a tunnel was away for longer, and the picture that was ready there was painted once more."""
        with patch("roodini.comfy_api.urlopen", side_effect=ConnectionResetError()) as fetch, patch("roodini.comfy_api.time.sleep") as rest:
            with self.assertRaises(ComfyApiError):
                ComfyClient().view("file.png")
            self.assertEqual(fetch.call_count, 1 + len(VIEW_RESTS))
            waited = sum(c.args[0] for c in rest.call_args_list)
            self.assertTrue(25 < waited < 35, waited)

    def test_never_requeues_prompt(self):
        with patch("roodini.comfy_api.urlopen", side_effect=URLError(TimeoutError())) as fetch:
            with self.assertRaises(ComfyApiError):
                ComfyClient().queue_prompt({})
            self.assertEqual(fetch.call_count, 1)

    def test_a_job_whose_connection_was_closed_is_looked_up_before_it_is_sent_again(self):
        """Tried live: "Qwen could not make a result (something went wrong)", because a tunnel closed one connection."""
        graph = {"1": {"class_type": "KSampler", "inputs": {"seed": 7, "cfg": 1.0}}}
        closed = ConnectionResetError()
        for what, answers, prompt_id, sent in (
            ("the server never got it", [closed, {}, {}, {"prompt_id": "new"}], "new", 2),
            ("it waits there", [closed, {"queue_pending": [[1, "mine", graph, {"client_id": "me"}, []]]}, {}], "mine", 1),
            ("it runs there", [closed, {"queue_running": [[1, "mine", graph, {"client_id": "me"}, []]]}, {}], "mine", 1),
            ("it is done", [closed, {}, {"mine": {"prompt": [1, "mine", graph, {"client_id": "me"}, []]}}], "mine", 1),
            ("somebody else's is the same", [closed, {"queue_running": [[1, "x", graph, {"client_id": "you"}, []]]}, {},
                                             {"prompt_id": "new"}], "new", 2),
            ("closed once more on the way", [closed, closed, {}, {}, {"prompt_id": "new"}], "new", 2),
        ):
            with self.subTest(what), patch("roodini.comfy_api.urlopen") as fetch, patch("roodini.comfy_api.time.sleep"):
                fetch.side_effect = [a if isinstance(a, Exception) else io.BytesIO(json.dumps(a).encode()) for a in answers]
                client = ComfyClient()
                client.client_id = "me"
                self.assertEqual(client.queue_prompt(graph), prompt_id)
                asked = [(c.args[0].get_method(), c.args[0].full_url.rsplit("/", 1)[-1]) for c in fetch.call_args_list]
                self.assertEqual(asked.count(("POST", "prompt")), sent, asked)

    def test_a_server_that_says_nothing_gets_a_job_once(self):
        with (patch("roodini.comfy_api.urlopen", side_effect=ConnectionResetError()) as fetch, patch("roodini.comfy_api.time.sleep") as rest,
              self.assertRaises(ComfyApiError)):
            ComfyClient().queue_prompt({})
        self.assertEqual([c.args[0].get_method() for c in fetch.call_args_list], ["POST"] + ["GET"] * len(SEND_RESTS))
        self.assertLess(sum(c.args[0] for c in rest.call_args_list), 10)

    def test_cancel_ends_the_rests_at_once(self):
        """The card said "Stopping…" for up to twenty seconds, and the job was sent once more all the same."""
        for ask in (lambda client: client.queue_prompt({}), lambda client: client.view("a.png"), lambda client: client.upload_image("a.png", b"x")):
            with patch("roodini.comfy_api.urlopen", side_effect=ConnectionResetError()) as fetch, patch("roodini.comfy_api.time.sleep") as rest:
                client = ComfyClient()
                client.given_up = Mock(side_effect=[False, False, True])
                with self.assertRaisesRegex(ComfyApiError, "cancelled"):
                    ask(client)
            self.assertEqual((fetch.call_count, rest.call_count), (1, 2))
            self.assertLessEqual(max(c.args[0] for c in rest.call_args_list), 0.1)

    def test_cancel_while_the_server_is_asked_for_a_job_sends_it_no_more(self):
        client, pressed = ComfyClient(), []
        client.given_up = lambda: bool(pressed)
        with (patch("roodini.comfy_api.urlopen", side_effect=ConnectionResetError()) as fetch, patch("roodini.comfy_api.time.sleep"),
              patch("roodini.comfy_api.time.monotonic", side_effect=range(0, 99, 9)),
              patch.object(client, "_job_of", side_effect=lambda _graph: pressed.append(True) or ""),
              self.assertRaisesRegex(ComfyApiError, "cancelled")):
            client.queue_prompt({})
        self.assertEqual(fetch.call_count, 1)

    def test_a_picture_is_sent_once_more(self):
        for errors, overwrite, fine in ((1, True, True), (len(SEND_RESTS), True, True), (len(SEND_RESTS) + 1, True, False), (1, False, False)):
            with (self.subTest(errors=errors, overwrite=overwrite), patch("roodini.comfy_api.urlopen") as fetch,
                  patch("roodini.comfy_api.time.sleep"), patch("roodini.comfy_api.engine_files.note")):
                fetch.side_effect = [*[ConnectionResetError()] * errors, io.BytesIO(b'{"name": "a.png", "subfolder": "s", "type": "temp"}')]
                if fine:
                    self.assertEqual(ComfyClient().upload_image("a.png", b"x", "s", overwrite), "s/a.png [temp]")
                else:
                    with self.assertRaises(ComfyApiError):
                        ComfyClient().upload_image("a.png", b"x", "s", overwrite)

    def test_no_third_attempt(self):
        with patch("roodini.comfy_api.urlopen", side_effect=URLError(TimeoutError())) as fetch:
            with self.assertRaises(ComfyApiError):
                ComfyClient().view("file.png")
            self.assertEqual(fetch.call_count, 2)

    def test_no_repeat_on_http_errors_or_bad_config(self):
        for error in (
            HTTPError("url", 404, "missing", {}, io.BytesIO(b"missing")),
            URLError("unknown url type"),
            ConnectionRefusedError(),
        ):
            with self.subTest(exc=error), patch("roodini.comfy_api.urlopen", side_effect=error) as fetch:
                with self.assertRaises(ComfyApiError):
                    ComfyClient().view("file.png")
                self.assertEqual(fetch.call_count, 1)

    def test_no_second_full_timeout(self):
        with (
            patch("roodini.comfy_api.urlopen", side_effect=TimeoutError()) as fetch,
            patch("roodini.comfy_api.time.monotonic", side_effect=[2, 122]),
        ):
            with self.assertRaises(ComfyApiError):
                ComfyClient().view("file.png")
            self.assertEqual(fetch.call_count, 1)
