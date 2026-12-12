import json
import unittest
from http.client import HTTPConnection
from threading import Thread
from app import Dashboard, ThreadingHTTPServer
from harvestsim.lab.web import catalog, web_run


class WebLabTests(unittest.TestCase):
    def setUp(self):
        self.request = {
            "scenario": "mixed-fleet",
            "group": "outside",
            "sample_ms": 15000,
            "transmit_ms": 90000,
        }

    def test_all_catalog_defaults_can_be_run(self):
        for entry in catalog():
            g = entry["groups"][0]
            r = web_run(
                {
                    "scenario": entry["key"],
                    "group": g["name"],
                    "sample_ms": g["sample_ms"],
                    "transmit_ms": g["transmit_ms"],
                }
            )
            self.assertEqual(r["duration_ms"], entry["duration_ms"])
            self.assertEqual(len(r["groups"][0]["observations"]), 97)
            self.assertLessEqual(len(r["groups"][0]["events"]), 32)

    def test_web_edits_are_isolated_per_request(self):
        a = web_run(self.request)
        b = web_run(self.request | {"sample_ms": 50000})
        c = web_run(self.request)
        self.assertEqual(a, c)
        self.assertNotEqual(a["fingerprint"], b["fingerprint"])
        self.assertEqual(a["groups"][1], b["groups"][1])

    def test_request_validation_and_work_budget(self):
        for invalid in [
            self.request | {"sample_ms": False},
            self.request | {"group": "typo"},
            self.request | {"sample_ms": 1},
            self.request | {"scenario": []},
            self.request | {"extra": "surprise"},
            None,
        ]:
            with self.subTest(request=invalid), self.assertRaises(ValueError):
                web_run(invalid)

    def test_browser_api_roundtrip(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Dashboard) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            client = HTTPConnection(*server.server_address)
            try:
                for path, marker in [
                    ("/", "/lab"),
                    ("/lab", "Engineering lab"),
                    ("/lab.js", "/lab/run"),
                ]:
                    client.request("GET", path)
                    response = client.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertIn(marker, response.read().decode())
                client.request("GET", "/lab/catalog")
                self.assertEqual(json.load(client.getresponse()), catalog())
                client.request(
                    "POST",
                    "/lab/run",
                    json.dumps(self.request),
                    {"Content-Type": "application/json"},
                )
                result = json.load(client.getresponse())
                self.assertEqual(result["device_count"], 16)
            finally:
                client.close()
                server.shutdown()
                thread.join()
