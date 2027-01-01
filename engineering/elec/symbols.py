"""The electrical symbol catalogue: authored outlines in, real blocks out.

Same pattern as ``engineering.arch.catalogue`` and ``engineering.pid.symbols``:
each item is a plan symbol drawn from typed primitives in block-local
millimetres, and :func:`block_spec` turns it into the primitives and the TAG
ATTDEF ``block_define`` takes. The block is a **real block** (not a group of
loose entities), so a count or a data extract can read every symbol's TAG.

Sizes are **paper millimetres times the plot scale**: the geometry below is
authored for a 5 mm symbol and multiplied by ``symbol_paper_mm / 5``, so at
1:50 a 5 mm switch is 250 drawing units and reads 5 mm on the printed sheet.
That is this repository's declared drafting size (see ``DRAFTING_BASIS``), not
a standards value - no standard fixes a switch symbol's diameter.

Families, the Turkish application practice the package ships with:

* ``switch`` - tek kutuplu, çift kutuplu, komütatör, çapraz anahtar
* ``socket`` - topraklı priz, trifaze priz, UPS prizi
* ``luminaire`` - tavan, duvar, projectör, acil aydınlatma
* ``box`` - buat (yuvarlak), kare buat
* ``panel`` - ana dağıtım tablosu, tali dağıtım tablosu
* ``low_current`` - telefon, data, TV, kamera, yangın alarm butonu,
  duman dedektörü, siren

Every symbol carries one invisible TAG attribute whose default is the symbol
name, so an inserted block names itself without the caller typing a tag.
"""

from __future__ import annotations

import difflib
from typing import NamedTuple

from engineering.elec.config import DEFAULT_CONFIG, ElecConfig

#: The one ATTDEF every catalogue block carries.
TAG_ATTR = "TAG"

FAMILIES: tuple[str, ...] = (
    "switch",
    "socket",
    "luminaire",
    "box",
    "panel",
    "low_current",
)

#: The block-local frame: the origin is the symbol's centre, and the geometry
#: is authored for a 5 mm symbol (``BASE_MM``), then scaled by
#: ``symbol_paper_mm / BASE_MM`` so the printed size follows the configuration.
BASE_MM = 5.0


# -- block_define spec helpers (block-local mm, layer 0) ---------------------


def _line(x1: float, y1: float, x2: float, y2: float) -> dict:
    return {
        "type": "line",
        "x1": float(x1),
        "y1": float(y1),
        "x2": float(x2),
        "y2": float(y2),
        "layer": "0",
    }


def _circle(cx: float, cy: float, r: float) -> dict:
    return {"type": "circle", "cx": float(cx), "cy": float(cy), "r": float(r), "layer": "0"}


def _arc(cx: float, cy: float, r: float, start_deg: float, end_deg: float) -> dict:
    return {
        "type": "arc",
        "cx": float(cx),
        "cy": float(cy),
        "r": float(r),
        "start_deg": float(start_deg),
        "end_deg": float(end_deg),
        "layer": "0",
    }


def _poly(points, closed: bool) -> dict:
    return {
        "type": "polyline",
        "points": [[float(x), float(y)] for x, y in points],
        "closed": bool(closed),
        "layer": "0",
    }


def _rect(x0: float, y0: float, x1: float, y1: float) -> dict:
    return _poly(((x0, y0), (x1, y0), (x1, y1), (x0, y1)), True)


def _text(text: str, x: float, y: float, height: float) -> dict:
    return {
        "type": "text",
        "text": text,
        "x": float(x),
        "y": float(y),
        "height": float(height),
        "layer": "0",
    }


class Symbol(NamedTuple):
    name: str
    family: str
    role: str
    label_en: str
    label_tr: str
    #: Block-local primitives at the 5 mm base size, before the scale factor.
    entities: tuple[dict, ...]


