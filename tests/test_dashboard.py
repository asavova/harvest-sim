import json
import unittest
from http.client import HTTPConnection
from threading import Thread
from app import Dashboard, ThreadingHTTPServer
from harvestsim.run import DEFAULTS


class DashboardTests(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Dashboard)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.client = HTTPConnection(*server.server_address)
        self.addCleanup(self.client.close)

    def test_page_and_simulation(self):
        self.client.request("GET", "/")
        self.assertIn(b"Run simulation", self.client.getresponse().read())
        cfg = DEFAULTS | {
            "devices": "2",
            "days": "1",
            "initial-j": "0",
            "harvest-uw": "0",
        }
        self.client.request(
            "POST", "/run", json.dumps(cfg), {"Content-Type": "application/json"}
        )
        response = self.client.getresponse()
        self.assertEqual(response.status, 200)
        result = json.load(response)
        self.assertEqual((result["shutdowns"], result["charge"]), (2, 0))
        self.assertEqual(len(result["trace"]), 97)

    def test_invalid_settings(self):
        cfg = DEFAULTS | {"initial-j": "20"}
        self.client.request(
            "POST", "/run", json.dumps(cfg), {"Content-Type": "application/json"}
        )
        response = self.client.getresponse()
        self.assertEqual(response.status, 400)
        self.assertIn(b"exceeds capacity", response.read())

    def test_mission_contract(self):
        self.client.request("GET", "/mission")
        rules = json.load(self.client.getresponse())
        self.assertEqual(rules["fixed"]["devices"], "1")
        self.client.request(
            "POST",
            "/mission",
            json.dumps({"sample-s": 300, "transmit-s": 1800}),
            {"Content-Type": "application/json"},
        )
        r = json.load(self.client.getresponse())
        self.assertEqual(r["mission"]["target_samples"], rules["target_samples"])
        self.assertTrue(r["mission"]["qualified"])
        self.assertEqual(len(r["trace"]), 97)
