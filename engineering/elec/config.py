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
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import Any, Mapping

__all__ = ["ElecConfig", "DEFAULT_CONFIG", "config_from", "DRAFTING_BASIS"]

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
    #: Plot-scale denominator: 50 means 1:50, the package's default.
    scale: float = 50.0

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
    #: Protection curve for socket and lighting circuits.
    breaker_curve_lighting: str = "B"
    breaker_curve_socket: str = "B"
    #: Protection curve for motor circuits.
    breaker_curve_motor: str = "C"


DEFAULT_CONFIG = ElecConfig()

#: Keys a caller may override. Anything else is a typo and is refused.
OVERRIDABLE: frozenset[str] = frozenset(f.name for f in fields(ElecConfig))


def config_from(overrides: Mapping[str, Any] | None = None) -> ElecConfig:
    """``DEFAULT_CONFIG`` with ``overrides`` applied, validated before use.

    Refuses an unknown key (with the known ones) and a non-finite or
    non-positive value for any numeric key, so a bad configuration cannot
    produce a drawing nobody can read.
    """
    if not overrides:
        return DEFAULT_CONFIG
    unknown = sorted(set(overrides) - OVERRIDABLE)
    if unknown:
        raise ValueError(
            f"elec config: unknown key(s) {', '.join(unknown)}; "
            f"known keys: {', '.join(sorted(OVERRIDABLE))}."
        )
    clean: dict[str, Any] = {}
    for key, value in overrides.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            # Strings are legal (layer names, curves); numbers are checked.
            if isinstance(value, str):
                clean[key] = value
                continue
            raise ValueError(f"elec config: {key} must be a number or a string, got {value!r}.")
        number = float(value)
        if number != number or number in (float("inf"), float("-inf")):
            raise ValueError(f"elec config: {key} must be finite, got {value!r}.")
        if key in _POSITIVE_KEYS and number <= 0.0:
            raise ValueError(f"elec config: {key} must be greater than zero, got {number:g}.")
        clean[key] = number
    return replace(DEFAULT_CONFIG, **clean)


#: Numeric keys that must be positive. Layer names and curves are strings; the
#: rest of the numeric keys are physical quantities that cannot be zero.
_POSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "scale",
        "symbol_paper_mm",
        "tag_height_mm",
        "switch_height_mm",
        "socket_height_mm",
        "switch_door_offset_mm",
        "socket_switch_gap_mm",
        "socket_wall_spacing_mm",
        "bathroom_zone2_band_mm",
        "bathroom_socket_exclusion_mm",
        "bathroom_zone1_height_mm",
        "voltage_single",
        "voltage_three",
        "cos_phi",
        "rho_copper",
        "drop_limit_lighting_pct",
        "drop_limit_motor_pct",
        "rcd_socket_ma",
        "min_socket_section_mm2",
        "min_lighting_section_mm2",
    }
)
