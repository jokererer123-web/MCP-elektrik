"""The load schedule: every number computed, every limit cited.

:func:`compute_circuit` turns one circuit's power, length and installation
method into the design current, the protective device, the conductor section
and the voltage drop, following the order the standards set:

1. ``Ib = P / (U x cos phi)`` single phase, ``P / (sqrt(3) x U x cos phi)``
   three phase (TS HD 60364-4-43's Ib).
2. ``In`` - the smallest standard rating not below Ib (Ib <= In).
3. ``Iz = Itablo x k1 x k2`` from the TS HD 60364-5-52 Annex B table for the
   installation method, reduced by the ambient-temperature and grouping
   factors; the section must satisfy ``In <= Iz``.
4. The voltage drop ``2 rho L I cos phi / S`` (single) or
   ``sqrt(3) rho L I cos phi / S`` (three) must stay under 1.5 % for lighting
   and sockets and 3 % for motors (Elektrik Iç Tesisleri Yönetmeliği madde 57).

Nothing here is estimated: the tables and factors are the cited values in
:mod:`engineering.elec.standards`, and the tests re-derive the published
examples. A section that cannot meet the drop limit is reported as a violation
with its numbers, never silently rounded up.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from engineering.elec.config import BREAKER_CURVES, DEFAULT_CONFIG, ElecConfig
from engineering.elec.layers import ensure_layers, role_layer

if TYPE_CHECKING:
    from backends.base import AutoCADBackend

__all__ = [
    "CIRCUIT_KINDS",
    "STANDARD_SECTIONS",
    "STANDARD_BREAKERS",
    "AMPACITY",
    "TEMP_FACTOR",
    "GROUP_FACTOR",
    "compute_circuit",
    "load_schedule",
    "draw_schedule_table",
    "breaker_curve",
    "conventional_tripping_current",
]

CIRCUIT_KINDS: tuple[str, ...] = ("lighting", "socket", "motor")
PHASES: tuple[str, ...] = ("single", "three")
METHODS: tuple[str, ...] = ("B1", "B2", "C")

#: Standard conductor sections (mm2), copper, PVC.
STANDARD_SECTIONS: tuple[float, ...] = (1.5, 2.5, 4.0, 6.0, 10.0, 16.0, 25.0, 35.0, 50.0)

#: Standard miniature circuit breaker ratings (A).
STANDARD_BREAKERS: tuple[float, ...] = (6.0, 10.0, 16.0, 20.0, 25.0, 32.0, 40.0, 50.0, 63.0)

#: IEC/EN 60898-1 conventional tripping current for B, C and D MCBs. The
#: curve letter changes the instantaneous magnetic band, not this thermal
#: value: all three use I2 = 1.45 * In. Keeping the check explicit makes the
#: HD 60364-4-43 overload condition auditable instead of assuming it.
CONVENTIONAL_TRIPPING_FACTOR = 1.45

#: TS HD 60364-5-52 Annex B, PVC-insulated copper at 30 °C, by the number of
#: loaded conductors and the installation method. The two tables are kept
#: separate on purpose: a single-phase circuit heats two conductors, a
#: three-phase circuit three, and the standard gives them different columns.
#:
#: ``SINGLE`` - two loaded conductors (tek faz). ``THREE`` - three loaded
#: conductors (üç faz). B1 = single-core conductors in conduit; B2 = multi-core
#: cable in conduit; C = clipped to a wall. Values in amperes.
#: Source: engineering.elec.standards.REFERENCE_AMPACITY.
AMPACITY_SINGLE: dict[str, dict[float, float]] = {
    "B1": {
        1.5: 17.5,
        2.5: 24.0,
        4.0: 32.0,
        6.0: 41.0,
        10.0: 57.0,
        16.0: 76.0,
        25.0: 101.0,
        35.0: 125.0,
    },
    "C": {
        1.5: 19.5,
        2.5: 27.0,
        4.0: 36.0,
        6.0: 46.0,
        10.0: 63.0,
        16.0: 85.0,
        25.0: 112.0,
        35.0: 138.0,
    },
}
AMPACITY_THREE: dict[str, dict[float, float]] = {
    "B1": {
        1.5: 15.5,
        2.5: 21.0,
        4.0: 28.0,
        6.0: 36.0,
        10.0: 50.0,
        16.0: 68.0,
        25.0: 89.0,
        35.0: 110.0,
        50.0: 134.0,
    },
    "B2": {
        1.5: 15.0,
        2.5: 20.0,
        4.0: 27.0,
        6.0: 34.0,
        10.0: 46.0,
        16.0: 62.0,
        25.0: 80.0,
        35.0: 99.0,
        50.0: 118.0,
    },
    "C": {
        1.5: 17.5,
        2.5: 24.0,
        4.0: 32.0,
        6.0: 41.0,
        10.0: 57.0,
        16.0: 76.0,
        25.0: 96.0,
        35.0: 119.0,
        50.0: 144.0,
    },
}
AMPACITY = {
    **{f"single.{k}": v for k, v in AMPACITY_SINGLE.items()},
    **{f"three.{k}": v for k, v in AMPACITY_THREE.items()},
}

#: Ambient-temperature correction k1 for PVC insulation (TS HD 60364-5-52
#: Table B.52.14, via the cited source). Below 30 °C no reduction.
TEMP_FACTOR: dict[int, float] = {30: 1.0, 35: 0.94, 40: 0.87}

#: Grouping correction k2 for bunched circuits (TS HD 60364-5-52 Table
#: B.52.17, via the cited source).
GROUP_FACTOR: dict[int, float] = {1: 1.0, 2: 0.80, 3: 0.70, 4: 0.65}

#: Turkish table headers, in the order the columns are drawn.
TABLE_HEADERS: tuple[str, ...] = (
    "Devre",
    "Açıklama",
    "Güç (W)",
    "Faz",
    "cos φ",
    "Ib (A)",
    "In (A)",
    "Eğri",
    "Kesit (mm²)",
    "Iz (A)",
    "Düşüm (%)",
    "Sınır (%)",
    "Durum",
)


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


def design_current(
    power_w: float, phase: str, config: ElecConfig | None = None, cos_phi: float | None = None
) -> float:
    """``Ib`` - the circuit's design current in amperes."""
    cfg = config or DEFAULT_CONFIG
    if phase not in PHASES:
        raise ValueError(f"phase must be one of {', '.join(PHASES)}, got {phase!r}.")
    power = _positive(power_w, "power_w")
    factor = _finite(cos_phi, "cos_phi") if cos_phi is not None else cfg.cos_phi
    if factor <= 0.0 or factor > 1.0:
        raise ValueError(f"cos_phi must be in (0, 1], got {factor:g}.")
    if phase == "single":
        return power / (cfg.voltage_single * factor)
    return power / (math.sqrt(3.0) * cfg.voltage_three * factor)


