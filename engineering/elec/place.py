"""Place switches, sockets and luminaires on a plan, by room and door.

The electrical counterpart of ``engineering.arch.spec``: a plan goes in, a set
of placed symbols comes out. The plan can be typed (rooms with their polygon
and doors) or read off the current drawing through the same engine
``drawing_understand`` uses (``engineering.understand``), so a plan somebody
else drew can still be electrified.

Rules implemented, each one stated in the result:

* **A switch beside every door, opposite the swing.** The door's ``at`` is its
  hinge point on the wall and ``swing_deg`` the direction the leaf opens toward;
  the switch sits ``switch_door_offset_mm`` from the frame on the side the leaf
  swings away from, and a socket sits ``socket_switch_gap_mm`` further along
  the same wall.
* **Sockets along the walls** at ``socket_wall_spacing_mm``.
* **A ceiling luminaire at each room's centroid**, measured off the polygon.
* **Bathroom zones.** Zone 1 is the bath / shower-tray footprint and zone 2 a
  ``bathroom_zone2_band_mm`` band around it (HD 60364-7-701). A mains socket
  inside ``bathroom_socket_exclusion_mm`` of zone 1 is omitted, and a mains
  switch inside the zone-2 band is omitted; each omission names its distance.

Heights (``switch_height_mm``, ``socket_height_mm``) are drafting choices and
are reported, not drawn: a plan symbol carries no height.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from engineering.elec.catalogue import insert_symbol
from engineering.elec.config import DEFAULT_CONFIG, ElecConfig, length_to_drawing, length_to_mm
from engineering.elec.symbols import FAMILIES

if TYPE_CHECKING:
    from backends.base import AutoCADBackend

__all__ = ["place_symbols", "read_plan", "plan_summary"]

#: Tag prefixes per family, Turkish practice: anahtar, priz, armatür, buat,
#: dağıtım, zayıf akım.
_TAG_PREFIX: dict[str, str] = {
    "switch": "A",
    "socket": "P",
    "luminaire": "L",
    "box": "B",
    "panel": "D",
    "low_current": "Z",
}

#: Room names that make a room a bathroom (Turkish and English).
_BATHROOM_WORDS = ("banyo", "bath", "wc", "toilet", "tuvalet", "duş", "dus", "shower")


def _finite(value, where: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{where}: expected a number, got {value!r}.") from None
    if not math.isfinite(number):
        raise ValueError(f"{where}: must be finite, got {value!r}.")
    return number


def _point(value, where: str) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{where}: expected [x, y], got {value!r}.")
    return (_finite(value[0], f"{where}[0]"), _finite(value[1], f"{where}[1]"))


def _unit(deg: float) -> tuple[float, float]:
    rad = math.radians(deg)
    return (math.cos(rad), math.sin(rad))


def _centroid(polygon: list[tuple[float, float]]) -> tuple[float, float]:
    """Area-weighted centroid of a simple polygon; the average if degenerate."""
    area = 0.0
    cx = 0.0
    cy = 0.0
    for (x0, y0), (x1, y1) in zip(polygon, polygon[1:] + polygon[:1], strict=True):
        cross = x0 * y1 - x1 * y0
        area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(area) < 1e-9:
        xs = [p[0] for p in polygon]
        ys = [p[1] for p in polygon]
        return (sum(xs) / len(xs), sum(ys) / len(ys))
    return (cx / (3.0 * area), cy / (3.0 * area))


def _point_rect_distance(px: float, py: float, rect: tuple[float, float, float, float]) -> float:
    """Distance from a point to an axis-aligned rect (cx, cy, w, d); 0 inside."""
    cx, cy, w, d = rect
    dx = max(abs(px - cx) - w / 2.0, 0.0)
    dy = max(abs(py - cy) - d / 2.0, 0.0)
    return math.hypot(dx, dy)


def _room_kind(name: str) -> str:
    folded = name.replace("İ", "i").lower()
    return "bathroom" if any(word in folded for word in _BATHROOM_WORDS) else "room"


_ROOM_KINDS = {"room", "bathroom"}
_BATHROOM_KIND_ALIASES = {"bath", "wc", "toilet"}


def _normalize_room(room: Mapping[str, Any], index: int) -> dict:
    """Validate one room and return a copy with parsed points and doors.

    Refuses a room with fewer than three polygon points, a non-finite
    coordinate, a door without ``at`` / ``swing_deg``, or a bathroom whose
    ``bath`` is malformed - all before any write.
    """
    where = f"rooms[{index}]"
    if not isinstance(room, Mapping):
        raise ValueError(f"{where}: expected an object, got {room!r}.")
    polygon = room.get("polygon")
    if not isinstance(polygon, (list, tuple)) or len(polygon) < 3:
        raise ValueError(f"{where}.polygon: at least three [x, y] points are required.")
    points = [_point(p, f"{where}.polygon[{n}]") for n, p in enumerate(polygon)]
    doors = room.get("doors") or []
    if not isinstance(doors, list):
        raise ValueError(f"{where}.doors: expected a list, got {doors!r}.")
    parsed_doors = []
    for d_index, door in enumerate(doors):
        d_where = f"{where}.doors[{d_index}]"
        if not isinstance(door, Mapping):
            raise ValueError(f"{d_where}: expected an object, got {door!r}.")
        at = _point(door.get("at"), f"{d_where}.at")
        swing = _finite(door.get("swing_deg"), f"{d_where}.swing_deg")
        parsed_doors.append({"at": at, "swing_deg": swing, "width": door.get("width")})
    bath = room.get("bath")
    parsed_bath = None
    if bath is not None:
        b_where = f"{where}.bath"
        if not isinstance(bath, Mapping):
            raise ValueError(f"{b_where}: expected an object, got {bath!r}.")
        at = _point(bath.get("at"), f"{b_where}.at")
        w = _finite(bath.get("w"), f"{b_where}.w")
        d = _finite(bath.get("d"), f"{b_where}.d")
        if w <= 0 or d <= 0:
            raise ValueError(f"{b_where}: 'w' and 'd' must be greater than zero.")
        parsed_bath = {"at": at, "w": w, "d": d}
    name = str(room.get("name") or f"Oda{index + 1}")
    supplied_kind = room.get("kind")
    if supplied_kind is None:
        kind = _room_kind(name)
    else:
        if not isinstance(supplied_kind, str):
            raise ValueError(f"{where}.kind must be 'room' or 'bathroom', got {supplied_kind!r}.")
        normalized_kind = supplied_kind.strip().lower()
        if normalized_kind in _BATHROOM_KIND_ALIASES:
            normalized_kind = "bathroom"
        if normalized_kind not in _ROOM_KINDS:
            raise ValueError(f"{where}.kind must be 'room' or 'bathroom', got {supplied_kind!r}.")
        kind = normalized_kind
    return {
        "name": name,
        "kind": kind,
        "polygon": points,
        "doors": parsed_doors,
        "bath": parsed_bath,
    }


def plan_summary(plan: Mapping[str, Any]) -> dict:
    """The counts a caller gets before anything is drawn, and the validation."""
    rooms = plan.get("rooms") or []
    if not isinstance(rooms, list) or not rooms:
        raise ValueError("elec place: 'rooms' must be a non-empty list.")
    doors = 0
    for index, room in enumerate(rooms):
        normalized = _normalize_room(room, index)
        doors += len(normalized["doors"])
    return {"rooms": len(rooms), "doors": doors}


async def read_plan(backend: AutoCADBackend) -> dict:
    """Read the current drawing through ``drawing_understand``'s engine.

    Rooms come back with their measured polygon and centroid; doors are not
    detected by the reader, so a read plan carries none and the placement puts
    luminaires and wall sockets only. The result says so in ``source`` and
    ``doors_detected: 0``.
    """
    from engineering.understand.describe import describe
    from engineering.understand.snapshot import take_snapshot

    snap = await take_snapshot(backend, None)
    report = await asyncio.to_thread(describe, snap)
    rooms: list[dict] = []
    for row in report.get("rooms") or []:
        face = row.get("face") or {}
        polygon = face.get("polygon")
        if not polygon or len(polygon) < 3:
            continue
        name = row.get("name") or row.get("text") or "Oda"
        rooms.append(
            {
                "name": str(name),
                "kind": _room_kind(str(name)),
                "polygon": [[float(p[0]), float(p[1])] for p in polygon],
                "doors": [],
            }
        )
    return {
        "rooms": rooms,
        "source": "drawing_understand",
        "doors_detected": 0,
        "warnings": list(report.get("warnings") or []),
    }


def _wall_runs(
    polygon: list[tuple[float, float]],
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    return list(zip(polygon, polygon[1:] + polygon[:1], strict=True))


def _nearest_wall(
    polygon: list[tuple[float, float]], at: tuple[float, float]
) -> tuple[float, float, float, float, float, float, float]:
    """Return the nearest wall's endpoints, unit direction and angle."""
    best = None
    for (x0, y0), (x1, y1) in _wall_runs(polygon):
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if length < 1e-9:
            continue
        ux, uy = dx / length, dy / length
        t = max(0.0, min(length, (at[0] - x0) * ux + (at[1] - y0) * uy))
        distance = math.hypot(at[0] - (x0 + ux * t), at[1] - (y0 + uy * t))
        if best is None or distance < best[0]:
            best = (distance, x0, y0, x1, y1, ux, uy)
    if best is None:
        raise ValueError("elec place: a room polygon has no usable wall segment.")
    _distance, x0, y0, x1, y1, ux, uy = best
    return x0, y0, x1, y1, ux, uy, math.degrees(math.atan2(uy, ux))


