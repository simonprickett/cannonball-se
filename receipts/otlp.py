"""Turn an OTLP/JSON logs export into game_end messages (the dict receipt.render() takes)."""
from __future__ import annotations

from datetime import datetime, timezone


def _value(v: dict):
    """One OTLP AnyValue. int64 arrives as a JSON string in the proto3 JSON mapping."""
    if "stringValue" in v:
        return v["stringValue"]
    if "intValue" in v:
        return int(v["intValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    if "boolValue" in v:
        return bool(v["boolValue"])
    return None


def flatten(attrs: list[dict] | None) -> dict:
    return {a["key"]: _value(a.get("value", {})) for a in attrs or [] if "key" in a}


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def game_ends(payload: dict) -> list[dict]:
    """Every `game.session.end` record in the export, as a game_end message. Other events are ignored."""
    out = []
    for rl in payload.get("resourceLogs", []):
        host = flatten(rl.get("resource", {}).get("attributes")).get("host.name")
        for sl in rl.get("scopeLogs", []):
            for rec in sl.get("logRecords", []):
                a = flatten(rec.get("attributes"))
                if a.get("event") != "game.session.end":
                    continue
                if a.get("final_score") is None or a.get("final_stage") is None:
                    continue  # not a record we can print
                end_ms = a.get("end_epoch_ms")
                if end_ms is None and rec.get("timeUnixNano"):
                    end_ms = int(rec["timeUnixNano"]) // 1_000_000
                if end_ms is None:
                    end_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
                out.append({
                    "game_id": rec.get("traceId") or a.get("trace_id") or "",
                    "host": host,
                    "initials": a.get("player_initials"),
                    "session_label": a.get("session_label"),
                    "score": int(a["final_score"]),
                    "stage": int(a["final_stage"]),
                    "completion_status": a.get("completion_status"),
                    "ended_at": _iso(int(end_ms)),
                })
    return out
