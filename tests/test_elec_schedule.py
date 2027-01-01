"""elec_load_schedule: the computed numbers, re-derived from published examples.

Every assertion here is a number a cited source publishes, so a change to the
tables or the formulas shows up as a failure rather than as a quiet wrong
schedule. The drawing half checks the Turkish table goes on the text layer.
"""

from __future__ import annotations

import pytest

from engineering.elec.config import DEFAULT_CONFIG
from engineering.elec.layers import role_layer
from engineering.elec.schedule import (
    AMPACITY_SINGLE,
    AMPACITY_THREE,
    GROUP_FACTOR,
    TEMP_FACTOR,
    compute_circuit,
    correction_factors,
    design_current,
    draw_schedule_table,
    load_schedule,
    protective_device,
    voltage_drop_pct,
)


def test_the_published_socket_example_from_the_cited_calculator():
    """3000 W, 230 V, cos phi 1, 20 m, B1: Ib 13.04 A, B16, 4 mm2, 1.28 %."""
    row = compute_circuit(
        {
            "id": "D1",
            "name": "Priz",
            "kind": "socket",
            "phase": "single",
            "power_w": 3000.0,
            "cos_phi": 1.0,
            "length_m": 20.0,
            "method": "B1",
        }
    )
    assert row["ib_a"] == pytest.approx(13.043, abs=1e-3)
    assert row["in_a"] == 16.0
    assert row["curve"] == "B"
    assert row["section_mm2"] == 4.0
    assert row["iz_table_a"] == 32.0
    assert row["iz_a"] == pytest.approx(32.0)
    assert row["drop_pct"] == pytest.approx(1.276, abs=1e-2)
    assert row["drop_limit_pct"] == 1.5
    assert row["ok"] is True


def test_the_published_lighting_example():
    """600 W, 15 m, B1: Ib 2.6 A, B6, 1.5 mm2, about 0.51 %."""
    row = compute_circuit(
        {
            "id": "A1",
            "name": "Aydınlatma",
            "kind": "lighting",
            "phase": "single",
            "power_w": 600.0,
            "cos_phi": 1.0,
            "length_m": 15.0,
            "method": "B1",
        }
    )
    assert row["ib_a"] == pytest.approx(2.609, abs=1e-3)
    assert row["in_a"] == 6.0
    assert row["section_mm2"] == 1.5
    assert row["drop_pct"] == pytest.approx(0.511, abs=1e-2)
    assert row["ok"] is True


def test_the_published_three_phase_example_with_correction_factors():
    """30 kW, 400 V, cos phi 0.85, method C, 35 °C, two bunched circuits.

    Ib ~ 50.9 A, In 63 A, k1 0.94, k2 0.80; 16 mm2 (76 x 0.752 = 57.2 A) fails,
    25 mm2 (96 x 0.752 = 72.2 A) passes - so the section is 25 mm2.
    """
    row = compute_circuit(
        {
            "id": "M1",
            "name": "Motor",
            "kind": "motor",
            "phase": "three",
            "power_w": 30000.0,
            "cos_phi": 0.85,
            "length_m": 30.0,
            "method": "C",
            "ambient_c": 35.0,
            "circuits_in_conduit": 2,
        }
    )
    assert row["ib_a"] == pytest.approx(50.9, abs=0.1)
    assert row["in_a"] == 63.0
    assert row["curve"] == "C"
    assert row["k1"] == 0.94
    assert row["k2"] == 0.80
    assert row["section_mm2"] == 25.0
    assert row["iz_table_a"] == 96.0
    assert row["iz_a"] == pytest.approx(72.2, abs=0.1)


def test_a_drop_violation_is_reported_not_hidden():
    """A very long socket run: 3000 W, 250 m, B1 - even 35 mm2 drops 1.82 %."""
    row = compute_circuit(
        {
            "id": "D9",
            "name": "Uzun priz",
            "kind": "socket",
            "phase": "single",
            "power_w": 3000.0,
            "cos_phi": 1.0,
            "length_m": 250.0,
            "method": "B1",
        }
    )
    assert row["ok"] is False
    assert row["section_mm2"] == 35.0
    assert row["drop_pct"] == pytest.approx(1.82, abs=0.02)
    assert row["drop_pct"] > row["drop_limit_pct"]
    assert row["notes"]