def _wall_direction(
    polygon: list[tuple[float, float]], at: tuple[float, float]
) -> tuple[float, float, float]:
    """The unit direction and angle of the wall nearest ``at``."""
    _x0, _y0, _x1, _y1, ux, uy, angle = _nearest_wall(polygon, at)
    return ux, uy, angle


def _point_on_segment(
    point: tuple[float, float],
    start: tuple[float, float],
    end: tuple[float, float],
    tolerance: float = 1e-6,
) -> bool:
    """Whether ``point`` lies on the finite wall segment, not its extension."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    if length <= tolerance:
        return False
    t = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / (length * length)
    if t < -tolerance or t > 1.0 + tolerance:
        return False
    projected = (start[0] + t * dx, start[1] + t * dy)
    return math.dist(point, projected) <= tolerance


def _point_in_polygon(point: tuple[float, float], polygon: list[tuple[float, float]]) -> bool:
    """Ray-casting test with boundary points counted as inside."""
    x, y = point
    inside = False
    for start, end in _wall_runs(polygon):
        if _point_on_segment(point, start, end):
            return True
        x0, y0 = start
        x1, y1 = end
        if (y0 > y) != (y1 > y):
            crossing_x = (x1 - x0) * (y - y0) / (y1 - y0) + x0
            if x < crossing_x:
                inside = not inside
    return inside


def _polygon_distance(point: tuple[float, float], polygon: list[tuple[float, float]]) -> float:
    """Distance to the room boundary, used when a door offset is refused."""
    distances = []
    for start, end in _wall_runs(polygon):
        dx, dy = end[0] - start[0], end[1] - start[1]
        length2 = dx * dx + dy * dy
        if length2 <= 1e-18:
            distances.append(math.dist(point, start))
            continue
        t = max(0.0, min(1.0, ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length2))
        distances.append(math.dist(point, (start[0] + t * dx, start[1] + t * dy)))
    return min(distances, default=0.0)


def _socket_points(
    polygon: list[tuple[float, float]], spacing: float
) -> list[tuple[float, float, float]]:
    """Points along the walls at ``spacing``, with the wall angle (degrees)."""
    points: list[tuple[float, float, float]] = []
    if not math.isfinite(spacing) or spacing <= 0.0:
        raise ValueError(f"socket spacing must be finite and positive, got {spacing!r}.")
    for (x0, y0), (x1, y1) in _wall_runs(polygon):
        length = math.hypot(x1 - x0, y1 - y0)
        if length <= 1e-9:
            continue
        angle = math.degrees(math.atan2(y1 - y0, x1 - x0))
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        # A short wall still gets one socket at its midpoint. Skipping walls
        # shorter than the spacing silently leaves whole rooms unprotected.
        t = min(spacing / 2.0, length / 2.0)
        while t < length:
            points.append((x0 + ux * t, y0 + uy * t, angle))
            t += spacing
    return points


async def place_symbols(
    backend: AutoCADBackend,
    plan: Mapping[str, Any] | None = None,
    *,
    read_from_drawing: bool = False,
    config: ElecConfig | None = None,
    luminaire: str = "luminaire_ceiling",
) -> dict:
    """Place the plan's switches, sockets and luminaires, room by room.

    Returns ``{"placed": [...], "omitted": [...>, "counts": {...},
    "plan": {...}, "layers_created": {...}, "backend": name}``. Every placed
    row carries the inserted handle, the symbol, its tag, its room and the rule
    that put it there; every omitted row carries the reason and the distance
    that caused it.
    """
    cfg = config or DEFAULT_CONFIG
    if plan is None:
        if not read_from_drawing:
            raise ValueError(
                "elec place: pass a plan (rooms with polygons and doors) or "
                "read_from_drawing=True to read the current drawing."
            )
        plan = await read_plan(backend)
    else:
        plan = {"rooms": list(plan.get("rooms") or []), "source": "typed"}
    summary = plan_summary(plan)
    normalized = [_normalize_room(room, index) for index, room in enumerate(plan["rooms"])]

    counters: dict[str, int] = {family: 0 for family in FAMILIES}
    placed: list[dict] = []
    omitted: list[dict] = []

    def _next_tag(family: str) -> str:
        counters[family] += 1
        return f"{_TAG_PREFIX[family]}{counters[family]}"

    async def _place(
        symbol: str,
        x: float,
        y: float,
        rotation: float,
        room: str,
        rule: str,
        family: str,
    ) -> None:
        tag = _next_tag(family)
        result = await insert_symbol(
            backend, symbol, at=(x, y), rotation=rotation, tag=tag, config=cfg
        )
        placed.append(
            {
                "symbol": symbol,
                "tag": tag,
                "room": room,
                "rule": rule,
                "at": [x, y],
                "rotation": rotation,
                "handle": result["handle"],
                "layer": result["layer"],
            }
        )

    warnings: list[str] = []

    def _omit(
        symbol: str | None,
        room: str,
        reason: str,
        at: tuple[float, float] | None,
        distance: float | None = None,
    ) -> None:
        omitted.append(
            {
                "symbol": symbol,
                "room": room,
                "reason": reason,
                "distance_mm": (
                    round(length_to_mm(cfg, distance), 1) if distance is not None else None
                ),
                "at": list(at) if at is not None else None,
            }
        )

    zone2_band = length_to_drawing(cfg, cfg.bathroom_zone2_band_mm)
    socket_exclusion = length_to_drawing(cfg, cfg.bathroom_socket_exclusion_mm)
    wall_spacing = length_to_drawing(cfg, cfg.socket_wall_spacing_mm)
    switch_offset_mm = cfg.switch_door_offset_mm
    socket_gap_mm = cfg.socket_switch_gap_mm

    for room in normalized:
        name = room["name"]
        polygon = room["polygon"]
        kind = room["kind"]
        bath = room["bath"]
        if kind == "bathroom" and bath is None:
            # Without the bath/shower footprint there is no defensible zone
            # test. Do not silently place mains devices in an unclassified room.
            warnings.append(f"{name}: bathroom bath geometry is missing; devices omitted")
            _omit(None, name, "bathroom_zone_geometry_missing", None)
            continue
        zone1: tuple[float, float, float, float] | None = None
        if kind == "bathroom" and bath is not None:
            bx, by = bath["at"]
            zone1 = (bx, by, bath["w"], bath["d"])

        # -- luminaire at the measured centroid --------------------------------
        cx, cy = _centroid(polygon)
        if zone1 is not None:
            distance = _point_rect_distance(cx, cy, zone1)
            if distance < zone2_band:
                _omit(
                    luminaire,
                    name,
                    "bathroom_zone2_luminaire_needs_ipx4",
                    (cx, cy),
                    distance,
                )
            else:
                await _place(luminaire, cx, cy, 0.0, name, "room_centroid", "luminaire")
        else:
            await _place(luminaire, cx, cy, 0.0, name, "room_centroid", "luminaire")

        # -- a switch and a socket at every door, opposite the swing -----------
        for door in room.get("doors") or []:
            hx, hy = door["at"]
            swing = door["swing_deg"]
            x0, y0, x1, y1, wx, wy, wall_angle = _nearest_wall(polygon, (hx, hy))
            # The component of the swing along the wall picks the side opposite
            # the leaf. A candidate beyond the finite wall is omitted rather
            # than drawn outside the room or on another wall's extension.
            swing_ux, swing_uy = _unit(swing)
            sign = -1.0 if (swing_ux * wx + swing_uy * wy) >= 0.0 else 1.0
            switch_offset = sign * length_to_drawing(cfg, switch_offset_mm)
            socket_offset = sign * length_to_drawing(cfg, switch_offset_mm + socket_gap_mm)
            candidates = (
                (
                    "switch_single",
                    hx + wx * switch_offset,
                    hy + wy * switch_offset,
                    "door_switch",
                    "switch",
                    "door_switch_outside_room",
                ),
                (
                    "socket_grounded",
                    hx + wx * socket_offset,
                    hy + wy * socket_offset,
                    "door_socket",
                    "socket",
                    "door_socket_outside_room",
                ),
            )
            for symbol, x, y, rule, family, outside_reason in candidates:
                point = (x, y)
                if not _point_on_segment(point, (x0, y0), (x1, y1)) or not _point_in_polygon(
                    point, polygon
                ):
                    _omit(symbol, name, outside_reason, point, _polygon_distance(point, polygon))
                    continue
                if zone1 is not None:
                    distance = _point_rect_distance(x, y, zone1)
                    if family == "switch" and distance < zone2_band:
                        _omit(symbol, name, "bathroom_zone2_switch", point, distance)
                        continue
                    if family == "socket" and distance < socket_exclusion:
                        _omit(symbol, name, "bathroom_socket_exclusion", point, distance)
                        continue
                await _place(symbol, x, y, wall_angle, name, rule, family)

        # -- sockets along the walls ------------------------------------------
        for x, y, angle in _socket_points(polygon, wall_spacing):
            point = (x, y)
            if zone1 is not None:
                distance = _point_rect_distance(x, y, zone1)
                if distance < socket_exclusion:
                    _omit("socket_grounded", name, "bathroom_socket_exclusion", point, distance)
                    continue
            await _place("socket_grounded", x, y, angle, name, "wall_socket", "socket")

    layers_created = await _layers_created(backend, cfg)
    return {
        "ok": True,
        "placed": placed,
        "omitted": omitted,
        "counts": {
            "placed": len(placed),
            "omitted": len(omitted),
            "by_family": {k: v for k, v in counters.items() if v},
            "rooms": summary["rooms"],
            "doors": summary["doors"],
        },
        "plan": {"source": plan.get("source", "typed"), "rooms": summary["rooms"]},
        "warnings": warnings,
        "heights": {
            # Legacy keys stay in millimetres; the drawing-unit values and the
            # unit itself are explicit for metre-modelled drawings.
            "switch_mm": cfg.switch_height_mm,
            "socket_mm": cfg.socket_height_mm,
            "switch_height": length_to_drawing(cfg, cfg.switch_height_mm),
            "socket_height": length_to_drawing(cfg, cfg.socket_height_mm),
            "units": cfg.units,
            "basis": "drafting choice - not a standards value",
        },
        "layers_created": layers_created,
        "backend": backend.name,
    }


async def _layers_created(backend: AutoCADBackend, cfg: ElecConfig) -> dict[str, bool]:
    from engineering.elec.layers import ensure_layers

    return await ensure_layers(backend, cfg)