def breaker_curve(value: str) -> str:
    """Validate an MCB curve without silently accepting a typo."""
    if not isinstance(value, str) or value.strip().upper() not in BREAKER_CURVES:
        raise ValueError(f"curve must be one of {', '.join(BREAKER_CURVES)}, got {value!r}.")
    return value.strip().upper()


def protective_device(ib: float, curve: str) -> float:
    """``In`` - the smallest standard rating not below ``ib``.

    B, C and D have different instantaneous bands but the same conventional
    thermal tripping current, so the curve is validated here even though it
    does not change the rating calculation.
    """
    current = _positive(ib, "Ib")
    breaker_curve(curve)
    for rating in STANDARD_BREAKERS:
        if rating >= current:
            return rating
    raise ValueError(
        f"protective device: Ib {current:.2f} A is above the last standard rating "
        f"{STANDARD_BREAKERS[-1]:g} A; the circuit must be split."
    )


def conventional_tripping_current(in_a: float, curve: str) -> float:
    """``I2`` for an IEC/EN 60898-1 B, C or D miniature circuit breaker."""
    rating = _positive(in_a, "In")
    breaker_curve(curve)
    return CONVENTIONAL_TRIPPING_FACTOR * rating


def voltage_drop_pct(
    current_a: float,
    length_m: float,
    section_mm2: float,
    phase: str,
    config: ElecConfig | None = None,
    cos_phi: float | None = None,
) -> float:
    """The line's voltage drop as a percentage of the nominal voltage."""
    cfg = config or DEFAULT_CONFIG
    if phase not in PHASES:
        raise ValueError(f"phase must be one of {', '.join(PHASES)}, got {phase!r}.")
    current = _positive(current_a, "current_a")
    length = _positive(length_m, "length_m")
    section = _positive(section_mm2, "section_mm2")
    factor = _finite(cos_phi, "cos_phi") if cos_phi is not None else cfg.cos_phi
    if factor <= 0.0 or factor > 1.0:
        raise ValueError(f"cos_phi must be in (0, 1], got {factor:g}.")
    if phase == "single":
        drop = 2.0 * cfg.rho_copper * length * current * factor / section
        return drop / cfg.voltage_single * 100.0
    drop = math.sqrt(3.0) * cfg.rho_copper * length * current * factor / section
    return drop / cfg.voltage_three * 100.0


