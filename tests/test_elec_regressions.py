"""Regression tests for the electrical review fixes."""

from __future__ import annotations

import pytest

from backends.ezdxf_backend import EzdxfBackend
from engineering.elec.catalogue import insert_symbol
from engineering.elec.config import config_from, length_to_drawing
from engineering.elec.layers import ROLE_CONFIG_KEY, ensure_layers
from engineering.elec.lines import draw_line
from engineering.elec.place import _socket_points, place_symbols
from engineering.elec.schedule import (
    compute_circuit,
    draw_schedule_table,
    load_schedule,
    protective_device,
)
from engineering.elec.single_line import single_line_rows
from engineering.elec.symbols import block_spec


def _circuit(**overrides):
    row = {
        "id": "D1",
        "name": "Priz",
        "kind": "socket",
        "phase": "single",
        "power_w": 600.0,
        "cos_phi": 1.0,
        "length_m": 1.0,
        "method": "B1",
    }
    row.update(overrides)
    return row


def _single_line_spec(supply):
    return {
        "panel": "P1",
        "supply": supply,
        "circuits": [_circuit()],
    }


def test_config_rejects_wrong_json_types_and_normalizes_metre_lengths():
    with pytest.raises(ValueError, match="scale must be a number"):
        config_from({"scale": "50"})
    with pytest.raises(ValueError, match="layer_socket must be a non-empty string"):
        config_from({"layer_socket": 123})
    with pytest.raises(ValueError, match="units"):
        config_from({"units": "yard"})
    with pytest.raises(ValueError, match="breaker_curve_motor"):
        config_from({"breaker_curve_motor": "X"})

    cfg = config_from({"units": "m", "switch_height_mm": 1.10})
    assert cfg.switch_height_mm == pytest.approx(1100.0)
    assert length_to_drawing(cfg, cfg.switch_height_mm) == pytest.approx(1.10)


def test_motor_uses_its_own_minimum_and_curve_is_validated():
    row = compute_circuit(_circuit(kind="motor"))
    assert row["section_mm2"] == pytest.approx(2.5)
    assert row["i2_a"] == pytest.approx(row["in_a"] * 1.45)
    with pytest.raises(ValueError, match="curve"):
        compute_circuit(_circuit(curve="not-a-curve"))
    with pytest.raises(ValueError, match="curve"):
        protective_device(10.0, "not-a-curve")


@pytest.mark.asyncio
async def test_schedule_table_uses_the_same_paper_mm_scale_as_symbols(backend):
    schedule = load_schedule([_circuit()])
    cfg = config_from({"scale": 2.0})
    result = await draw_schedule_table(backend, schedule, at=(0, 0), config=cfg)
    # 186 paper mm across, at two drawing units per paper mm.
    assert result["bbox"]["max"][0] - result["bbox"]["min"][0] == pytest.approx(372.0)


def test_direct_current_supply_is_checked_instead_of_always_ok():
    rows = single_line_rows(_single_line_spec({"ib_a": 63.0, "curve": "C", "section_mm2": 16.0}))
    # 63 A on a 62 A three-phase B2 conductor is not design-ready.
    assert rows["supply"]["ok"] is False
    assert rows["consistent"] is False
    assert rows["supply"]["notes"]
    with pytest.raises(ValueError, match="section_mm2"):
        single_line_rows(_single_line_spec({"ib_a": 10.0, "section_mm2": 7.0}))
    with pytest.raises(ValueError, match="ib_a"):
        single_line_rows(_single_line_spec({"ib_a": -1.0, "section_mm2": 10.0}))


@pytest.mark.asyncio
async def test_explicit_bathroom_kind_and_missing_bath_are_safe(backend):
    room = {
        "name": "Wet room",
        "kind": "bathroom",
        "polygon": [[0, 0], [4000, 0], [4000, 4000], [0, 4000]],
        "bath": {"at": [2000, 2000], "w": 1700, "d": 700},
    }
    result = await place_symbols(backend, {"rooms": [room]})
    assert result["counts"]["omitted"] > 0
    assert any(row["reason"] == "bathroom_socket_exclusion" for row in result["omitted"])

    room.pop("bath")
    result = await place_symbols(backend, {"rooms": [room]})
    assert result["placed"] == []
    assert result["omitted"][0]["reason"] == "bathroom_zone_geometry_missing"
    assert result["warnings"]


