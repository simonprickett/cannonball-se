"""Open a printer for a sink spec: tcp:host:port (escpresso emulator), serial:/dev/..., or file:path (raw bytes)."""
from __future__ import annotations

from pathlib import Path

from escpos.printer import Dummy, Network, Serial


def open_sink(spec: str):
    """Return (printer, close). Call close() when done; for file sinks that is what writes the bytes.

    Raises (OSError, serial.SerialException, ValueError) if the sink can't be opened, e.g. the serial port is
    missing. Callers decide what that means; the receiver logs it and drops the receipt.
    """
    kind, _, target = spec.partition(":")
    if kind == "file":
        p = Dummy()

        def close() -> None:
            out = Path(target)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(p.output)

        return p, close
    if kind == "tcp":
        host, _, port = target.lstrip("/").partition(":")
        p = Network(host, int(port or 9100))
        return p, p.close
    if kind == "serial":
        # The printer is wired Pi TX -> printer RX only, so no DSR/DTR handshake.
        p = Serial(target, baudrate=9600, dsrdtr=False)
        return p, p.close
    raise ValueError("sink must be tcp://host:port, file:path or serial:/dev/...")