def correction_factors(
    ambient_c: float, circuits_in_conduit: int, config: ElecConfig | None = None
) -> tuple[float, float]:
    """``(k1, k2)`` for the ambient temperature and the bunched-circuit count.

    A temperature below the 30 °C reference takes no reduction; a temperature
    the table does not list is refused with the supported values, never
    interpolated silently.
    """
    temperature = _finite(ambient_c, "ambient_c")
    if temperature <= 30.0:
        k1 = 1.0
    elif int(temperature) in TEMP_FACTOR:
        k1 = TEMP_FACTOR[int(temperature)]
    else:
        raise ValueError(
            f"ambient_c: {temperature:g} °C is not in the cited table "
            f"({', '.join(f'{k} °C' for k in sorted(TEMP_FACTOR))}); "
            "use one of those or a lower temperature."
        )
    count = int(circuits_in_conduit)
    if count < 1:
        raise ValueError(f"circuits_in_conduit must be at least 1, got {count}.")
    if count not in GROUP_FACTOR:
        raise ValueError(
            f"circuits_in_conduit: {count} is outside the cited table "
            f"({', '.join(str(k) for k in sorted(GROUP_FACTOR))})."
        )
    return k1, GROUP_FACTOR[count]


def compute_circuit(circuit: Mapping[str, Any], config: ElecConfig | None = None) -> dict:
    """One circuit's full row: Ib, In, curve, section, Iz, drop and the verdict.

    Refusals name the field: an unknown kind / phase / method, a non-positive
    power, length or power factor, a temperature or grouping count outside the
    cited tables, and an Ib above the last standard breaker.
    """
    cfg = config or DEFAULT_CONFIG
    if not isinstance(circuit, Mapping):
        raise ValueError(f"circuit: expected an object, got {circuit!r}.")
    kind = circuit.get("kind")
    if kind not in CIRCUIT_KINDS:
        raise ValueError(f"kind must be one of {', '.join(CIRCUIT_KINDS)}, got {kind!r}.")
    phase = circuit.get("phase", "single")
    if phase not in PHASES:
        raise ValueError(f"phase must be one of {', '.join(PHASES)}, got {phase!r}.")
    method = circuit.get("method", "B1")
    if method not in METHODS:
        raise ValueError(f"method must be one of {', '.join(METHODS)}, got {method!r}.")
    power = _positive(circuit.get("power_w"), "power_w")
    length = _positive(circuit.get("length_m"), "length_m")
    cos_phi = (
        _finite(circuit.get("cos_phi"), "cos_phi")
        if circuit.get("cos_phi") is not None
        else cfg.cos_phi
    )
    if cos_phi <= 0.0 or cos_phi > 1.0:
        raise ValueError(f"cos_phi must be in (0, 1], got {cos_phi:g}.")
    ambient = circuit.get("ambient_c", 30.0)
    grouping = circuit.get("circuits_in_conduit", 1)
    k1, k2 = correction_factors(ambient, grouping, cfg)

    ib = design_current(power, phase, cfg, cos_phi)
    configured_curve = (
        cfg.breaker_curve_motor
        if kind == "motor"
        else (cfg.breaker_curve_socket if kind == "socket" else cfg.breaker_curve_lighting)
    )
    curve = breaker_curve(
        circuit.get("curve") if circuit.get("curve") is not None else configured_curve
    )
    in_a = protective_device(ib, curve)
    i2_a = conventional_tripping_current(in_a, curve)
    minimum = {
        "socket": cfg.min_socket_section_mm2,
        "lighting": cfg.min_lighting_section_mm2,
        "motor": cfg.min_motor_section_mm2,
    }[kind]
    if circuit.get("min_section_mm2") is not None:
        minimum = max(minimum, _positive(circuit.get("min_section_mm2"), "min_section_mm2"))

    table = (AMPACITY_SINGLE if phase == "single" else AMPACITY_THREE).get(method)
    if table is None:
        available = ", ".join(sorted(AMPACITY_SINGLE if phase == "single" else AMPACITY_THREE))
        raise ValueError(
            f"method {method!r} has no cited table for a {phase}-phase circuit; "
            f"available: {available}."
        )
    limit = cfg.drop_limit_motor_pct if kind == "motor" else cfg.drop_limit_lighting_pct
    candidates: list[tuple[float, float]] = []
    for section in STANDARD_SECTIONS:
        if section < minimum or section not in table:
            continue
        iz = table[section] * k1 * k2
        # HD 60364-4-43: Ib <= In <= Iz and I2 <= 1.45 * Iz. For the
        # IEC/EN 60898-1 MCBs supported here I2 = 1.45 * In, so the second
        # inequality is explicit even though In <= Iz implies it.
        if iz < in_a or i2_a > CONVENTIONAL_TRIPPING_FACTOR * iz:
            continue
        candidates.append((section, voltage_drop_pct(ib, length, section, phase, cfg, cos_phi)))
    if not candidates:
        raise ValueError(
            f"circuit {circuit.get('id', '?')!r}: no standard section in method "
            f"{method} satisfies In {in_a:g} A and I2 {i2_a:g} A after correction."
        )
    notes: list[str] = []
    within = [pair for pair in candidates if pair[1] <= limit]
    if within:
        chosen, drop = within[0]
    else:
        # no cited section meets the drop limit: report the best available
        # (the largest candidate) with its real drop, never a silent round-up
        chosen, drop = candidates[-1]
        notes.append(
            f"gerilim düşümü {drop:.2f}% sınırı {limit:g}% aşıyor; tablodaki en büyük "
            "kesit de yetersiz"
        )
    iz = table[chosen] * k1 * k2
    return {
        "id": str(circuit.get("id") or ""),
        "name": str(circuit.get("name") or ""),
        "kind": kind,
        "phase": phase,
        "method": method,
        "power_w": power,
        "cos_phi": cos_phi,
        "length_m": length,
        "ib_a": round(ib, 3),
        "in_a": in_a,
        "i2_a": round(i2_a, 3),
        "curve": curve,
        "section_mm2": chosen,
        "iz_table_a": table[chosen],
        "k1": k1,
        "k2": k2,
        "iz_a": round(iz, 3),
        "drop_pct": round(drop, 3),
        "drop_limit_pct": limit,
        "ok": not notes,
        "notes": notes,
    }


