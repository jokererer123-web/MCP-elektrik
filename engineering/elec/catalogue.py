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

import hashlib
import inspect
import json
import math
from typing import TYPE_CHECKING

from engineering.elec.config import DEFAULT_CONFIG, ElecConfig
from engineering.elec.layers import ensure_layers, role_layer
from engineering.elec.symbols import TAG_ATTR, block_spec

if TYPE_CHECKING:
    from backends.base import AutoCADBackend

__all__ = ["insert_symbol", "TAG_ATTR"]

_FINGERPRINT_DESCRIPTION = "ACADMCP_ELEC_SHA256:"


def _fingerprint(spec: dict) -> str:
    """A stable identity for the geometry and ATTDEFs of one block spec."""
    payload = {key: spec[key] for key in ("entities", "attdefs", "base_x", "base_y")}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _document_scope(backend: AutoCADBackend) -> str:
    """A best-effort identity for the active drawing, not just the backend object."""
    try:
        identity = backend.document_identity()
        document_id = identity.get("document_id") if isinstance(identity, dict) else None
        if document_id:
            return f"document:{document_id}"
    except (AttributeError, TypeError, ValueError):
        pass
    try:
        document = getattr(backend, "_doc", None)
    except (AttributeError, TypeError, ValueError):
        document = None
    if document is not None:
        return f"object:{id(document)}"
    return f"session:{id(backend)}"


def _fingerprint_registry(backend: AutoCADBackend) -> dict[str, str] | None:
    """Keep definitions made for this drawing in this backend session.

    The generic backend contract only exposes block counts, not geometry. The
    registry is therefore scoped by document identity when possible: a verdict
    from drawing A must never authorize reusing a same-named block in drawing B.
    Persistent block metadata, when supported, is the cross-session fallback.
    """
    try:
        registry = getattr(backend, "_elec_block_fingerprints", None)
        if registry is None:
            registry = {}
            backend._elec_block_fingerprints = registry
        return registry.setdefault(_document_scope(backend), {})
    except (AttributeError, TypeError):
        return None


def _metadata_fingerprint(block) -> str | None:
    description = getattr(block, "description", "") or ""
    if not description.startswith(_FINGERPRINT_DESCRIPTION):
        return None
    return description[len(_FINGERPRINT_DESCRIPTION) :]


def _recorded_fingerprints(block, registry: dict[str, str] | None, name: str) -> set[str]:
    """All known identities for a block; conflicting records never match."""
    records: set[str] = set()
    if registry is not None and name in registry:
        records.add(registry[name])
    if block is not None:
        recorded = _metadata_fingerprint(block)
        if recorded:
            records.add(recorded)
    return records


async def _define_block(backend: AutoCADBackend, block_name: str, spec: dict, fingerprint: str):
    """Define a block and, on backends that support it, persist its identity."""
    kwargs: dict[str, str] = {}
    try:
        parameters = inspect.signature(backend.block_define).parameters
    except (TypeError, ValueError):
        parameters = {}
    # Keep compatibility with third-party backends implementing the older
    # signature.  The real ezdxf and COM backends have an explicit parameter.
    if "description" in parameters:
        kwargs["description"] = _FINGERPRINT_DESCRIPTION + fingerprint
    return await backend.block_define(
        block_name,
        spec["entities"],
        spec["attdefs"],
        spec["base_x"],
        spec["base_y"],
        False,
        False,
        **kwargs,
    )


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
    block_rows = await backend.block_list()
    existing = {block.name.upper(): block for block in block_rows}
    fingerprint = _fingerprint(spec)
    registry = _fingerprint_registry(backend)
    canonical = spec["name"].upper()
    block_name = spec["name"]
    defined = canonical not in existing

    def matches(name: str) -> bool:
        # A registry value and saved metadata must agree.  If somebody changed
        # one without the other, treating the block as verified would be unsafe.
        return _recorded_fingerprints(existing.get(name), registry, name) == {fingerprint}

    if not defined and not matches(canonical):
        # A same-named block may have been authored by another office or by an
        # older scale. Never overwrite it or silently insert the wrong geometry:
        # use a deterministic, geometry-specific block name instead.
        block_name = f"{spec['name']}__{fingerprint[:12]}".upper()
        candidate = block_name.upper()
        if candidate in existing:
            if not matches(candidate):
                raise ValueError(
                    f"elec symbol: block {candidate!r} already exists with unknown or "
                    "conflicting geometry; refusing to reuse it. Rename or remove that "
                    "block first."
                )
            defined = False
        else:
            defined = True

    # Refuse an unknown same-named block before creating any missing layers.
    layers_created = await ensure_layers(backend, cfg)
    if defined:
        await _define_block(backend, block_name, spec, fingerprint)
    if registry is not None:
        registry[block_name.upper()] = fingerprint
    ref = await backend.block_insert(
        block_name,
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
        "block_name": block_name,
        "requested_block_name": spec["name"],
        "geometry_fingerprint": fingerprint,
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