def _switch_lever(kind: str) -> tuple[dict, ...]:
    """A switch is a small circle with its lever; the lever count/type varies."""
    if kind == "single":
        return (_circle(0, 0, 2.5), _line(0, 0, 3.5, 3.5))
    if kind == "double":
        return (_circle(0, 0, 2.5), _line(0, 0, 3.5, 3.5), _line(-1.0, 1.0, 2.5, 4.5))
    if kind == "commutator":
        return (_circle(0, 0, 2.5), _line(0, 0, 3.5, 3.5), _line(0, 0, 3.5, -3.5))
    # crossover (çapraz anahtar): a circle with a cross through it
    return (_circle(0, 0, 2.5), _line(-3.0, 3.0, 3.0, -3.0), _line(-3.0, -3.0, 3.0, 3.0))


def _socket_shell() -> tuple[dict, ...]:
    """A socket-outlet is a semicircle on its diameter, the common plan symbol."""
    return (_arc(0, 0, 2.5, 0.0, 180.0), _line(-2.5, 0.0, 2.5, 0.0))


SYMBOLS: tuple[Symbol, ...] = (
    # -- switches -----------------------------------------------------------
    Symbol(
        "switch_single",
        "switch",
        "switch",
        "single-pole switch",
        "tek kutuplu anahtar",
        _switch_lever("single"),
    ),
    Symbol(
        "switch_double",
        "switch",
        "switch",
        "double-pole switch",
        "çift kutuplu anahtar",
        _switch_lever("double"),
    ),
    Symbol(
        "switch_commutator",
        "switch",
        "switch",
        "commutator switch",
        "komütatör",
        _switch_lever("commutator"),
    ),
    Symbol(
        "switch_crossover",
        "switch",
        "switch",
        "crossover switch",
        "çapraz anahtar",
        _switch_lever("crossover"),
    ),
    # -- sockets ----------------------------------------------------------
    Symbol(
        "socket_grounded",
        "socket",
        "socket",
        "socket-outlet, earth",
        "topraklı priz",
        _socket_shell()
        + (
            _line(-1.5, -3.2, 1.5, -3.2),
            _line(-1.0, -4.1, 1.0, -4.1),
            _line(-0.5, -5.0, 0.5, -5.0),
        ),
    ),
    Symbol(
        "socket_three_phase",
        "socket",
        "socket",
        "three-phase socket",
        "trifaze priz",
        _socket_shell() + (_text("3~", -1.6, -2.8, 2.2),),
    ),
    Symbol(
        "socket_ups",
        "socket",
        "socket",
        "UPS socket-outlet",
        "UPS prizi",
        _socket_shell() + (_text("UPS", -2.4, -2.8, 1.8),),
    ),
    # -- luminaires -------------------------------------------------------
    Symbol(
        "luminaire_ceiling",
        "luminaire",
        "luminaire",
        "ceiling luminaire",
        "tavan armatürü",
        (_circle(0, 0, 2.5), _line(-1.8, 1.8, 1.8, -1.8), _line(-1.8, -1.8, 1.8, 1.8)),
    ),
    Symbol(
        "luminaire_wall",
        "luminaire",
        "luminaire",
        "wall luminaire",
        "duvar armatürü",
        (_arc(0, 0, 2.5, 0.0, 180.0), _line(-2.5, 0.0, 2.5, 0.0)),
    ),
    Symbol(
        "luminaire_floodlight",
        "luminaire",
        "luminaire",
        "floodlight",
        "projectör",
        (
            _poly(((-2.5, -2.0), (2.5, -2.0), (0.0, 2.5)), True),
            _line(-0.8, -2.0, -0.8, -3.2),
            _line(0.8, -2.0, 0.8, -3.2),
        ),
    ),
    Symbol(
        "luminaire_emergency",
        "luminaire",
        "luminaire",
        "emergency luminaire",
        "acil aydınlatma armatürü",
        (_circle(0, 0, 2.5), _text("E", -1.4, -1.4, 2.8)),
    ),
    # -- junction boxes ---------------------------------------------------
    Symbol("box_round", "box", "box", "junction box, round", "buat", (_circle(0, 0, 2.5),)),
    Symbol(
        "box_square",
        "box",
        "box",
        "junction box, square",
        "kare buat",
        (_rect(-2.5, -2.5, 2.5, 2.5),),
    ),
    # -- distribution boards ---------------------------------------------
    Symbol(
        "panel_main",
        "panel",
        "panel",
        "main distribution board",
        "ana dağıtım tablosu",
        (_rect(-5.0, -3.0, 5.0, 3.0), _line(-5.0, 0.0, 5.0, 0.0)),
    ),
    Symbol(
        "panel_sub",
        "panel",
        "panel",
        "sub-distribution board",
        "tali dağıtım tablosu",
        (_rect(-4.0, -2.5, 4.0, 2.5), _line(-4.0, 0.0, 4.0, 0.0)),
    ),
    # -- extra-low-current (zayıf akım) -----------------------------------
    Symbol(
        "lc_telephone",
        "low_current",
        "low_current",
        "telephone outlet",
        "telefon prizi",
        (_rect(-2.5, -2.5, 2.5, 2.5), _text("T", -1.1, -1.4, 2.8)),
    ),
    Symbol(
        "lc_data",
        "low_current",
        "low_current",
        "data outlet",
        "data prizi",
        (_rect(-2.5, -2.5, 2.5, 2.5), _text("D", -1.1, -1.4, 2.8)),
    ),
    Symbol(
        "lc_tv",
        "low_current",
        "low_current",
        "TV outlet",
        "TV prizi",
        (_circle(0, 0, 2.5), _text("TV", -1.6, -1.1, 2.2)),
    ),
    Symbol(
        "lc_camera",
        "low_current",
        "low_current",
        "camera",
        "kamera",
        (_poly(((-2.5, -2.0), (2.5, -2.0), (0.0, 2.5)), True), _text("K", -1.0, -1.9, 2.2)),
    ),
    Symbol(
        "lc_fire_button",
        "low_current",
        "low_current",
        "fire alarm call point",
        "yangın alarm butonu",
        (_rect(-2.5, -2.5, 2.5, 2.5), _text("F", -1.1, -1.4, 2.8)),
    ),
    Symbol(
        "lc_smoke_detector",
        "low_current",
        "low_current",
        "smoke detector",
        "duman dedektörü",
        (_circle(0, 0, 2.5), _text("SD", -1.8, -1.1, 2.0)),
    ),
    Symbol(
        "lc_siren",
        "low_current",
        "low_current",
        "sounder / siren",
        "siren",
        (_circle(0, 0, 2.5), _text("S", -1.1, -1.4, 2.8)),
    ),
)