def load_schedule(circuits: list[Mapping[str, Any]], config: ElecConfig | None = None) -> dict:
    """Every circuit's row plus the totals. Refusals name ``circuits[i].field``."""
    if not isinstance(circuits, (list, tuple)) or not circuits:
        raise ValueError("load_schedule: 'circuits' must be a non-empty list.")
    rows = []
    for index, circuit in enumerate(circuits):
        if not isinstance(circuit, Mapping):
            raise ValueError(f"circuits[{index}]: expected an object, got {circuit!r}.")
        row = compute_circuit(circuit, config)
        row["index"] = index
        rows.append(row)
    total_power = sum(row["power_w"] for row in rows)
    by_kind: dict[str, float] = {}
    for row in rows:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0.0) + row["power_w"]
    return {
        "ok": all(row["ok"] for row in rows),
        "rows": rows,
        "totals": {
            "circuits": len(rows),
            "power_w": round(total_power, 3),
            "power_by_kind_w": {k: round(v, 3) for k, v in sorted(by_kind.items())},
            "violations": sum(1 for row in rows if not row["ok"]),
        },
        "basis": (
            "TS HD 60364-4-43 (Ib <= In <= Iz ve I2 <= 1,45 × Iz; B/C/D MCB: I2 = 1,45 × In), "
            "TS HD 60364-5-52 Ek B tabloları, Elektrik İç Tesisleri Yönetmeliği madde 57 "
            "(gerilim düşümü)"
        ),
    }


