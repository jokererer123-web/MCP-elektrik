"""elec_place: switches, sockets and luminaires by room and door.

The geometry half is pure (centroid, point-to-zone distance, wall sockets); the
placement half runs through the headless backend. The bathroom zone rules are
the point of the second scenario: a socket inside the exclusion radius is
omitted with its distance, not silently drawn.
"""

from __future__ import annotations

import pytest

from engineering.elec.place import (
    _centroid,
    _point_rect_distance,
    _socket_points,
    place_symbols,
    plan_summary,
)

SQUARE = [[0.0, 0.0], [4000.0, 0.0], [4000.0, 4000.0], [0.0, 4000.0]]


def _square_plan(**room_extra):
    room = {"name": "Salon", "polygon": SQUARE, "doors": []}
    room.update(room_extra)
    return {"rooms": [room]}


def test_centroid_and_zone_distance_are_pure_geometry():
    assert _centroid(SQUARE) == (2000.0, 2000.0)
    rect = (2000.0, 2000.0, 1700.0, 700.0)
    assert _point_rect_distance(2000.0, 2000.0, rect) == 0.0
    assert _point_rect_distance(2000.0, 0.0, rect) == pytest.approx(1650.0)
    assert _point_rect_distance(2000.0, 4000.0, rect) == pytest.approx(1650.0)
    assert _point_rect_distance(4000.0, 2000.0, rect) == pytest.approx(1150.0)


def test_wall_sockets_are_spaced_along_each_wall():
    points = _socket_points([tuple(p) for p in SQUARE], 3000.0)
    assert len(points) == 4
    # one per wall, half a spacing from the wall's first vertex
    assert {(round(x), round(y)) for x, y, _a in points} == {
        (1500.0, 0.0),
        (4000.0, 1500.0),
        (2500.0, 4000.0),
        (0.0, 2500.0),
    }


@pytest.mark.asyncio
async def test_a_room_gets_a_luminaire_a_door_switch_and_wall_sockets(backend):
    plan = _square_plan(
        doors=[{"at": [2000.0, 0.0], "swing_deg": 90.0, "width": 900.0}]
    )
    result = await place_symbols(backend, plan)
    assert result["ok"] is True
    assert result["counts"]["rooms"] == 1
    assert result["counts"]["doors"] == 1
    assert result["counts"]["placed"] == 7
    assert result["counts"]["omitted"] == 0

    by_rule = {}
    for row in result["placed"]:
        by_rule.setdefault(row["rule"], []).append(row)
    assert [r["symbol"] for r in by_rule["room_centroid"]] == ["luminaire_ceiling"]
    assert by_rule["room_centroid"][0]["at"] == [2000.0, 2000.0]

    # the switch is along the wall, opposite the swing; the socket beside it
    switch = by_rule["door_switch"][0]
    socket = by_rule["door_socket"][0]
    assert switch["symbol"] == "switch_single"
    assert switch["at"] == [1800.0, 0.0]
    assert socket["at"] == [1700.0, 0.0]
    assert {tuple(r["at"]) for r in by_rule["wall_socket"]} == {
        (1500.0, 0.0),
        (4000.0, 1500.0),
        (2500.0, 4000.0),
        (0.0, 2500.0),
    }
    # tags are sequential per family
    assert switch["tag"] == "A1"
    assert socket["tag"] == "P1"
    assert by_rule["room_centroid"][0]["tag"] == "L1"
    assert result["heights"]["switch_mm"] == 1050.0


@pytest.mark.asyncio
async def test_a_door_opening_the_other_way_puts_the_switch_on_the_other_side(backend):
    plan = _square_plan(
        doors=[{"at": [2000.0, 0.0], "swing_deg": 45.0, "width": 900.0}]
    )
    result = await place_symbols(backend, plan)
    switch = next(r for r in result["placed"] if r["rule"] == "door_switch")
    assert switch["at"] == [1800.0, 0.0]
    plan2 = _square_plan(
        doors=[{"at": [2000.0, 0.0], "swing_deg": 135.0, "width": 900.0}]
    )
    result2 = await place_symbols(backend, plan2)
    switch2 = next(r for r in result2["placed"] if r["rule"] == "door_switch")
    assert switch2["at"] == [2200.0, 0.0]


@pytest.mark.asyncio
async def test_bathroom_zones_omit_the_socket_and_keep_the_switch(backend):
    plan = _square_plan(
        name="Banyo",
        doors=[{"at": [2000.0, 0.0], "swing_deg": 90.0, "width": 800.0}],
        bath={"at": [2000.0, 2000.0], "w": 1700.0, "d": 700.0},
    )
    result = await place_symbols(backend, plan)
    assert result["counts"]["placed"] == 1  # the switch only
    assert result["counts"]["omitted"] == 6  # luminaire + door socket + 4 wall sockets
    reasons = {row["reason"] for row in result["omitted"]}
    assert reasons == {"bathroom_socket_exclusion", "bathroom_zone2_luminaire_needs_ipx4"}
    # every omission carries the distance that caused it
    assert all(row["distance_mm"] >= 0.0 for row in result["omitted"])
    assert all(row["room"] == "Banyo" for row in result["omitted"])


@pytest.mark.asyncio
async def test_refusals_fire_before_any_write(backend):
    before = {block.name for block in await backend.block_list()}
    with pytest.raises(ValueError, match="at least three"):
        await place_symbols(backend, {"rooms": [{"name": "X", "polygon": [[0, 0], [1, 1]]}]})
    with pytest.raises(ValueError, match="swing_deg"):
        await place_symbols(backend, _square_plan(doors=[{"at": [2000.0, 0.0]}]))
    with pytest.raises(ValueError, match="read_from_drawing"):
        await place_symbols(backend, None)
    with pytest.raises(ValueError, match="'w' and 'd'"):
        await place_symbols(
            backend,
            _square_plan(bath={"at": [2000.0, 2000.0], "w": 0.0, "d": 700.0}),
        )
    after = {block.name for block in await backend.block_list()}
    assert before == after


@pytest.mark.asyncio
async def test_the_callers_plan_is_not_mutated(backend):
    plan = _square_plan(doors=[{"at": [2000.0, 0.0], "swing_deg": 90.0}])
    snapshot = repr(plan)
    await place_symbols(backend, plan)
    assert repr(plan) == snapshot
    assert "_points" not in plan["rooms"][0]


def test_plan_summary_counts_rooms_and_doors():
    summary = plan_summary(
        {
            "rooms": [
                {"name": "A", "polygon": SQUARE, "doors": [{"at": [0, 0], "swing_deg": 0}]},
                {"name": "B", "polygon": SQUARE, "doors": []},
            ]
        }
    )
    assert summary == {"rooms": 2, "doors": 1}
