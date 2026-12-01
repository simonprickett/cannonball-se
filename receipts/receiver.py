#!/usr/bin/env python3
"""Print a receipt when a game ends.

Alloy POSTs OTLP/JSON logs here (otelcol.exporter.otlphttp, encoding json, no compression); every
`game.session.end` becomes a receipt. If this process is not running, Alloy's receipt branch just drops its
batches and the game and the Grafana Cloud pipeline are unaffected. If the printer is missing or fails, the
receipt is logged and dropped. The HTTP reply never depends on the printer, so Alloy never retries into
duplicate prints.

  receiver.py                          # settings from RECEIPT_* env vars (see receipts.env.example)
  receiver.py --sink tcp:localhost:9100  # preview in escpresso instead of the serial printer
"""
from __future__ import annotations

import argparse
import json
import logging
import queue
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from config import ReceiptConfig, ReceiverConfig
from otlp import game_ends
from receipt import parse_ended, render
from sinks import open_sink

log = logging.getLogger("receiver")
DEDUPE_SIZE = 50


class Printer:
    """Filters game_end messages and prints them one at a time on a worker thread."""

    def __init__(self, rcfg: ReceiverConfig, cfg: ReceiptConfig):
        self.rcfg, self.cfg = rcfg, cfg
        self.q: queue.Queue = queue.Queue(maxsize=rcfg.queue_size)
        self.seen: OrderedDict[str, None] = OrderedDict()
        self.lock = threading.Lock()

    def start(self) -> None:
        threading.Thread(target=self._worker, daemon=True, name="printer").start()

    def submit(self, msg: dict) -> str:
        """Queue a receipt. Returns what happened: queued, zero-score, stale, duplicate or queue-full."""
        if msg["score"] <= 0:
            return "zero-score"
        age = (datetime.now(timezone.utc) - parse_ended(msg["ended_at"])).total_seconds()
        if age > self.rcfg.max_age_seconds:
            return "stale"
        key = msg["game_id"] or f"{msg['ended_at']}/{msg.get('session_label')}"
        with self.lock:
            if key in self.seen:
                return "duplicate"
            self.seen[key] = None
            while len(self.seen) > DEDUPE_SIZE:
                self.seen.popitem(last=False)
        try:
            self.q.put_nowait(msg)
        except queue.Full:
            return "queue-full"
        return "queued"

    def _worker(self) -> None:
        while True:
            msg = self.q.get()
            self.print_one(msg)

    def print_one(self, msg: dict) -> bool:
        try:
            p, close = open_sink(self.rcfg.sink)
            try:
                render(p, msg, self.cfg)
            finally:
                close()
        except Exception as e:  # printer missing, unplugged, out of paper, bad bytes: never take the receiver down
            log.error("print failed for game %s (%s): %s", str(msg["game_id"])[:8], self.rcfg.sink, e)
            return False
        log.info("printed game %s: %s %s", str(msg["game_id"])[:8], msg.get("initials") or "---", msg["score"])
        return True


def make_server(printer: Printer, host: str, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code: int, body: bytes = b"{}") -> None:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length)
            if not self.path.rstrip("/").endswith("/v1/logs"):
                return self._reply(200)  # we only use logs; accept anything else quietly
            if "json" not in (self.headers.get("Content-Type") or ""):
                log.error("got %s, need encoding = \"json\" in the Alloy exporter", self.headers.get("Content-Type"))
                return self._reply(415)
            try:
                msgs = game_ends(json.loads(body))
            except (ValueError, KeyError, TypeError) as e:
                log.error("bad OTLP payload: %s", e)
                return self._reply(400)
            for m in msgs:
                log.info("game.session.end %s score=%s: %s", str(m["game_id"])[:8], m["score"], printer.submit(m))
            self._reply(200)

        def log_message(self, *args):  # quiet the per-request access log
            pass

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sink", help="tcp:host:port, serial:/dev/..., file:path (default: RECEIPT_SINK)")
    ap.add_argument("--port", type=int, help="listen port (default: RECEIPT_LISTEN_PORT, 9000)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", force=True)

    rcfg = ReceiverConfig.from_env()
    if args.sink:
        rcfg.sink = args.sink
    if args.port:
        rcfg.listen_port = args.port
    printer = Printer(rcfg, ReceiptConfig.from_env())
    printer.start()
    server = make_server(printer, rcfg.listen_host, rcfg.listen_port)
    log.info("listening on %s:%s, printing to %s", rcfg.listen_host, rcfg.listen_port, rcfg.sink)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
