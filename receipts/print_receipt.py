#!/usr/bin/env python3
"""Render a game_end fixture to a sink.

  print_receipt.py fixtures/high_score.json --sink tcp://localhost:9100   # escpresso
  print_receipt.py fixtures/high_score.json --sink file:out/high.raw      # raw ESC/POS bytes
  print_receipt.py fixtures/high_score.json --sink serial:/dev/serial0    # the Pi's printer
"""
import argparse
import json
import logging
from pathlib import Path

from config import ReceiptConfig
from receipt import render
from sinks import open_sink


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("fixture", type=Path)
    ap.add_argument("--sink", default="tcp://localhost:9100")
    ap.add_argument("--qr", action=argparse.BooleanOptionalAction, default=None,
                    help="force the QR on/off (default: RECEIPT_QR_ENABLED)")
    ap.add_argument("--logo", help="logo image path (default: RECEIPT_LOGO_PATH)")
    ap.add_argument("--base-url", help="dashboard base URL (default: RECEIPT_DASHBOARD_BASE_URL)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    cfg = ReceiptConfig.from_env()
    if args.qr is not None:
        cfg.qr_enabled = args.qr
    if args.logo:
        cfg.logo_path = args.logo
    if args.base_url:
        cfg.dashboard_base_url = args.base_url.rstrip("/")

    msg = json.loads(args.fixture.read_text())
    try:
        p, close = open_sink(args.sink)
    except ValueError as e:
        ap.error(str(e))
    try:
        render(p, msg, cfg)
        if args.sink.startswith("file:"):
            print(f"wrote {len(p.output)} bytes to {args.sink.partition(':')[2]}")
    finally:
        close()


if __name__ == "__main__":
    main()
