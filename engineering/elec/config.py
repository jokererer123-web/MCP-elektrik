"""The one configuration file for the ``elec`` package.

Every knob the electrical package has - the plot scale, the layer names, the
symbol sizes, the placement heights and the electrical limits - is declared
here, once, so a workplace can change its layer standard or symbol style
without touching an engine. :func:`config_from` applies a caller's overrides
and refuses an unknown key or a non-positive scale, so a typo cannot silently
produce a drawing at the wrong scale.

Two families of numbers live here and they are **not** the same kind of thing:

* **Drafting choices** (``symbol_paper_mm``, ``tag_height_mm``,
  ``switch_height_mm``, ``socket_height_mm``, the layer colours and
  lineweights). These are this repository's own declared sizes, exactly like
  the architectural grid bubble. No standard fixes a switch symbol's diameter,
  and every row that reports one says so.
* **Computed engineering limits** (``voltage_single``, ``rho_copper``,
  ``drop_limit_*``, ``rcd_socket_ma``, the minimum sections). These come from
  the standards named in :mod:`engineering.elec.standards`; each one names its
  source, and the tests re-derive them from the cited tables.

The defaults are the Turkish practice the package ships with: 1:50 plan scale,
230/400 V, 50 Hz, TN-S, 30 mA residual current protection on socket circuits,
1.5 mm² lighting and 2.5 mm² socket minimum sections, and a 1.5 % / 3 %
voltage-drop limit.

**Units.** ``scale`` is the number of drawing units per paper millimetre: 50
means a millimetre drawing at 1:50, while 0.05 means a metre drawing at 1:50.
The ``_mm`` placement fields are stored in millimetres. ``units`` describes the
drawing's geometry unit (``"mm"`` or ``"m"``); overrides for those fields are
expressed in that unit and normalized to millimetres by :func:`config_from`.
For example, a metre drawing uses ``units="m", scale=0.05`` and may pass
``switch_height_mm=1.10`` for a 1.10 m switch. Use :func:`length_to_drawing`
when a millimetre value must be placed in drawing coordinates.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from typing import Any

__all__ = [
    "ElecConfig",
    "DEFAULT_CONFIG",
    "config_from",
    "DRAFTING_BASIS",
    "length_to_drawing",
    "length_to_mm",
]

#: What the drafting numbers in this module are, stated in every row that
#: reports one. Mirrors ``engineering.arch.catalogue.SIZE_BASIS``.
DRAFTING_BASIS = (
    "declared drafting sizes and heights (paper mm at the plot scale) - "
    "not a standards value; the computed limits name their standard"
)


@dataclass(frozen=True)
class ElecConfig:
    """Every configurable value of the ``elec`` package, with its default."""

    # -- plot ---------------------------------------------------------------
    #: Drawing units per paper millimetre: 50 means 1:50 in a mm drawing;
    #: 0.05 means 1:50 in a metre drawing.
    scale: float = 50.0
    #: Unit of the drawing's geometry and of placement overrides: mm or m.
    #: The stored placement fields themselves always remain in millimetres.
    units: str = "mm"

    # -- symbol drafting sizes (paper mm; drawing units = paper mm x scale) --
    #: The plan symbol's overall size on the printed sheet, in millimetres.
    symbol_paper_mm: float = 5.0
    #: The TAG attribute's text height on paper, in millimetres.
    tag_height_mm: float = 1.8

    # -- layer names (one per role; change these to a workplace standard) ---
    layer_switch: str = "E-ELEC-SW-N"
    layer_socket: str = "E-ELEC-SOC-N"
    layer_luminaire: str = "E-ELEC-LUM-N"
    layer_box: str = "E-ELEC-BOX-N"
    layer_panel: str = "E-ELEC-PAN-N"
    layer_low_current: str = "E-ELEC-LC-N"
    layer_control_line: str = "E-ELEC-CTRL-N"
    layer_circuit_line: str = "E-ELEC-CIRC-N"
    layer_low_current_line: str = "E-ELEC-LCL-N"
    layer_text: str = "E-ELEC-TXT-N"
    layer_symbol: str = "E-ELEC-SYM-N"

    # -- placement (real-world millimetres, independent of the plot scale) ---
    #: Switch centre height above the finished floor - a drafting choice.
    switch_height_mm: float = 1050.0
    #: Socket centre height above the finished floor - a drafting choice.
    socket_height_mm: float = 300.0
    #: How far the switch sits from the door frame, opposite the swing.
    switch_door_offset_mm: float = 200.0
    #: How far the socket sits from its switch, along the wall.
    socket_switch_gap_mm: float = 100.0
    #: Spacing of sockets along a wall run.
    socket_wall_spacing_mm: float = 3000.0
    #: Zone 2 is a band this far out from zone 1 (HD 60364-7-701).
    bathroom_zone2_band_mm: float = 600.0
    #: No mains socket this close to zone 1 (HD 60364-7-701 / BS 7671 701.512.3).
    bathroom_socket_exclusion_mm: float = 2500.0
    #: Zone 1 reaches this high above the finished floor (HD 60364-7-701).
    bathroom_zone1_height_mm: float = 2250.0

    # -- electrical limits (see standards.py for the source of each) --------
    #: Single-phase nominal voltage (V).
    voltage_single: float = 230.0
    #: Three-phase nominal line-to-line voltage (V).
    voltage_three: float = 400.0
    #: Default power factor for a circuit without a stated one.
    cos_phi: float = 0.9
    #: Copper resistivity at operating temperature (ohm mm2/m), HD 60364-5-52.
    rho_copper: float = 0.0225
    #: Voltage-drop limit, lighting and socket circuits (%).
    drop_limit_lighting_pct: float = 1.5
    #: Voltage-drop limit, motor circuits (%).
    drop_limit_motor_pct: float = 3.0
    #: Residual current protection on socket circuits (mA), HD 60364-4-41.
    rcd_socket_ma: float = 30.0
    #: Minimum socket-circuit conductor (mm2), Elektrik Iç Tesisleri Yönetmeliği.
    min_socket_section_mm2: float = 2.5
    #: Minimum lighting-circuit conductor (mm2).
    min_lighting_section_mm2: float = 1.5
    #: Minimum motor-circuit conductor (mm2). This is a conservative repository
    #: default, not a claimed universal standard; a motor nameplate and the
    #: applicable installation method can require a larger section.
    min_motor_section_mm2: float = 2.5
    #: Protection curve for socket and lighting circuits.
    breaker_curve_lighting: str = "B"
    breaker_curve_socket: str = "B"
    #: Protection curve for motor circuits.
    breaker_curve_motor: str = "C"


DEFAULT_CONFIG = ElecConfig()

#: Keys a caller may override. Anything else is a typo and is refused.
OVERRIDABLE: frozenset[str] = frozenset(f.name for f in fields(ElecConfig))


#: Placement fields whose stored values are millimetres. Overrides for these
#: fields are expressed in the selected drawing unit (see ``units``).
LENGTH_KEYS: frozenset[str] = frozenset(
    {
        "switch_height_mm",
        "socket_height_mm",
        "switch_door_offset_mm",
        "socket_switch_gap_mm",
        "socket_wall_spacing_mm",
        "bathroom_zone2_band_mm",
        "bathroom_socket_exclusion_mm",
        "bathroom_zone1_height_mm",
    }
)

#: String-valued keys. Keeping this list explicit prevents a numeric typo such
#: as ``scale="50"`` from being accepted and failing later inside drawing code.
STRING_KEYS: frozenset[str] = frozenset(
    {
        key
        for key in OVERRIDABLE
        if key == "units" or key.startswith("layer_") or key.startswith("breaker_curve_")
    }
)
CURVE_KEYS: frozenset[str] = frozenset(
    key for key in OVERRIDABLE if key.startswith("breaker_curve_")
)
BREAKER_CURVES: tuple[str, ...] = ("B", "C", "D")


def length_to_drawing(config: ElecConfig, millimetres: float) -> float:
    """Convert a stored millimetre length to the drawing's geometry unit."""
    cfg = config or DEFAULT_CONFIG
    value = float(millimetres)
    if not math.isfinite(value) or value < 0.0:
        raise ValueError(f"length must be a finite, non-negative number, got {millimetres!r}.")
    return value / 1000.0 if cfg.units == "m" else value


