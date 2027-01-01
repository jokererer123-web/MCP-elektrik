"""The single-line diagram (tek hat şeması), consistent with the load schedule.

:func:`single_line_rows` computes the supply device and every branch from the
same :func:`engineering.elec.schedule.compute_circuit` the load schedule uses,
so the diagram cannot drift from the schedule: the two share one computation.
:func:`draw_single_line` draws it - the board, the incoming supply, the main
breaker, the residual current device, the busbar and one branch per circuit
with its breaker, section and current - on the electrical layers.

Layout sizes are paper millimetres times the plot scale, the same declared
drafting basis as the symbols; no standard fixes a diagram's box size.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from engineering.elec.config import DEFAULT_CONFIG, ElecConfig
from engineering.elec.layers import ensure_layers, role_layer
from engineering.elec.schedule import (
    AMPACITY_SINGLE,
    AMPACITY_THREE,
    CONVENTIONAL_TRIPPING_FACTOR,
    breaker_curve,
    compute_circuit,
    conventional_tripping_current,
    correction_factors,
    protective_device,
    voltage_drop_pct,
)

if TYPE_CHECKING:
    from backends.base import AutoCADBackend

__all__ = ["single_line_rows", "draw_single_line"]

#: Paper-millimetre layout, multiplied by the plot scale.
BOARD_W = 70.0
BOARD_H_BASE = 52.0
BRANCH_PITCH = 12.0
BREAKER_W = 12.0
BREAKER_H = 8.0
BRANCH_BREAKER_W = 8.0
BRANCH_BREAKER_H = 6.0
BUSBAR_X = -20.0


def _finite(value, where: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{where}: expected a number, got {value!r}.") from None
    if not math.isfinite(number):
        raise ValueError(f"{where}: must be finite, got {value!r}.")
    return number


def _positive(value, where: str) -> float:
    number = _finite(value, where)
    if number <= 0.0:
        raise ValueError(f"{where}: must be greater than zero, got {number:g}.")
    return number


def _supply_from_current(supply: Mapping[str, Any], *, panel: str, config: ElecConfig) -> dict:
    """Build and check a supply row when the caller knows ``Ib`` directly."""
    ib = _positive(supply.get("ib_a"), "supply.ib_a")
    curve = breaker_curve(supply.get("curve", "C"))
    phase = supply.get("phase", "three")
    if phase not in ("single", "three"):
        raise ValueError("supply.phase must be 'single' or 'three'.")
    method = supply.get("method", "B2")
    if method not in ("B1", "B2", "C"):
        raise ValueError("supply.method must be 'B1', 'B2' or 'C'.")
    kind = supply.get("kind", "socket")
    if kind not in ("lighting", "socket", "motor"):
        raise ValueError("supply.kind must be 'lighting', 'socket' or 'motor'.")
    length = _positive(supply.get("length_m", 10.0), "supply.length_m")
    cos_phi = _finite(supply.get("cos_phi", config.cos_phi), "supply.cos_phi")
    if cos_phi <= 0.0 or cos_phi > 1.0:
        raise ValueError(f"supply.cos_phi must be in (0, 1], got {cos_phi:g}.")
    section = _positive(supply.get("section_mm2", 10.0), "supply.section_mm2")
    table = (AMPACITY_SINGLE if phase == "single" else AMPACITY_THREE).get(method)
    if table is None or section not in table:
        available = ", ".join(str(item) for item in sorted(table or {}))
        raise ValueError(
            f"supply.section_mm2 must be a cited {phase}-phase/{method} section; "
            f"available: {available or 'none'}."
        )
    k1, k2 = correction_factors(
        supply.get("ambient_c", 30.0), supply.get("circuits_in_conduit", 1), config
    )
    iz_table = table[section]
    iz = iz_table * k1 * k2
    in_a = protective_device(ib, curve)
    i2 = conventional_tripping_current(in_a, curve)
    drop_limit = config.drop_limit_motor_pct if kind == "motor" else config.drop_limit_lighting_pct
    drop = voltage_drop_pct(ib, length, section, phase, config, cos_phi)
    notes: list[str] = []
    if not ib <= in_a <= iz:
        notes.append(f"Ib/In/Iz coordination failed: {ib:g} <= {in_a:g} <= {iz:g} A required")
    if i2 > CONVENTIONAL_TRIPPING_FACTOR * iz:
        notes.append("I2 exceeds 1.45 × Iz; choose a smaller device or larger conductor")
    if drop > drop_limit:
        notes.append(f"gerilim düşümü {drop:.2f}% sınırı {drop_limit:g}% aşıyor")
    return {
        "id": f"{panel}-G",
        "name": "Besleme",
        "kind": kind,
        "phase": phase,
        "method": method,
        "cos_phi": cos_phi,
        "length_m": length,
        "ib_a": round(ib, 3),
        "in_a": in_a,
        "i2_a": round(i2, 3),
        "curve": curve,
        "section_mm2": section,
        "iz_table_a": iz_table,
        "k1": k1,
        "k2": k2,
        "iz_a": round(iz, 3),
        "drop_pct": round(drop, 3),
        "drop_limit_pct": drop_limit,
        "ok": not notes,
        "notes": notes,
    }


def single_line_rows(spec: Mapping[str, Any], config: ElecConfig | None = None) -> dict:
    """Validate the spec and compute the supply row and every branch row.

    Refusals name the field: a missing panel, an unknown board, a supply with
    neither a design current nor a power, and a circuit that
    ``compute_circuit`` refuses.
    """
    cfg = config or DEFAULT_CONFIG
    if not isinstance(spec, Mapping):
        raise ValueError(f"single_line: expected an object, got {spec!r}.")
    panel = str(spec.get("panel") or "").strip()
    if not panel:
        raise ValueError("single_line: 'panel' is required (the board's name).")
    board = spec.get("board", "panel_main")
    if board not in ("panel_main", "panel_sub"):
        raise ValueError("single_line: board must be 'panel_main' or 'panel_sub'.")
    supply = spec.get("supply")
    if not isinstance(supply, Mapping):
        raise ValueError("single_line: 'supply' must be an object.")
    if supply.get("ib_a") is None:
        if supply.get("power_w") is None:
            raise ValueError("single_line: supply needs 'power_w' (and phase / cos_phi) or 'ib_a'.")
        supply_row = compute_circuit(
            {
                "id": f"{panel}-G",
                "name": "Besleme",
                "kind": supply.get("kind", "socket"),
                "phase": supply.get("phase", "three"),
                "power_w": supply.get("power_w"),
                "cos_phi": supply.get("cos_phi"),
                "length_m": supply.get("length_m", 10.0),
                "method": supply.get("method", "B2"),
                "curve": supply.get("curve"),
                "min_section_mm2": supply.get("min_section_mm2"),
                "ambient_c": supply.get("ambient_c", 30.0),
                "circuits_in_conduit": supply.get("circuits_in_conduit", 1),
            },
            cfg,
        )
    else:
        supply_row = _supply_from_current(supply, panel=panel, config=cfg)
    circuits = spec.get("circuits") or []
    if not isinstance(circuits, (list, tuple)) or not circuits:
        raise ValueError("single_line: 'circuits' must be a non-empty list.")
    rows = []
    for index, circuit in enumerate(circuits):
        row = compute_circuit(circuit, cfg)
        row["index"] = index
        rows.append(row)
    rcd = spec.get("rcd")
    if rcd is not None and not isinstance(rcd, Mapping):
        raise ValueError("single_line: 'rcd' must be an object when supplied.")
    rcd_ma = cfg.rcd_socket_ma
    if isinstance(rcd, Mapping) and rcd.get("socket_ma") is not None:
        rcd_ma = _positive(rcd.get("socket_ma"), "rcd.socket_ma")
    design_ok = supply_row["ok"] and all(row["ok"] for row in rows)
    return {
        "panel": panel,
        "board": board,
        "supply": supply_row,
        "circuits": rows,
        "rcd_ma": rcd_ma,
        "ok": design_ok,
        # ``consistent`` now includes the design checks, not just the fact that
        # both outputs shared a function. The drawing can still be produced for
        # review, but it is explicitly marked not design-ready.
        "consistent": design_ok,
        "design_ok": design_ok,
        "rows_match_schedule": True,
        "basis": "branch rows are compute_circuit() output - the same rows the load schedule draws",
    }


async def draw_single_line(
    backend: AutoCADBackend,
    spec: Mapping[str, Any],
    *,
    at,
    title: str | None = None,
    config: ElecConfig | None = None,
) -> dict:
    """Draw the single-line diagram and return its handles and rows.

    ``at`` is the board's centre (WCS). The diagram is drawn on the panel,
    circuit-line and text layers from the configuration.
    """
    cfg = config or DEFAULT_CONFIG
    rows = single_line_rows(spec, cfg)
    try:
        ox, oy = float(at[0]), float(at[1])
    except (TypeError, ValueError, IndexError):
        raise ValueError(f"at: expected [x, y], got {at!r}") from None
    if not (math.isfinite(ox) and math.isfinite(oy)):
        raise ValueError(f"at: must be two finite numbers, got {at!r}")
    u = cfg.scale
    count = len(rows["circuits"])
    height = BOARD_H_BASE + BRANCH_PITCH * count

    def p(x_mm: float, y_mm: float) -> tuple[float, float]:
        return (ox + x_mm * u, oy + y_mm * u)

    await ensure_layers(backend, cfg)
    panel_layer = role_layer(cfg, "panel")
    line_layer = role_layer(cfg, "circuit_line")
    text_layer = role_layer(cfg, "text")
    symbol_layer = role_layer(cfg, "symbol")

    async def box(cx: float, cy: float, w: float, h: float, layer: str) -> str:
        x0, y0 = p(cx - w / 2.0, cy - h / 2.0)
        x1, y1 = p(cx + w / 2.0, cy + h / 2.0)
        info = await backend.entity_create_polyline(
            [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], True, layer=layer
        )
        return info.handle

    async def line(x0: float, y0: float, x1: float, y1: float, layer: str) -> str:
        a = p(x0, y0)
        b = p(x1, y1)
        info = await backend.entity_create_line(a[0], a[1], b[0], b[1], layer=layer)
        return info.handle

    async def text(value: str, x: float, y: float, size_mm: float, layer: str) -> str:
        point = p(x, y)
        info = await backend.entity_create_text(
            value, point[0], point[1], size_mm * u, 0.0, layer=layer
        )
        return info.handle

    handles: dict[str, Any] = {"board": [], "branches": []}
    # the board
    handles["board"].append(await box(0.0, 0.0, BOARD_W, height, panel_layer))
    handles["board"].append(await text(rows["panel"], 0.0, height / 2.0 - 8.0, 4.0, text_layer))
    # the incoming supply, the main breaker and the RCD, stacked at the top
    handles["supply_line"] = await line(
        0.0, height / 2.0 + 25.0, 0.0, height / 2.0 - 8.0, line_layer
    )
    handles["main_breaker"] = await box(
        0.0, height / 2.0 - 16.0, BREAKER_W, BREAKER_H, symbol_layer
    )
    handles["main_label"] = await text(
        f"Q1 {rows['supply']['in_a']:g} A", 9.0, height / 2.0 - 17.0, 2.5, text_layer
    )
    handles["rcd"] = await box(0.0, height / 2.0 - 30.0, BREAKER_W, BREAKER_H, symbol_layer)
    handles["rcd_label"] = await text(
        f"Röle {rows['rcd_ma']:g} mA", 9.0, height / 2.0 - 31.0, 2.5, text_layer
    )
    # the busbar
    handles["busbar"] = await line(
        BUSBAR_X, height / 2.0 - 40.0, BUSBAR_X, -height / 2.0 + 6.0, line_layer
    )
    # one branch per circuit, breaker and label from the schedule row
    for index, row in enumerate(rows["circuits"]):
        y = height / 2.0 - 46.0 - index * BRANCH_PITCH
        branch: dict[str, Any] = {"id": row["id"], "y_mm": y}
        branch["breaker"] = await box(BUSBAR_X, y, BRANCH_BREAKER_W, BRANCH_BREAKER_H, symbol_layer)
        branch["line"] = await line(BUSBAR_X + 5.0, y, 25.0, y, line_layer)
        branch["label"] = await text(
            f"{row['id']} {row['curve']}{row['in_a']:g} {row['section_mm2']:g} mm²",
            27.0,
            y - 2.0,
            2.5,
            text_layer,
        )
        handles["branches"].append(branch)

    return {
        # ``ok`` is the design verdict; ``drawn`` separately reports that the
        # review diagram was written even when a limit was violated.
        "ok": rows["ok"],
        "drawn": True,
        "panel": rows["panel"],
        "board": rows["board"],
        "handles": handles,
        "counts": {
            "circuits": count,
            "branches": len(handles["branches"]),
            "breakers": 1 + count,
            "rcd": 1,
        },
        "supply": rows["supply"],
        "circuits": rows["circuits"],
        "rcd_ma": rows["rcd_ma"],
        "consistent": rows["consistent"],
        "design_ok": rows["design_ok"],
        "rows_match_schedule": rows["rows_match_schedule"],
        "basis": rows["basis"],
        "insert": [ox, oy],
        "board_size_mm": [BOARD_W, height],
        "layers": {"panel": panel_layer, "line": line_layer, "text": text_layer},
        "backend": backend.name,
    }
