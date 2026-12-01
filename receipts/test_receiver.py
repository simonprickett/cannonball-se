"""Run: .venv/bin/python -m unittest test_receiver -v   (no printer or Alloy needed)"""
import copy
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from config import ReceiptConfig, ReceiverConfig
from otlp import game_ends
from receiver import Printer, make_server

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "otlp_logs.json").read_text())


def fresh(payload=FIXTURE):
    """Copy of the fixture with every end_epoch_ms set to now, so the stale check passes."""
    p = copy.deepcopy(payload)
    now = str(int(time.time() * 1000))
    for rec in p["resourceLogs"][0]["scopeLogs"][0]["logRecords"]:
        for a in rec["attributes"]:
            if a["key"] == "end_epoch_ms":
                a["value"]["intValue"] = now
    return p


class Parse(unittest.TestCase):
    def test_only_session_end_with_fields(self):
        msgs = game_ends(FIXTURE)
        self.assertEqual(len(msgs), 2)  # heartbeat ignored
        m = msgs[0]
        self.assertEqual((m["initials"], m["score"], m["stage"], m["host"]), ("J.P", 9876543, 5, "redpi4"))
        self.assertEqual(m["game_id"], "0badc0de0badc0de0badc0de0badc0de")
        self.assertEqual(m["ended_at"], "2025-12-29T09:20:01Z")
        self.assertIsNone(msgs[1]["initials"])

    def test_empty_and_garbage(self):
        self.assertEqual(game_ends({}), [])
        self.assertEqual(game_ends({"resourceLogs": [{"scopeLogs": [{"logRecords": [{}]}]}]}), [])


class Server(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "r.raw"
        self.start(f"file:{self.out}")

    def start(self, sink):
        self.printer = Printer(ReceiverConfig(sink=sink), ReceiptConfig())
        self.printed = 0
        real = self.printer.print_one

        def counting(msg):
            self.printed += 1
            return real(msg)

        self.printer.print_one = counting
        self.printer.start()
        self.server = make_server(self.printer, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.tmp.cleanup()

    def post(self, payload, path="/v1/logs", ctype="application/json"):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", json.dumps(payload).encode(),
                                     {"Content-Type": ctype})
        try:
            return urllib.request.urlopen(req).status
        except urllib.error.HTTPError as e:
            return e.code

    def wait_idle(self):
        time.sleep(0.3)

    def test_prints_once_and_skips_zero_score_and_duplicates(self):
        self.assertEqual(self.post(fresh()), 200)
        self.assertEqual(self.post(fresh()), 200)  # Alloy retry of the same game
        self.wait_idle()
        self.assertEqual(self.printed, 1)  # not twice, and the zero-score game in the fixture is skipped
        data = self.out.read_bytes()
        self.assertIn(b"9,876,543", data)
        self.assertIn(b"J.P", data)

    def test_stale_game_not_printed(self):
        self.assertEqual(self.post(FIXTURE), 200)  # ended in 2025
        self.wait_idle()
        self.assertFalse(self.out.exists())

    def test_broken_printer_still_replies_200(self):
        self.server.shutdown()
        self.start("serial:/dev/does-not-exist")
        self.assertEqual(self.post(fresh()), 200)
        self.wait_idle()  # worker logs the failure and carries on
        self.assertEqual(self.printed, 1)
        self.assertEqual(self.post(fresh(), path="/v1/other"), 200)

    def test_protocol_errors(self):
        self.assertEqual(self.post(FIXTURE, ctype="application/x-protobuf"), 415)
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/logs", b"{nope",
                                     {"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        self.assertEqual(cm.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
