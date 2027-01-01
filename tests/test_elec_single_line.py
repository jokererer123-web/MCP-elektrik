"""elec_single_line: the diagram and the schedule share one computation.

The consistency half is the point: the branch rows the diagram draws are the
same ``compute_circuit`` rows the load schedule tabulates, so a diagram cannot
disagree with its schedule. The drawing half checks the board grows with the
circuit count and the labels come from the rows.
"""

from __future__ import annotations

import pytest

from engineering.elec.layers import role_layer
from engineering.elec.schedule import load_schedule
from engineering.elec.single_line import draw_single_line, single_line_rows
from engineering.elec.standards import REFERENCE_IDS, reference


def _spec(**overrides):
    spec = {
        "panel": "P1",
        "board": "panel_main",
        "supply": {"phase": "three", "power_w": 20000.0, "cos_phi": 0.9, "length_m": 10.0},
        "circuits": [
            {
                "id": "A1",
                "name": "Aydınlatma",
                "kind": "lighting",
                "power_w": 600.0,
                "length_m": 15.0,
            },
            {"id": "D1", "name": "Priz", "kind": "socket", "power_w": 3000.0, "length_m": 20.0},
        ],
    }
    spec.update(overrides)
    return spec


def test_rows_match_the_load_schedule_exactly():
    rows = single_line_rows(_spec())
    schedule = load_schedule(_spec()["circuits"])
    assert rows["consistent"] is True
    assert [row["id"] for row in rows["circuits"]] == ["A1", "D1"]
    assert rows["circuits"] == schedule["rows"]
    assert rows["supply"]["id"] == "P1-G"
    assert rows["supply"]["in_a"] >= rows["supply"]["ib_a"]
    assert rows["rcd_ma"] == 30.0


def test_the_supply_can_be_given_as_a_design_current():
    rows = single_line_rows(_spec(supply={"ib_a": 63.0, "curve": "C", "section_mm2": 16.0}))
    assert rows["supply"]["ib_a"] == 63.0
    assert rows["supply"]["in_a"] == 63.0
    assert rows["supply"]["curve"] == "C"


def test_refusals_name_the_field():
    with pytest.raises(ValueError, match="'panel' is required"):
        single_line_rows(
            {"circuits": [{"id": "A1", "kind": "lighting", "power_w": 1.0, "length_m": 1.0}]}
        )
    with pytest.raises(ValueError, match="board must be"):
        single_line_rows(_spec(board="panel_medium"))
    with pytest.raises(ValueError, match="supply needs"):
        single_line_rows(_spec(supply={}))
    with pytest.raises(ValueError, match="non-empty list"):
        single_line_rows(_spec(circuits=[]))
    with pytest.raises(ValueError, match="kind must be one of"):
        single_line_rows(
            _spec(circuits=[{"id": "X", "kind": "plumbing", "power_w": 1.0, "length_m": 1.0}])
        )


@pytest.mark.asyncio
async def test_the_diagram_draws_a_board_a_busbar_and_one_branch_per_circuit(backend):
    result = await draw_single_line(backend, _spec(), at=(0.0, 0.0))
    assert result["ok"] is True
    assert result["counts"] == {"circuits": 2, "branches": 2, "breakers": 3, "rcd": 1}
    assert result["handles"]["busbar"]
    assert result["handles"]["main_breaker"] and result["handles"]["rcd"]
    assert len(result["handles"]["branches"]) == 2
    for branch in result["handles"]["branches"]:
        assert branch["breaker"] and branch["line"] and branch["label"]
    assert result["layers"]["panel"] == role_layer(None, "panel")
    assert result["board_size_mm"][1] > 52.0
    # the diagram's rows are the schedule's rows
    assert [row["id"] for row in result["circuits"]] == ["A1", "D1"]


@pytest.mark.asyncio
async def test_the_board_grows_with_the_circuit_count(backend):
    small = await draw_single_line(backend, _spec(), at=(0.0, 0.0))
    big = await draw_single_line(
        backend,
        _spec(
            circuits=[
                {
                    "id": f"D{i}",
                    "name": "Priz",
                    "kind": "socket",
                    "power_w": 3000.0,
                    "length_m": 20.0,
                }
                for i in range(1, 7)
            ]
        ),
        at=(0.0, 0.0),
    )
    assert big["counts"]["circuits"] == 6
    assert big["board_size_mm"][1] > small["board_size_mm"][1]


def test_the_standards_registry_holds_the_cited_sources():
    assert {
        "eiity-57",
        "hd60364-4-41",
        "hd60364-4-43",
        "hd60364-5-52-b",
        "hd60364-5-52-corrections",
        "hd60364-7-701",
        "topraklama",
        "bykhy-74",
        "en54-series",
        "en54-14-6.5.2.3",
    } == set(REFERENCE_IDS)
    for reference_id in REFERENCE_IDS:
        entry = reference(reference_id)
        assert entry.source.startswith("https://")
        assert entry.article
    with pytest.raises(ValueError, match="known:"):
        reference("hd60364-99-99")