SYMBOL_NAMES: tuple[str, ...] = tuple(symbol.name for symbol in SYMBOLS)
_BY_NAME: dict[str, Symbol] = {symbol.name: symbol for symbol in SYMBOLS}

#: Turkish letters folded to ASCII so "buzdolabi" style queries reach the
#: Turkish labels; shared with the architectural catalogue's convention.
_FOLD = str.maketrans(
    {"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"}
)


def _fold(text: str) -> str:
    return " ".join(str(text).replace("İ", "i").lower().translate(_FOLD).split())


def resolve(name: str) -> Symbol:
    """The catalogue item called ``name``, or a refusal with the nearest names."""
    key = "_".join(str(name).replace("-", " ").lower().split())
    symbol = _BY_NAME.get(key)
    if symbol is not None:
        return symbol
    close = difflib.get_close_matches(key, SYMBOL_NAMES, n=3, cutoff=0.4)
    hint = (
        f"nearest: {', '.join(close)}"
        if close
        else f"the catalogue holds {', '.join(SYMBOL_NAMES)}"
    )
    raise ValueError(f"elec catalogue: no symbol {name!r}; {hint}.")


def list_symbols(
    query: str | None = None, family: str | None = None, *, lang: str = "en"
) -> tuple[dict, ...]:
    """Every catalogue symbol, optionally filtered by words and family.

    ``family`` is one of :data:`FAMILIES`; ``query`` words must all occur in
    the symbol's name, family, English label or Turkish label, ignoring case
    and Turkish diacritics. ``lang`` picks the ``label`` column.
    """
    if lang not in ("en", "tr"):
        raise ValueError(f"lang must be 'en' or 'tr', got {lang!r}.")
    if family is not None and family not in FAMILIES:
        raise ValueError(f"family must be one of {', '.join(FAMILIES)}, got {family!r}.")
    words = _fold(query).split() if query else []
    rows: list[dict] = []
    for symbol in SYMBOLS:
        if family is not None and symbol.family != family:
            continue
        haystack = _fold(
            f"{symbol.name.replace('_', ' ')} {symbol.family} {symbol.label_en} {symbol.label_tr}"
        )
        if all(word in haystack for word in words):
            rows.append(
                {
                    "name": symbol.name,
                    "family": symbol.family,
                    "role": symbol.role,
                    "label": symbol.label_tr if lang == "tr" else symbol.label_en,
                    "label_en": symbol.label_en,
                    "label_tr": symbol.label_tr,
                    "block": f"ELEC_{symbol.name.upper()}",
                    "tag_attribute": TAG_ATTR,
                }
            )
    return tuple(rows)


