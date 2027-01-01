"""elec_line_draw: control, circuit and extra-low-current lines.

The routing half is pure (the L choice, waypoints, duplicate removal, the
refusals); the drawing half runs through the headless backend and checks the
layer per kind, the measured length, the label and the ACADMCP_ELEC payload.
"""

from __future__ import annotations

import math

import pytest

from engineering.elec.catalogue import insert_symbol
from engineering.elec.config import DEFAULT_CONFIG
from engineering.elec.layers import role_layer
from engineering.elec.lines import LINE_KINDS, draw_line, route_points
from engineering.elec.xdata import read_payload


def test_the_three_kinds_are_the_task_names():
    assert LINE_KINDS == ("control", "circuit", "low_current")


def test_auto_route_picks_the_shorter_l():
    # 3000 x 1000: the horizontal-first L is 3000 + 1000 = 4000,
    # the vertical-first L is 1000 + 3000 = 4000 -> the tie goes horizontal
    assert route_points((0.0, 0.0), (3000.0, 1000.0)) == [
        (0.0, 0.0),
        (3000.0, 0.0),
        (3000.0, 1000.0),
    ]
    # 1000 x 3000: the vertical-first L is shorter
    assert route_points((0.0, 0.0), (1000.0, 3000.0)) == [
        (0.0, 0.0),
        (0.0, 3000.0),
        (1000.0, 3000.0),
    ]


def test_direct_and_waypoints_and_duplicate_removal():
    assert route_points((0.0, 0.0), (1000.0, 1000.0), "direct") == [(0.0, 0.0), (1000.0, 1000.0)]
    assert route_points((0.0, 0.0), (1000.0, 0.0), waypoints=[[500.0, 0.0]]) == [
        (0.0, 0.0),
        (500.0, 0.0),
        (1000.0, 0.0),
    ]
    assert route_points((0.0, 0.0), (1000.0, 0.0), waypoints=[[500.0, 200.0], [500.0, 200.0]]) == [
        (0.0, 0.0),
        (500.0, 200.0),
        (1000.0, 0.0),
    ]


def test_route_refusals():
    with pytest.raises(ValueError, match="route must be"):
        route_points((0.0, 0.0), (1.0, 1.0), "diagonal")
    with pytest.raises(ValueError, match="two distinct endpoints"):
        route_points((1.0, 1.0), (1.0, 1.0))
    with pytest.raises(ValueError, match="non-empty list"):
        route_points((0.0, 0.0), (1.0, 1.0), waypoints=[])
    with pytest.raises(ValueError, match="non-empty list"):
        route_points((0.0, 0.0), (1.0, 1.0), "waypoints")


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", LINE_KINDS)
async def test_each_kind_draws_on_its_own_layer_with_a_payload(backend, kind):
    result = await draw_line(
        backend, {"x": 0.0, "y": 0.0}, {"x": 3000.0, "y": 1000.0}, kind, label="D1"
    )
    assert result["ok"] is True
    assert result["layer"] == role_layer(
        DEFAULT_CONFIG,
        {"control": "control_line", "circuit": "circuit_line", "low_current": "low_current_line"}[
            kind
        ],
    )
    assert result["length_mm"] == pytest.approx(4000.0)
    assert result["label_handle"]
    payload = await read_payload(backend, result["handle"])
    assert payload["kind"] == "line"
    assert payload["line_kind"] == kind
    assert payload["id"] == "D1"
    assert payload["points"] == [[0.0, 0.0], [3000.0, 0.0], [3000.0, 1000.0]]


@pytest.mark.asyncio
async def test_a_line_can_start_at_a_placed_symbol(backend):
    symbol = await insert_symbol(backend, "switch_single", at=(1000.0, 2000.0), tag="A1")
    result = await draw_line(
        backend,
        {"handle": symbol["handle"]},
        {"x": 1000.0, "y": 5000.0},
        "control",
        label="K1",
    )
    assert result["ok"] is True
    assert result["points"][0] == [1000.0, 2000.0]
    assert result["length_mm"] == pytest.approx(3000.0)


@pytest.mark.asyncio
async def test_refusals_fire_before_any_write(backend):
    with pytest.raises(ValueError, match="kind must be one of"):
        await draw_line(backend, {"x": 0.0, "y": 0.0}, {"x": 1.0, "y": 1.0}, "power")
    with pytest.raises(ValueError, match="needs 'x' and 'y' or a 'handle'"):
        await draw_line(backend, {}, {"x": 1.0, "y": 1.0})
    with pytest.raises(ValueError, match="is not in the drawing"):
        await draw_line(backend, {"handle": "DEADBEEF"}, {"x": 1.0, "y": 1.0})
    with pytest.raises(ValueError, match="route must be"):
        await draw_line(backend, {"x": 0.0, "y": 0.0}, {"x": 1.0, "y": 1.0}, route=42)


@pytest.mark.asyncio
async def test_a_three_segment_route_is_measured_exactly(backend):
    result = await draw_line(
        backend,
        {"x": 0.0, "y": 0.0},
        {"x": 1000.0, "y": 1000.0},
        "circuit",
        route=[[0.0, 1000.0]],
    )
    assert result["points"] == [[0.0, 0.0], [0.0, 1000.0], [1000.0, 1000.0]]
    assert result["length_mm"] == pytest.approx(2000.0)
    assert math.isclose(result["length_mm"], 2000.0)
