"""The electrical symbol catalogue: authored outlines, search, real blocks.

Pure half first (the catalogue's shape, every block spec against the validator
the backend uses, the search in both languages, the refusals), then the insert
through the headless backend - the ``backend`` fixture in tests/conftest.py.
"""

from __future__ import annotations

import pytest

from backends.block_specs import validate_attdef_specs, validate_entity_specs
from engineering.elec.catalogue import insert_symbol
from engineering.elec.config import DEFAULT_CONFIG, ElecConfig, config_from
from engineering.elec.layers import role_layer
from engineering.elec.symbols import (
    BASE_MM,
    FAMILIES,
    SYMBOL_NAMES,
    SYMBOLS,
    TAG_ATTR,
    block_spec,
    list_symbols,
    resolve,
)


def test_the_catalogue_holds_the_six_families_the_task_names():
    assert len(SYMBOLS) == 22
    assert len(set(SYMBOL_NAMES)) == 22
    assert FAMILIES == ("switch", "socket", "luminaire", "box", "panel", "low_current")
    assert {s.family for s in SYMBOLS} == set(FAMILIES)
    for name in SYMBOL_NAMES:
        assert name == name.lower() and " " not in name


def test_every_symbol_the_task_lists_is_present():
    assert {
        "switch_single",
        "switch_double",
        "switch_commutator",
        "switch_crossover",
        "socket_grounded",
        "socket_three_phase",
        "socket_ups",
        "luminaire_ceiling",
        "luminaire_wall",
        "luminaire_floodlight",
        "luminaire_emergency",
        "box_round",
        "box_square",
        "panel_main",
        "panel_sub",
        "lc_telephone",
        "lc_data",
        "lc_tv",
        "lc_camera",
        "lc_fire_button",
        "lc_smoke_detector",
        "lc_siren",
    } == set(SYMBOL_NAMES)


@pytest.mark.parametrize("name", SYMBOL_NAMES)
def test_every_block_spec_passes_the_backend_validator(name):
    spec = block_spec(name)
    validate_entity_specs(spec["entities"])
    validate_attdef_specs(spec["attdefs"])
    assert spec["attdefs"][0]["tag"] == TAG_ATTR
    assert spec["name"] == f"ELEC_{name.upper()}"


@pytest.mark.parametrize("name", SYMBOL_NAMES)
def test_symbol_geometry_follows_the_configured_scale(name):
    """At 1:50 a 5 mm symbol is 250 units; the symbol paper size is configurable."""
    spec = block_spec(name, DEFAULT_CONFIG)
    factor = DEFAULT_CONFIG.symbol_paper_mm / BASE_MM * DEFAULT_CONFIG.scale
    assert factor == 50.0
    circles = [e for e in spec["entities"] if e["type"] == "circle"]
    if circles:
        # every circle is the base 2.5 mm radius scaled
        assert all(abs(c["r"] - 2.5 * factor) < 1e-9 for c in circles)
    bigger = block_spec(name, config_from({"scale": 100.0, "symbol_paper_mm": 5.0}))
    if circles:
        # 1:100 doubles the drawing units: 2.5 mm base -> 250
        assert all(abs(c["r"] - 250.0) < 1e-9 for c in bigger["entities"] if c["type"] == "circle")


def test_search_matches_turkish_and_english_and_refuses_a_bad_family():
    assert {row["name"] for row in list_symbols("topraklı")} == {"socket_grounded"}
    assert {row["name"] for row in list_symbols("priz", lang="tr")} >= {
        "socket_grounded",
        "socket_three_phase",
        "socket_ups",
        "lc_telephone",
    }
    # "komütatör" is its own Turkish word, so it is searched by that
    assert {row["name"] for row in list_symbols("anahtar")} == {
        "switch_single",
        "switch_double",
        "switch_crossover",
    }
    assert {row["name"] for row in list_symbols("komütatör")} == {"switch_commutator"}
    assert {row["name"] for row in list_symbols("komutator")} == {"switch_commutator"}
    assert {row["name"] for row in list_symbols(family="low_current")} == {
        "lc_telephone",
        "lc_data",
        "lc_tv",
        "lc_camera",
        "lc_fire_button",
        "lc_smoke_detector",
        "lc_siren",
    }
    with pytest.raises(ValueError, match="family must be one of"):
        list_symbols(family="plumbing")
    with pytest.raises(ValueError, match="lang must be"):
        list_symbols(lang="de")


def test_resolve_refuses_with_the_nearest_names():
    assert resolve("switch_single").name == "switch_single"
    assert resolve("switch-single").name == "switch_single"
    with pytest.raises(ValueError, match="nearest:"):
        resolve("switch_singel")


def test_config_from_refuses_unknown_keys_and_non_positive_numbers():
    assert config_from({"scale": 100.0}).scale == 100.0
    assert config_from({"layer_socket": "X-SOCK"}).layer_socket == "X-SOCK"
    with pytest.raises(ValueError, match="unknown key"):
        config_from({"scle": 50.0})
    with pytest.raises(ValueError, match="greater than zero"):
        config_from({"scale": 0.0})
    with pytest.raises(ValueError, match="finite"):
        config_from({"scale": float("inf")})


@pytest.mark.asyncio
async def test_insert_defines_the_block_once_and_sets_the_tag(backend):
    first = await insert_symbol(backend, "switch_single", at=(1000.0, 2000.0))
    assert first["ok"] is True
    assert first["defined"] is True
    assert first["block_name"] == "ELEC_SWITCH_SINGLE"
    assert first["layer"] == role_layer(DEFAULT_CONFIG, "switch")
    assert first["tag"] == "switch_single"
    assert first["handle"]
    attrs = await backend.block_get_attributes(first["handle"])
    assert attrs[TAG_ATTR] == "switch_single"

    second = await insert_symbol(
        backend, "switch_single", at=(2000.0, 2000.0), tag="S1", rotation=90.0
    )
    assert second["defined"] is False
    assert second["tag"] == "S1"
    assert (await backend.block_get_attributes(second["handle"]))[TAG_ATTR] == "S1"
    # the definition is one block, not two
    names = {block.name.upper() for block in await backend.block_list()}
    assert "ELEC_SWITCH_SINGLE" in names
    assert len([n for n in names if n == "ELEC_SWITCH_SINGLE"]) == 1


@pytest.mark.asyncio
async def test_insert_refusals_fire_before_any_write(backend):
    before = {block.name for block in await backend.block_list()}
    with pytest.raises(ValueError, match="nearest:"):
        await insert_symbol(backend, "swich_single", at=(0.0, 0.0))
    with pytest.raises(ValueError, match="finite"):
        await insert_symbol(backend, "switch_single", at=(float("nan"), 0.0))
    with pytest.raises(ValueError, match="scale must be"):
        await insert_symbol(backend, "switch_single", at=(0.0, 0.0), scale=0.0)
    after = {block.name for block in await backend.block_list()}
    assert before == after


@pytest.mark.asyncio
async def test_every_symbol_inserts_as_a_block_on_its_role_layer(backend):
    for index, name in enumerate(SYMBOL_NAMES):
        result = await insert_symbol(backend, name, at=(index * 1000.0, 0.0))
        assert result["ok"] is True, name
        assert result["layer"] == role_layer(DEFAULT_CONFIG, SYMBOLS[index].role)