#: Column widths in paper millimetres (x the scale denominator in the
#: drawing) - a declared drafting layout, not a standards value.
COLUMN_WIDTHS: tuple[float, ...] = (
    14.0,
    34.0,
    16.0,
    8.0,
    10.0,
    12.0,
    12.0,
    10.0,
    14.0,
    12.0,
    14.0,
    12.0,
    18.0,
)
ROW_HEIGHT = 7.0
TEXT_HEIGHT = 2.5


async def draw_schedule_table(
    backend: AutoCADBackend,
    schedule: Mapping[str, Any],
    *,
    at,
    title: str | None = None,
    config: ElecConfig | None = None,
) -> dict:
    """Draw the schedule as a real TABLE on the electrical text layer.

    ``at`` is the table's top-left corner (WCS). Headers are
    :data:`TABLE_HEADERS`, Turkish, one row per circuit. The engine's own
    representation is reported (a real ACAD_TABLE live, a composite headless),
    never assumed.
    """
    cfg = config or DEFAULT_CONFIG
    try:
        x, y = float(at[0]), float(at[1])
    except (TypeError, ValueError, IndexError):
        raise ValueError(f"at: expected [x, y], got {at!r}") from None
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError(f"at: must be two finite numbers, got {at!r}")
    rows: list[list[str]] = []
    for row in schedule.get("rows", []):
        rows.append(
            [
                row["id"],
                row["name"],
                f"{row['power_w']:g}",
                "1" if row["phase"] == "single" else "3",
                f"{row['cos_phi']:g}",
                f"{row['ib_a']:g}",
                f"{row['in_a']:g}",
                row["curve"],
                f"{row['section_mm2']:g}",
                f"{row['iz_a']:g}",
                f"{row['drop_pct']:.2f}",
                f"{row['drop_limit_pct']:g}",
                "Uygun" if row["ok"] else "Sınır aşımı",
            ]
        )
    if not rows:
        raise ValueError("draw_schedule_table: the schedule has no rows to draw.")
    # COLUMN_WIDTHS/ROW_HEIGHT/TEXT_HEIGHT are paper millimetres. The same
    # drawing-units-per-paper-mm factor used by symbols and single-line diagrams
    # applies here; dividing by 50 made the default table 50 times too small.
    factor = cfg.scale
    layer = role_layer(cfg, "text")
    await ensure_layers(backend, cfg)
    info = await backend.entity_create_table(
        x,
        y,
        rows,
        headers=list(TABLE_HEADERS),
        column_widths=[width * factor for width in COLUMN_WIDTHS],
        row_height=ROW_HEIGHT * factor,
        text_height=TEXT_HEIGHT * factor,
        title=title or "Yük Cetveli",
        layer=layer,
    )
    width = sum(COLUMN_WIDTHS) * factor
    height = (len(rows) + 2) * ROW_HEIGHT * factor
    return {
        "ok": True,
        "handle": info.handle,
        "entity_type": info.type,
        "representation": info.properties.get("representation", "native"),
        "child_handles": list(info.properties.get("child_handles") or []),
        "layer": layer,
        "headers": list(TABLE_HEADERS),
        "title": title or "Yük Cetveli",
        "row_count": len(rows),
        "insert": [x, y],
        "bbox": {"min": [x, y - height], "max": [x + width, y]},
        "backend": backend.name,
    }