def test_design_current_and_protective_device_are_exact():
    assert design_current(3000.0, "single") == pytest.approx(14.493, abs=1e-3)
    assert design_current(30000.0, "three") == pytest.approx(48.113, abs=1e-3)
    assert protective_device(13.04, "B") == 16.0
    assert protective_device(6.0, "B") == 6.0
    assert protective_device(63.0, "C") == 63.0
    with pytest.raises(ValueError, match="above the last standard rating"):
        protective_device(200.0, "B")


def test_voltage_drop_matches_the_published_formula():
    # 2 x 0.0225 x 20 x 13.04 / 2.5 / 230 = 2.04 %
    assert voltage_drop_pct(13.04, 20.0, 2.5, "single", cos_phi=1.0) == pytest.approx(
        2.040, abs=1e-2
    )
    # three phase: sqrt(3) x 0.0225 x 20 x 13.04 / 2.5 / 400
    assert voltage_drop_pct(13.04, 20.0, 2.5, "three", cos_phi=1.0) == pytest.approx(
        1.016, abs=1e-2
    )


def test_correction_factors_come_from_the_cited_tables():
    assert correction_factors(30, 1) == (1.0, 1.0)
    assert correction_factors(25, 1) == (1.0, 1.0)
    assert correction_factors(35, 2) == (0.94, 0.80)
    assert correction_factors(40, 4) == (0.87, 0.65)
    assert TEMP_FACTOR[35] == 0.94
    assert GROUP_FACTOR[3] == 0.70
    with pytest.raises(ValueError, match="not in the cited table"):
        correction_factors(37, 1)
    with pytest.raises(ValueError, match="outside the cited table"):
        correction_factors(30, 5)


def test_the_two_ampacity_tables_are_the_cited_values():
    assert AMPACITY_SINGLE["B1"][2.5] == 24.0
    assert AMPACITY_SINGLE["C"][1.5] == 19.5
    assert AMPACITY_THREE["B2"][2.5] == 20.0
    assert AMPACITY_THREE["C"][25.0] == 96.0


def test_load_schedule_totals_and_refusals():
    schedule = load_schedule(
        [
            {
                "id": "A1",
                "name": "Aydınlatma",
                "kind": "lighting",
                "power_w": 600.0,
                "length_m": 15.0,
            },
            {"id": "D1", "name": "Priz", "kind": "socket", "power_w": 3000.0, "length_m": 20.0},
        ]
    )
    assert schedule["ok"] is True
    assert schedule["totals"]["circuits"] == 2
    assert schedule["totals"]["power_w"] == 3600.0
    assert schedule["totals"]["power_by_kind_w"] == {"lighting": 600.0, "socket": 3000.0}
    assert "TS HD 60364-4-43" in schedule["basis"]

    with pytest.raises(ValueError, match="non-empty list"):
        load_schedule([])
    with pytest.raises(ValueError, match="kind must be one of"):
        load_schedule([{"id": "X", "kind": "plumbing", "power_w": 1.0, "length_m": 1.0}])
    with pytest.raises(ValueError, match="power_w"):
        load_schedule([{"id": "X", "kind": "socket", "power_w": 0.0, "length_m": 1.0}])
    with pytest.raises(ValueError, match="no cited table"):
        load_schedule(
            [
                {
                    "id": "X",
                    "kind": "socket",
                    "phase": "single",
                    "method": "B2",
                    "power_w": 1.0,
                    "length_m": 1.0,
                }
            ]
        )


@pytest.mark.asyncio
async def test_the_schedule_is_drawn_as_a_turkish_table(backend):
    schedule = load_schedule(
        [
            {
                "id": "A1",
                "name": "Aydınlatma",
                "kind": "lighting",
                "power_w": 600.0,
                "length_m": 15.0,
            },
            {"id": "D1", "name": "Priz", "kind": "socket", "power_w": 3000.0, "length_m": 20.0},
        ]
    )
    result = await draw_schedule_table(backend, schedule, at=(0.0, 0.0))
    assert result["ok"] is True
    assert result["layer"] == role_layer(DEFAULT_CONFIG, "text")
    assert result["headers"][0] == "Devre"
    assert result["headers"][-1] == "Durum"
    assert result["row_count"] == 2
    assert result["bbox"]["min"][1] < result["insert"][1]
    # headless the TABLE is a composite; live it is a real ACAD_TABLE
    assert result["entity_type"]
    assert result["representation"] in {"composite", "native"}
