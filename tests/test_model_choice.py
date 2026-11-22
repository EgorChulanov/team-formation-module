"""Model selection must report local inference and explicit fallback accurately."""
import os
import unittest
from unittest.mock import patch

import language_model
from server import explain_request


class ModelSelection(unittest.TestCase):
    @patch("language_model.ollama_json")
    def test_catalog_contains_only_local_completion_models(self, lookup):
        names = ["local:latest", "embed:latest", "cloud:latest"]
        def reply(opener, url, route, body=None, timeout=None):
            if route == "/api/tags":
                return {"models": [{"name": name} for name in names]}
            name = body["model"]
            return {"model_info": {"family": "example"},
                    "capabilities": ["embedding" if name.startswith("embed") else "completion"],
                    "remote_model": name if name.startswith("cloud") else ""}
        lookup.side_effect = reply
        models, unreadable = language_model.installed_models(None, "http://localhost")
        self.assertEqual(list(models), ["local:latest"])
        self.assertEqual(unreadable, 0)
        self.assertEqual(language_model.preferred_model(models, "missing"), "")

    @patch.dict(os.environ, {"TEAM_MODULE_LLM": "auto"})
    @patch("language_model.discover_runtime")
    @patch("language_model.LocalDiscussion.ollama_endpoint",
           side_effect=language_model.OllamaUnavailable("Ollama недоступна."))
    def test_explicit_model_is_never_substituted_by_gguf(self, endpoint, gguf):
        report = explain_request({"required_roles": ["plant"], "model": "local:large",
                                  "members": [{"id": "a", "name": "А", "roles": ["monitor"],
                                               "type": "ILE", "available": True}]})
        self.assertEqual(report["discussion"]["mode"], "ranked")
        self.assertIn("Ollama недоступна", report["discussion"]["note"])
        gguf.assert_not_called()

    @patch("language_model.ollama_json")
    def test_mismatched_inference_model_is_rejected(self, request):
        request.side_effect = [{"models": [{"name": "local:latest"}]},
                               {"model_info": {"family": "example"}, "capabilities": ["completion"]},
                               {"done": True, "model": "another:latest",
                                "message": {"content": "Кто возьмёт эту роль?"}}]
        with self.assertRaisesRegex(RuntimeError, "не подтвердила"):
            language_model.ollama_question(None, "http://localhost", {}, "local")


class ModelAPI(unittest.TestCase):
    def test_generation_then_redirect_to_external_service(self):
        """A redirect from local Ollama yields ranked output and no off-device request."""
        import json
        import socket
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from urllib.request import ProxyHandler, Request, build_opener
        from server import Handler, MODEL

        class LocalFixture(BaseHTTPRequestHandler):
            redirect = False
            def log_message(self, *args):
                pass

            def send_data(self, data):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(data).encode())

            def do_GET(self):
                if self.redirect:
                    self.send_response(302)
                    self.send_header("Location", "http://unreachable.invalid/api/tags")
                    self.end_headers()
                else:
                    self.send_data({"models": [{"name": "fixture:latest"}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/show":
                    self.send_data({"model_info": {"family": "fixture"}, "capabilities": ["completion"]})
                else:
                    self.send_data({"model": body["model"], "done": True,
                                    "message": {"content": "Кто возьмёт роль исполнителя?"}})

        def run_server(handler):
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            self.addCleanup(httpd.server_close)
            self.addCleanup(httpd.shutdown)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            return "http://127.0.0.1:" + str(httpd.server_port)

        ollama = run_server(LocalFixture)
        app = run_server(Handler)
        opener = build_opener(ProxyHandler({}))
        payload = {"members": [{"id": "a", "name": "А", "roles": ["plant"], "available": True}],
                   "required_roles": ["implementer"], "model": "fixture:latest"}
        def explain():
            req = Request(app + "/api/explain", data=json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json"})
            with opener.open(req, timeout=5) as response:
                return json.load(response)["discussion"]

        resolver = socket.getaddrinfo
        outside = []
        def loopback(host, *args, **kwargs):
            if host != "127.0.0.1":
                outside.append(host)
                raise OSError("External connection disabled by test")
            return resolver(host, *args, **kwargs)

        self.addCleanup(MODEL.close)
        with patch.dict(os.environ, {"TEAM_MODULE_LLM": "ollama", "TEAM_MODULE_OLLAMA_URL": ollama}), \
             patch("socket.getaddrinfo", side_effect=loopback):
            first = explain()
            self.assertEqual((first["mode"], first["model"]), ("generated", "Ollama / fixture:latest"))
            LocalFixture.redirect = True
            second = explain()
            self.assertEqual((second["mode"], second["model"]), ("ranked", "explain-ranker-1"))
            self.assertNotEqual(second["question"], first["question"])
            self.assertIn("HTTP 302", second["note"])
            with opener.open(app + "/api/models", timeout=5) as response:
                status = json.load(response)
            self.assertFalse(status["available"])
            self.assertEqual(status["models"], [])
            self.assertEqual(outside, [])
