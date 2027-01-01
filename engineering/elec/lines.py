"""Draw electrical lines: control, final circuit and extra-low-current.

Three kinds, three layers, from the configuration - a control line (switch to
luminaire), a final circuit line (board to device) and an extra-low-current
line (telephone, data, TV, camera, fire alarm). Each is one LWPOLYLINE, so a
takeoff can measure it and the layer tells the discipline apart.

``auto`` routes orthogonally and picks the shorter of the two L shapes;
``direct`` is a straight segment; a list of waypoints is drawn through in
order. Every line carries an ``ACADMCP_ELEC`` payload naming its kind, id and
endpoints, so a reader without this package still sees what the line is.

Endpoints are ``{x, y}`` or ``{handle}``; a handle is read through the backend
and its insertion / center / start point is used, so a line can start at a
symbol that was just placed.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from engineering.elec.config import DEFAULT_CONFIG, ElecConfig, length_to_mm
from engineering.elec.layers import ensure_layers, role_layer
from engineering.elec.xdata import encode_payload, line_payload, write_payload

if TYPE_CHECKING:
    from backends.base import AutoCADBackend

__all__ = ["LINE_KINDS", "draw_line", "route_points"]

LINE_KINDS: tuple[str, ...] = ("control", "circuit", "low_current")

#: kind -> layer role, and the label prefix a circuit id starts from.
KIND_ROLE: dict[str, str] = {
    "control": "control_line",
    "circuit": "circuit_line",
    "low_current": "low_current_line",
}
KIND_LABEL: dict[str, str] = {"control": "K", "circuit": "D", "low_current": "Z"}


def _finite(value, where: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{where}: expected a number, got {value!r}.") from None
    if not math.isfinite(number):
        raise ValueError(f"{where}: must be finite, got {value!r}.")
    return number


def route_points(
    start: tuple[float, float],
    end: tuple[float, float],
    mode: str = "auto",
    waypoints: list[list[float]] | None = None,
) -> list[tuple[float, float]]:
    """The polyline vertices for a line from ``start`` to ``end``.

    ``auto`` picks the shorter orthogonal L; ``direct`` is one segment; a
    waypoint list is drawn through in order. Consecutive duplicate vertices
    are dropped, so a waypoint on the straight run does not make a zero-length
    segment.
    """
    if mode not in ("auto", "direct", "waypoints"):
        raise ValueError(
            f"elec line: route must be 'auto', 'direct' or a waypoint list, got {mode!r}."
        )
    if mode == "waypoints" and waypoints is None:
        raise ValueError("elec line: waypoints must be a non-empty list of [x, y].")
    if waypoints is not None:
        if not isinstance(waypoints, (list, tuple)) or not waypoints:
            raise ValueError("elec line: waypoints must be a non-empty list of [x, y].")
        points = [start]
        for index, point in enumerate(waypoints):
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                raise ValueError(f"elec line: waypoints[{index}] must be [x, y], got {point!r}.")
            points.append(
                (
                    _finite(point[0], f"waypoints[{index}][0]"),
                    _finite(point[1], f"waypoints[{index}][1]"),
                )
            )
        points.append(end)
    elif mode == "direct" or start == end:
        points = [start, end]
    else:
        # Both L routes have the same total (|dx| + |dy|), so the choice is
        # which axis runs first: the longer axis first, a tie horizontal.
        horizontal_first = [start, (end[0], start[1]), end]
        vertical_first = [start, (start[0], end[1]), end]
        points = (
            horizontal_first if abs(end[0] - start[0]) >= abs(end[1] - start[1]) else vertical_first
        )

    cleaned: list[tuple[float, float]] = []
    for point in points:
        if not cleaned or math.hypot(point[0] - cleaned[-1][0], point[1] - cleaned[-1][1]) > 1e-9:
            cleaned.append(point)
    if len(cleaned) < 2:
        raise ValueError("elec line: a line needs two distinct endpoints.")
    return cleaned


async def _endpoint(
    backend: AutoCADBackend, endpoint: Mapping[str, Any], where: str
) -> tuple[float, float]:
    if not isinstance(endpoint, Mapping):
        raise ValueError(f"elec line: {where} must be an object, got {endpoint!r}.")
    if "x" in endpoint and "y" in endpoint:
        return (
            _finite(endpoint["x"], f"{where}.x"),
            _finite(endpoint["y"], f"{where}.y"),
        )
    handle = endpoint.get("handle")
    if not handle:
        raise ValueError(f"elec line: {where} needs 'x' and 'y' or a 'handle'.")
    from engineering.errors import EntityNotFoundError

    try:
        info = await backend.entity_get(handle)
    except EntityNotFoundError as exc:
        raise ValueError(f"elec line: {where} handle {handle!r} is not in the drawing.") from exc
    props = info.properties or {}
    for key in ("insertion", "insert", "center", "start"):
        point = props.get(key)
        if isinstance(point, (list, tuple)) and len(point) >= 2:
            return (_finite(point[0], f"{where}.{key}[0]"), _finite(point[1], f"{where}.{key}[1]"))
    raise ValueError(f"elec line: {where} handle {handle!r} has no readable point.")


async def draw_line(
    backend: AutoCADBackend,
    from_: Mapping[str, Any],
    to: Mapping[str, Any],
    kind: str = "circuit",
    *,
    route: str | list = "auto",
    label: str | None = None,
    config: ElecConfig | None = None,
) -> dict:
    """Draw one electrical line on its kind's layer, with its XDATA payload.

    Refusals - an unknown kind, a bad route, a non-finite endpoint, an
    unreadable handle - fire before any write.
    """
    cfg = config or DEFAULT_CONFIG
    if kind not in LINE_KINDS:
        raise ValueError(f"elec line: kind must be one of {', '.join(LINE_KINDS)}, got {kind!r}.")
    waypoints = None
    if isinstance(route, str):
        mode = route
    elif isinstance(route, (list, tuple)):
        mode = "waypoints"
        waypoints = route
    else:
        raise ValueError(
            f"elec line: route must be 'auto', 'direct' or a waypoint list, got {route!r}."
        )

    start = await _endpoint(backend, from_, "from_")
    end = await _endpoint(backend, to, "to")
    points = route_points(start, end, mode, waypoints)

    layer = role_layer(cfg, KIND_ROLE[kind])
    await ensure_layers(backend, cfg)
    length_drawing = sum(
        math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:], strict=False)
    )
    length_mm = length_to_mm(cfg, length_drawing)
    payload = line_payload(kind, label or "", points)
    info = await backend.entity_create_polyline(
        [[x, y] for x, y in points],
        False,
        layer=layer,
        xdata={"ACADMCP_ELEC": encode_payload(payload)},
    )
    await write_payload(backend, info.handle, payload)

    label_handle = None
    if label:
        # the label sits on the longest segment's midpoint, on the text layer
        longest = max(
            zip(points, points[1:], strict=False),
            key=lambda pair: math.hypot(pair[1][0] - pair[0][0], pair[1][1] - pair[0][1]),
        )
        mid = ((longest[0][0] + longest[1][0]) / 2.0, (longest[0][1] + longest[1][1]) / 2.0)
        text = await backend.entity_create_text(
            str(label),
            mid[0],
            mid[1],
            cfg.tag_height_mm * cfg.scale,
            0.0,
            layer=role_layer(cfg, "text"),
        )
        label_handle = text.handle

    return {
        "ok": True,
        "handle": info.handle,
        "kind": kind,
        "layer": layer,
        "route": mode if mode != "waypoints" else "waypoints",
        "points": [[x, y] for x, y in points],
        "length_mm": round(length_mm, 3),
        "length": round(length_drawing, 6),
        "units": cfg.units,
        "label": label,
        "label_handle": label_handle,
        "xdata_app": "ACADMCP_ELEC",
        "backend": backend.name,
    }
