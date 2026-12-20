"""Insert an electrical symbol as a real, tagged block.

:func:`insert_symbol` is the electrical counterpart of
``engineering.arch.catalogue.insert_item``: it defines ``ELEC_<NAME>`` once
from the catalogue's typed primitives, then inserts it on the role's layer
with the TAG attribute set. The block definition is idempotent - a second
insert of the same symbol reuses the definition and reports ``defined: False``.

The TAG attribute is the symbol's identity: a count, a data extract or the load
schedule can read ``TAG`` off every INSERT without parsing its name.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from engineering.elec.config import DEFAULT_CONFIG, ElecConfig
from engineering.elec.layers import ensure_layers, role_layer
from engineering.elec.symbols import TAG_ATTR, block_spec, resolve

if TYPE_CHECKING:
    from backends.base import AutoCADBackend

__all__ = ["insert_symbol", "TAG_ATTR"]


async def insert_symbol(
    backend: AutoCADBackend,
    name: str,
    *,
    at,
    rotation: float = 0.0,
    scale: float = 1.0,
    tag: str | None = None,
    config: ElecConfig | None = None,
    layer: str | None = None,
) -> dict:
    """Define ``ELEC_<NAME>`` once and insert it at ``at`` turned by ``rotation``.

    ``at`` is the WCS point the symbol's centre lands on; ``rotation`` is
    degrees CCW about it; ``scale`` is a uniform insert scale (default 1.0, the
    symbol already carrying the plot scale). ``tag`` overrides the TAG
    attribute's value (the symbol name is the default). ``layer`` overrides the
    role's configured layer.

    Refusals - an unknown symbol (with the nearest names), a non-finite
    coordinate / rotation / scale, or a non-positive scale - fire before any
    write.
    """
    spec = block_spec(name, config)
    cfg = config or DEFAULT_CONFIG
    try:
        x, y = float(at[0]), float(at[1])
    except (TypeError, IndexError, ValueError) as exc:
        raise ValueError(f"elec symbol: 'at' must be two numbers, got {at!r}.") from exc
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError(f"elec symbol: 'at' must be two finite numbers, got {at!r}.")
    angle = float(rotation)
    if not math.isfinite(angle):
        raise ValueError(f"elec symbol: rotation must be finite, got {rotation!r}.")
    factor = float(scale)
    if not math.isfinite(factor) or factor <= 0.0:
        raise ValueError(f"elec symbol: scale must be finite and positive, got {scale!r}.")

    target_layer = layer or role_layer(cfg, spec["role"])
    layers_created = await ensure_layers(backend, cfg)
    existing = {block.name.upper() for block in await backend.block_list()}
    defined = spec["name"].upper() not in existing
    if defined:
        await backend.block_define(
            spec["name"],
            spec["entities"],
            spec["attdefs"],
            spec["base_x"],
            spec["base_y"],
            False,
            False,
        )
    ref = await backend.block_insert(
        spec["name"],
        x,
        y,
        factor,
        factor,
        angle,
        {TAG_ATTR: tag or spec["symbol"]},
        target_layer,
    )
    return {
        "ok": True,
        "handle": ref.handle,
        "block_name": spec["name"],
        "defined": defined,
        "symbol": spec["symbol"],
        "family": spec["family"],
        "role": spec["role"],
        "labels": spec["labels"],
        "layer": target_layer,
        "layers_created": {k: v for k, v in layers_created.items() if v},
        "at": [x, y],
        "rotation": angle,
        "scale": factor,
        "tag": tag or spec["symbol"],
        "backend": backend.name,
    }