def test_short_walls_get_a_socket_and_door_offsets_cannot_leave_the_room():
    points = _socket_points([(0, 0), (1000, 0), (1000, 1000), (0, 1000)], 3000)
    assert len(points) == 4
    assert (500.0, 0.0, 0.0) in points


@pytest.mark.asyncio
async def test_door_candidate_outside_finite_wall_is_omitted(backend):
    plan = {
        "rooms": [
            {
                "name": "Salon",
                "polygon": [[0, 0], [1000, 0], [1000, 1000], [0, 1000]],
                "doors": [{"at": [100, 0], "swing_deg": 45}],
            }
        ]
    }
    result = await place_symbols(backend, plan)
    reasons = {row["reason"] for row in result["omitted"]}
    assert "door_switch_outside_room" in reasons
    assert "door_socket_outside_room" in reasons


@pytest.mark.asyncio
async def test_block_fingerprint_survives_reopening_the_drawing(backend, tmp_path):
    first = await insert_symbol(backend, "switch_single", at=(0, 0))
    path = tmp_path / "elec-blocks.dxf"
    await backend.drawing_save(str(path))

    reopened = EzdxfBackend()
    await reopened.connect()
    try:
        await reopened.drawing_open(str(path))
        # A new backend has no process-local registry.  The saved block
        # description, rather than memory, must authorize reuse.
        second = await insert_symbol(reopened, "switch_single", at=(1000, 0))
    finally:
        await reopened.disconnect()
    assert second["block_name"] == first["block_name"]
    assert second["defined"] is False


@pytest.mark.asyncio
async def test_block_registry_does_not_cross_drawing_boundaries(backend):
    cfg = config_from({"scale": 50})
    await insert_symbol(backend, "switch_single", at=(0, 0), config=cfg)
    await backend.drawing_new()

    # The new drawing has a same-named but different, unmarked definition.
    # The first drawing's process-local verdict must not authorize this one.
    other = block_spec("switch_single", config_from({"scale": 100}))
    await backend.block_define(
        other["name"], other["entities"], other["attdefs"], other["base_x"], other["base_y"]
    )
    result = await insert_symbol(backend, "switch_single", at=(0, 0), config=cfg)
    assert result["block_name"] != other["name"]
    assert result["defined"] is True


@pytest.mark.asyncio
async def test_changed_symbol_scale_gets_a_distinct_block_definition(backend):
    first = await insert_symbol(
        backend, "switch_single", at=(0, 0), config=config_from({"scale": 50})
    )
    second = await insert_symbol(
        backend, "switch_single", at=(1000, 0), config=config_from({"scale": 100})
    )
    third = await insert_symbol(
        backend, "switch_single", at=(2000, 0), config=config_from({"scale": 100})
    )
    assert second["block_name"] != first["block_name"]
    assert second["defined"] is True
    assert third["block_name"] == second["block_name"]
    assert third["defined"] is False


@pytest.mark.asyncio
async def test_line_length_is_reported_in_mm_for_a_metre_drawing(backend):
    cfg = config_from({"units": "m", "scale": 0.05})
    result = await draw_line(backend, {"x": 0, "y": 0}, {"x": 1, "y": 0}, config=cfg)
    assert result["length"] == pytest.approx(1.0)
    assert result["length_mm"] == pytest.approx(1000.0)
    assert result["units"] == "m"


@pytest.mark.asyncio
async def test_shared_layer_names_are_only_created_once(backend, monkeypatch):
    cfg = config_from({key: "SHARED" for key in ROLE_CONFIG_KEY.values()})
    calls = []
    real_create = backend.layer_create

    async def counted_create(**kwargs):
        calls.append(kwargs["name"])
        return await real_create(**kwargs)

    monkeypatch.setattr(backend, "layer_create", counted_create)
    created = await ensure_layers(backend, cfg)
    assert calls == ["SHARED"]
    assert created == {"SHARED": True}
