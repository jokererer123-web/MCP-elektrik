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
from typing import TYPE_CHECKING, Any, Mapping

from engineering.elec.config import DEFAULT_CONFIG, ElecConfig
from engineering.elec.layers import ensure_layers, role_layer
from engineering.elec.schedule import compute_circuit, design_current, protective_device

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
            raise ValueError(
                "single_line: supply needs 'power_w' (and phase / cos_phi) or 'ib_a'."
            )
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
                "ambient_c": supply.get("ambient_c", 30.0),
                "circuits_in_conduit": supply.get("circuits_in_conduit", 1),
            },
            cfg,
        )
    else:
        ib = _finite(supply.get("ib_a"), "supply.ib_a")
        curve = str(supply.get("curve", "C"))
        supply_row = {
            "id": f"{panel}-G",
            "ib_a": round(ib, 3),
            "in_a": protective_device(ib, curve),
            "curve": curve,
            "section_mm2": _finite(supply.get("section_mm2", 10.0), "supply.section_mm2"),
            "ok": True,
        }
    circuits = spec.get("circuits") or []
    if not isinstance(circuits, (list, tuple)) or not circuits:
        raise ValueError("single_line: 'circuits' must be a non-empty list.")
    rows = []
    for index, circuit in enumerate(circuits):
        row = compute_circuit(circuit, cfg)
        row["index"] = index
        rows.append(row)
    rcd = spec.get("rcd")
    rcd_ma = cfg.rcd_socket_ma
    if isinstance(rcd, Mapping) and rcd.get("socket_ma") is not None:
        rcd_ma = _finite(rcd.get("socket_ma"), "rcd.socket_ma")
    return {
        "panel": panel,
        "board": board,
        "supply": supply_row,
        "circuits": rows,
        "rcd_ma": rcd_ma,
        "consistent": True,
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
    handles["board"].append(
        await text(rows["panel"], 0.0, height / 2.0 - 8.0, 4.0, text_layer)
    )
    # the incoming supply, the main breaker and the RCD, stacked at the top
    handles["supply_line"] = await line(0.0, height / 2.0 + 25.0, 0.0, height / 2.0 - 8.0, line_layer)
    handles["main_breaker"] = await box(0.0, height / 2.0 - 16.0, BREAKER_W, BREAKER_H, symbol_layer)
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
        "ok": True,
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
        "basis": rows["basis"],
        "insert": [ox, oy],
        "board_size_mm": [BOARD_W, height],
        "layers": {"panel": panel_layer, "line": line_layer, "text": text_layer},
        "backend": backend.name,
    }
