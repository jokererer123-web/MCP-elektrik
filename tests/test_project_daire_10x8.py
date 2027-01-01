"""Pure and file-level checks for the 10 x 8 m electrical example.

The example is a deliverable, not just illustrative Python. These tests cover
its geometry helpers, metre configuration and the two files that are easy to
break silently: the electrical-only DXF and the AutoLISP writer.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import ezdxf
import pytest

from engineering.elec.config import config_from, length_to_drawing

PROJECT = Path(__file__).parents[1] / "projeler" / "daire-10x8-elektrik"
SPEC = importlib.util.spec_from_file_location("daire_10x8_uret", PROJECT / "uret.py")
uret = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(uret)


def _balanced_lisp(source: str) -> bool:
    """Check parentheses while ignoring strings and semicolon comments."""
    depth = 0
    in_string = False
    escaped = False
    comment = False
    for char in source:
        if comment:
            if char == "\n":
                comment = False
            continue
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == ";":
            comment = True
        elif char == '"':
            in_string = True
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0 and not in_string


def test_spans_clamps_overlapping_gaps_and_trim_refuses_degenerate_lines():
    assert list(uret.spans(0, 10, [(-5, 2), (3, 5), (4, 8), (20, 30)])) == [
        (2, 3),
        (8, 10),
    ]
    assert list(uret.spans(0, 5, [(1, 4), (2, 3)])) == [(0, 1), (4, 5)]
    with pytest.raises(ValueError, match="distinct"):
        uret.trim((0, 0), (0, 0))
    with pytest.raises(ValueError, match="too short"):
        uret.trim((0, 0), (1, 0), 0.6)


def test_example_uses_metre_units_without_changing_the_mm_storage():
    cfg = config_from(uret.CFG)
    assert cfg.units == "m"
    assert cfg.switch_height_mm == pytest.approx(1100.0)
    assert length_to_drawing(cfg, cfg.switch_height_mm) == pytest.approx(1.10)
    assert length_to_drawing(cfg, cfg.socket_wall_spacing_mm) == pytest.approx(3.0)


def test_lisp_unicode_escape_keeps_the_autolisp_escape_layer():
    # AutoLISP source needs two backslashes: its reader turns them into the
    # single backslash that DXF's \\U+XXXX notation requires at entmake time.
    assert uret._s("ZİL") == '"Z' + "\\\\" + 'U+0130L"'
    assert "\\\\" in uret._s("Aydınlatma")


def test_electrical_only_removes_reference_entities_and_layer_records(tmp_path):
    source = tmp_path / "full.dxf"
    target = tmp_path / "electrical.dxf"
    doc = ezdxf.new()
    for name in ("DUVAR", "ELEKTRIK", "ELEKTRIK-HAT"):
        doc.layers.add(name)
    doc.modelspace().add_line((0, 0), (1, 1), dxfattribs={"layer": "DUVAR"})
    doc.modelspace().add_line((0, 0), (1, 0), dxfattribs={"layer": "ELEKTRIK"})
    doc.modelspace().add_line((0, 1), (1, 1), dxfattribs={"layer": "ELEKTRIK-HAT"})
    doc.saveas(source)

    uret.write_electrical_only(source, target)
    result = ezdxf.readfile(target)
    assert {entity.dxf.layer for entity in result.modelspace()} == {
        "ELEKTRIK",
        "ELEKTRIK-HAT",
    }
    assert "DUVAR" not in {layer.dxf.name for layer in result.layers}


def test_lisp_namespaces_blocks_and_writes_balanced_forms(tmp_path):
    doc = ezdxf.new()
    doc.layers.add("ELEKTRIK")
    doc.layers.add("ELEKTRIK-HAT")
    block = doc.blocks.new("ELEC_SWITCH_SINGLE")
    block.add_line((0, 0), (1, 1))
    doc.modelspace().add_blockref("ELEC_SWITCH_SINGLE", (2, 3))
    doc.modelspace().add_line((0, 0), (1, 0), dxfattribs={"layer": "ELEKTRIK"})
    output = tmp_path / "elektrik_ciz.lsp"

    uret.write_lisp(doc, output)
    source = output.read_text(encoding="ascii")
    assert "ELEKCIZ_10X8_ELEC_SWITCH_SINGLE" in source
    assert '(tblsearch "BLOCK" "ELEC_SWITCH_SINGLE")' not in source
    assert '(tblsearch "BLOCK" "ELEKCIZ_10X8_ELEC_SWITCH_SINGLE")' in source
    assert '(tblsearch "BLOCK" "ELEKCIZ_10X8_MARKER")' in source
    assert 'ssget "_X"' not in source.split("(defun c:ELEKCIZ", 1)[0]
    assert _balanced_lisp(source)

    # A lines-only document still gets the dedicated repeat marker and a
    # non-printing Defpoints INSERT, without requiring a symbol block.
    lines_doc = ezdxf.new()
    lines_doc.modelspace().add_line((0, 0), (1, 0), dxfattribs={"layer": "ELEKTRIK"})
    uret.write_lisp(lines_doc, output)
    lines_source = output.read_text(encoding="ascii")
    assert '(2 . "ELEKCIZ_10X8_MARKER")' in lines_source
    assert '(8 . "Defpoints")' in lines_source
    assert _balanced_lisp(lines_source)


def test_committed_electrical_dxf_contains_only_electrical_layers():
    path = PROJECT / "elektrik_katmanlari.dxf"
    if not path.exists():
        pytest.skip("generated example deliverable is not present")
    doc = ezdxf.readfile(path)
    assert {entity.dxf.layer for entity in doc.modelspace()} <= {"ELEKTRIK", "ELEKTRIK-HAT"}
    assert "DUVAR" not in {layer.dxf.name for layer in doc.layers}
