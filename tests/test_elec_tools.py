"""The six `elec_*` tools through a real MCP client.

One working example per tool - the task's "her araç için test ve çalışan bir
örnek" - plus the refusals. The client fixture mirrors tests/test_arch_symbol_tools.py:
a headless backend and a fresh drawing.
"""

from __future__ import annotations

import pytest
import pytest_asyncio
from fastmcp import Client
from fastmcp.exceptions import ToolError

import server
from engineering.elec.layers import role_layer

pytestmark = pytest.mark.asyncio

SQUARE = [[0.0, 0.0], [4000.0, 0.0], [4000.0, 4000.0], [0.0, 4000.0]]


@pytest_asyncio.fixture
async def client(monkeypatch):
    monkeypatch.setenv("AUTOCAD_MCP_BACKEND", "ezdxf")
    async with Client(server.mcp) as connected:
        await connected.call_tool("drawing_new", {})
        yield connected


async def test_symbol_list_lists_the_catalogue_in_turkish(client):
    result = (await client.call_tool("elec_symbol_list", {"lang": "tr"})).structured_content
    assert result["count"] == 22
    assert result["families"] == ["switch", "socket", "luminaire", "box", "panel", "low_current"]
    assert any(
        row["name"] == "switch_single" and row["label"] == "tek kutuplu anahtar"
        for row in result["items"]
    )
    filtered = (
        await client.call_tool("elec_symbol_list", {"query": "topraklı"})
    ).structured_content
    assert [row["name"] for row in filtered["items"]] == ["socket_grounded"]


async def test_symbol_insert_defines_a_tagged_block(client):
    result = (
        await client.call_tool(
            "elec_symbol_insert",
            {"symbol": "socket_grounded", "x": 1000.0, "y": 2000.0, "tag": "P1"},
        )
    ).structured_content
    assert result["ok"] is True
    assert result["tag"] == "P1"
    assert result["layer"] == role_layer(None, "socket")
    attrs = (
        await client.call_tool("block_get_attributes", {"handle": result["handle"]})
    ).structured_content
    assert attrs.get("TAG") == "P1"


async def test_place_puts_a_switch_and_sockets_on_the_plan(client):
    result = (
        await client.call_tool(
            "elec_place",
            {
                "plan": {
                    "rooms": [
                        {
                            "name": "Salon",
                            "polygon": SQUARE,
                            "doors": [{"at": [2000.0, 0.0], "swing_deg": 90.0, "width": 900.0}],
                        }
                    ]
                }
            },
        )
    ).structured_content
    assert result["ok"] is True
    assert result["counts"]["doors"] == 1
    assert result["counts"]["placed"] == 7
    assert result["counts"]["omitted"] == 0


async def test_line_draw_routes_and_labels(client):
    result = (
        await client.call_tool(
            "elec_line_draw",
            {
                "from_": {"x": 0.0, "y": 0.0},
                "to": {"x": 3000.0, "y": 1000.0},
                "kind": "control",
                "label": "K1",
            },
        )
    ).structured_content
    assert result["ok"] is True
    assert result["layer"] == role_layer(None, "control_line")
    assert result["length_mm"] == pytest.approx(4000.0)
    assert result["label_handle"]


async def test_load_schedule_computes_and_draws_the_table(client):
    result = (
        await client.call_tool(
            "elec_load_schedule",
            {
                "circuits": [
                    {
                        "id": "A1",
                        "name": "Aydınlatma",
                        "kind": "lighting",
                        "power_w": 600.0,
                        "length_m": 15.0,
                    },
                    {
                        "id": "D1",
                        "name": "Priz",
                        "kind": "socket",
                        "power_w": 3000.0,
                        "length_m": 20.0,
                    },
                ],
                "at": [0.0, 0.0],
            },
        )
    ).structured_content
    assert result["ok"] is True
    assert result["totals"]["circuits"] == 2
    assert result["rows"][1]["section_mm2"] == 4.0
    assert result["table"]["row_count"] == 2
    assert result["table"]["headers"][0] == "Devre"


async def test_single_line_draws_the_board_and_branches(client):
    result = (
        await client.call_tool(
            "elec_single_line",
            {
                "spec": {
                    "panel": "P1",
                    "board": "panel_main",
                    "supply": {
                        "phase": "three",
                        "power_w": 20000.0,
                        "cos_phi": 0.9,
                        "length_m": 10.0,
                    },
                    "circuits": [
                        {
                            "id": "A1",
                            "name": "Aydınlatma",
                            "kind": "lighting",
                            "power_w": 600.0,
                            "length_m": 15.0,
                        },
                        {
                            "id": "D1",
                            "name": "Priz",
                            "kind": "socket",
                            "power_w": 3000.0,
                            "length_m": 20.0,
                        },
                    ],
                },
                "at": [0.0, 0.0],
            },
        )
    ).structured_content
    assert result["ok"] is True
    assert result["counts"] == {"circuits": 2, "branches": 2, "breakers": 3, "rcd": 1}
    assert result["consistent"] is True
    assert [row["id"] for row in result["circuits"]] == ["A1", "D1"]


async def test_refusals_are_tool_errors(client):
    with pytest.raises(ToolError, match="nearest:"):
        await client.call_tool("elec_symbol_insert", {"symbol": "swich_single", "x": 0.0, "y": 0.0})
    with pytest.raises(ToolError, match="kind must be one of"):
        await client.call_tool(
            "elec_line_draw",
            {"from_": {"x": 0.0, "y": 0.0}, "to": {"x": 1.0, "y": 1.0}, "kind": "power"},
        )
    with pytest.raises(ToolError, match="non-empty list"):
        await client.call_tool("elec_load_schedule", {"circuits": []})
    with pytest.raises(ToolError, match="'panel' is required"):
        await client.call_tool("elec_single_line", {"spec": {}, "at": [0.0, 0.0]})
    with pytest.raises(ToolError, match="scale must be a number"):
        await client.call_tool(
            "elec_symbol_insert",
            {"symbol": "switch_single", "x": 0.0, "y": 0.0, "config": {"scale": "50"}},
        )


async def test_config_type_errors_are_tool_errors(client, monkeypatch):
    def broken_config(_overrides):
        raise TypeError("malformed config")

    monkeypatch.setattr("engineering.elec.config.config_from", broken_config)
    calls = [
        ("elec_symbol_insert", {"symbol": "switch_single", "x": 0.0, "y": 0.0}),
        ("elec_place", {}),
        (
            "elec_line_draw",
            {"from_": {"x": 0.0, "y": 0.0}, "to": {"x": 1.0, "y": 1.0}},
        ),
        ("elec_load_schedule", {"circuits": []}),
        ("elec_single_line", {"spec": {}, "at": [0.0, 0.0]}),
    ]
    for tool, args in calls:
        with pytest.raises(ToolError, match="malformed config"):
            await client.call_tool(tool, args)
