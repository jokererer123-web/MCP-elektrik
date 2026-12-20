"""``ACADMCP_ELEC`` XDATA payloads.

Same scheme as ``engineering.pid.xdata``: a JSON payload stored as
``["json", chunk, ...]`` under a registered APPID, because an XDATA string is
capped at 255 characters. Every electrical line carries one, so a reader
without this package still sees the kind, the id and the endpoints.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from engineering.validation import SpecError

if TYPE_CHECKING:
    from backends.base import AutoCADBackend

APP_NAME = "ACADMCP_ELEC"
MARKER = "json"
CHUNK = 255
PAYLOAD_VERSION = 1


def encode_payload(payload: dict) -> list[str]:
    """The XDATA string list for ``payload``; refused before anything is written."""
    if not isinstance(payload, dict):
        raise SpecError(
            f"{APP_NAME} payload: must be an object, got {type(payload).__name__}; "
            "anything else is written and never read back"
        )
    try:
        text = json.dumps(
            payload, separators=(",", ":"), sort_keys=True, ensure_ascii=True, allow_nan=False
        )
    except ValueError as exc:
        raise SpecError(f"{APP_NAME} payload: {exc}") from exc
    return [MARKER] + [text[i : i + CHUNK] for i in range(0, len(text), CHUNK)]


def decode_payload(values: list) -> dict | None:
    if not values or values[0] != MARKER:
        return None
    parts = [v for v in values[1:] if isinstance(v, str)]
    try:
        decoded = json.loads("".join(parts))
    except json.JSONDecodeError:
        return None
    return decoded if isinstance(decoded, dict) else None


async def write_payload(backend: AutoCADBackend, handle: str, payload: dict) -> dict:
    return await backend.entity_set_xdata(handle, APP_NAME, encode_payload(payload))


async def read_payload(backend: AutoCADBackend, handle: str) -> dict | None:
    result = await backend.entity_get_xdata(handle, APP_NAME)
    return decode_payload(result.get("xdata", {}).get(APP_NAME, []))


def line_payload(kind: str, line_id: str, points: list[list[float]]) -> dict:
    return {
        "v": PAYLOAD_VERSION,
        "kind": "line",
        "line_kind": kind,
        "id": line_id,
        "points": [[float(x), float(y)] for x, y in points],
    }