def length_to_mm(config: ElecConfig, drawing_value: float) -> float:
    """Convert a drawing-coordinate length back to millimetres for a report."""
    cfg = config or DEFAULT_CONFIG
    value = float(drawing_value)
    if not math.isfinite(value) or value < 0.0:
        raise ValueError(f"length must be a finite, non-negative number, got {drawing_value!r}.")
    return value * 1000.0 if cfg.units == "m" else value


def config_from(overrides: Mapping[str, Any] | None = None) -> ElecConfig:
    """``DEFAULT_CONFIG`` with validated ``overrides`` applied.

    Unknown keys, wrong JSON types, non-finite numbers and non-positive physical
    quantities are refused with the field name. Placement-length overrides use
    ``units`` (millimetres by default, metres for a metre-modelled drawing) and
    are normalized to the dataclass's millimetre representation. Thus
    ``config_from({"units": "m", "switch_height_mm": 1.10})`` stores 1100 mm,
    while ``length_to_drawing`` returns 1.10 drawing units again.
    """
    if overrides is None:
        return DEFAULT_CONFIG
    if not isinstance(overrides, Mapping):
        raise ValueError(f"elec config: expected an object, got {overrides!r}.")
    unknown = sorted(set(overrides) - OVERRIDABLE)
    if unknown:
        raise ValueError(
            f"elec config: unknown key(s) {', '.join(unknown)}; "
            f"known keys: {', '.join(sorted(OVERRIDABLE))}."
        )
    units = overrides.get("units", DEFAULT_CONFIG.units)
    if not isinstance(units, str) or units not in ("mm", "m"):
        raise ValueError(f"elec config: units must be 'mm' or 'm', got {units!r}.")

    # A metre-modelled drawing defaults to the same 1:50 plot scale as the
    # millimetre default (0.05 drawing units per paper mm), unless scale is
    # explicitly supplied. This avoids a surprising 50x symbol size.
    clean: dict[str, Any] = {
        "units": units,
        "scale": 0.05 if units == "m" else DEFAULT_CONFIG.scale,
    }
    for key, value in overrides.items():
        if key == "units":
            continue
        if key in STRING_KEYS:
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"elec config: {key} must be a non-empty string, got {value!r}.")
            if key in CURVE_KEYS:
                curve = value.strip().upper()
                if curve not in BREAKER_CURVES:
                    raise ValueError(
                        f"elec config: {key} must be one of {', '.join(BREAKER_CURVES)}, "
                        f"got {value!r}."
                    )
                clean[key] = curve
            else:
                clean[key] = value
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"elec config: {key} must be a number, got {value!r}.")
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"elec config: {key} must be finite, got {value!r}.")
        if key in LENGTH_KEYS and units == "m":
            number *= 1000.0
        if key in _POSITIVE_KEYS and number <= 0.0:
            raise ValueError(f"elec config: {key} must be greater than zero, got {number:g}.")
        if key == "cos_phi" and number > 1.0:
            raise ValueError(f"elec config: cos_phi must be in (0, 1], got {number:g}.")
        clean[key] = number
    return replace(DEFAULT_CONFIG, **clean)


#: Numeric keys that must be positive. Layer names, units and curves are
#: strings; the rest of the numeric keys are physical quantities that cannot
#: be zero. Motor circuits use the explicit motor minimum below.
_POSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "scale",
        "symbol_paper_mm",
        "tag_height_mm",
        *LENGTH_KEYS,
        "voltage_single",
        "voltage_three",
        "cos_phi",
        "rho_copper",
        "drop_limit_lighting_pct",
        "drop_limit_motor_pct",
        "rcd_socket_ma",
        "min_socket_section_mm2",
        "min_lighting_section_mm2",
        "min_motor_section_mm2",
    }
)