def _scale(config: ElecConfig | None = None) -> float:
    """Paper mm -> drawing units at the configured plot scale."""
    cfg = config or DEFAULT_CONFIG
    return cfg.symbol_paper_mm / BASE_MM * cfg.scale


def _scaled(spec: dict, factor: float) -> dict:
    """One primitive with its lengths multiplied by ``factor``.

    Angles (``start_deg`` / ``end_deg``), flags (``closed``) and non-numeric
    keys (``type``, ``text``, ``layer``) are left alone.
    """
    out = dict(spec)
    kind = out.get("type")
    if kind == "line":
        for key in ("x1", "y1", "x2", "y2"):
            out[key] = float(out[key]) * factor
    elif kind == "circle":
        for key in ("cx", "cy", "r"):
            out[key] = float(out[key]) * factor
    elif kind == "arc":
        for key in ("cx", "cy", "r"):
            out[key] = float(out[key]) * factor
    elif kind == "polyline":
        out["points"] = [[float(x) * factor, float(y) * factor] for x, y in out["points"]]
    elif kind == "text":
        for key in ("x", "y", "height"):
            out[key] = float(out[key]) * factor
    return out


def block_spec(name: str, config: ElecConfig | None = None) -> dict:
    """The typed primitives and the TAG ATTDEF ``block_define`` takes.

    Returns ``{"name", "entities", "attdefs", "base_x", "base_y", "symbol",
    "family", "role", "labels"}``. An unknown name is refused with the nearest
    catalogue names before anything is built.
    """
    symbol = resolve(name)
    cfg = config or DEFAULT_CONFIG
    factor = _scale(cfg)
    entities = [_scaled(spec, factor) for spec in symbol.entities]
    return {
        "name": f"ELEC_{symbol.name.upper()}",
        "entities": entities,
        "attdefs": [
            {
                "tag": TAG_ATTR,
                "prompt": "Sembol etiketi",
                "default": symbol.name,
                "x": 0.0,
                "y": -4.5 * factor,
                "height": cfg.tag_height_mm * cfg.scale,
                "align": "middle_center",
                "invisible": True,
            }
        ],
        "base_x": 0.0,
        "base_y": 0.0,
        "symbol": symbol.name,
        "family": symbol.family,
        "role": symbol.role,
        "labels": {"en": symbol.label_en, "tr": symbol.label_tr},
    }
