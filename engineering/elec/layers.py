"""The ``elec`` layer set and the role -> layer map every electrical module uses.

Names follow the same ISO 13567 field order the ``arch`` and ``mech`` sets use
(agent ``E`` = electrical, element, presentation ``E`` element graphics /
``T`` text, status ``N`` new), and every name comes from
:class:`engineering.elec.config.ElecConfig` - no module hardcodes a layer.

Lineweights are ISO 128 values (0.13 / 0.18 / 0.25 / 0.35 / 0.50). Colours are
a repository convention: ISO 13567 fixes names, not colours.

``role_layer`` is the one place a role becomes a layer name, so a workplace can
rename every electrical layer by editing the configuration file.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from engineering.elec.config import DEFAULT_CONFIG, ElecConfig

if TYPE_CHECKING:
    from backends.base import AutoCADBackend

#: Role -> the configuration key that names its layer. One role, one key.
ROLE_CONFIG_KEY: dict[str, str] = {
    "switch": "layer_switch",
    "socket": "layer_socket",
    "luminaire": "layer_luminaire",
    "box": "layer_box",
    "panel": "layer_panel",
    "low_current": "layer_low_current",
    "control_line": "layer_control_line",
    "circuit_line": "layer_circuit_line",
    "low_current_line": "layer_low_current_line",
    "text": "layer_text",
    "symbol": "layer_symbol",
}

#: (role, colour, linetype, lineweight mm, description) for the layer set.
#: The name itself is filled from the configuration.
_LAYER_ROWS: tuple[tuple[str, int, str, float, str], ...] = (
    ("switch", 3, "Continuous", 0.25, "Electrical / switches / new"),
    ("socket", 3, "Continuous", 0.25, "Electrical / socket-outlets / new"),
    ("luminaire", 2, "Continuous", 0.25, "Electrical / luminaires / new"),
    ("box", 4, "Continuous", 0.18, "Electrical / junction boxes / new"),
    ("panel", 1, "Continuous", 0.35, "Electrical / distribution boards / new"),
    ("low_current", 6, "Continuous", 0.18, "Electrical / extra-low-current devices / new"),
    ("control_line", 4, "DASHED", 0.18, "Electrical / switch-luminaire control / new"),
    ("circuit_line", 3, "Continuous", 0.25, "Electrical / final circuit lines / new"),
    ("low_current_line", 6, "DASHED", 0.18, "Electrical / extra-low-current lines / new"),
    ("text", 7, "Continuous", 0.25, "Electrical / labels and tags / new"),
    ("symbol", 7, "Continuous", 0.25, "Electrical / symbols and marks / new"),
)


def role_layer(config: ElecConfig | None = None, role: str = "") -> str:
    """The layer name for ``role`` under ``config``.

    Refuses an unknown role with the list, so a typo cannot silently draw on a
    wrong layer.
    """
    cfg = config or DEFAULT_CONFIG
    key = ROLE_CONFIG_KEY.get(role)
    if key is None:
        raise ValueError(
            f"elec layer: unknown role {role!r}; roles are {', '.join(ROLE_CONFIG_KEY)}."
        )
    return getattr(cfg, key)


def layer_defs(config: ElecConfig | None = None) -> list[tuple[str, int, str, float, str]]:
    """The layer rows ``apply_layer_set`` takes, names from ``config``."""
    cfg = config or DEFAULT_CONFIG
    return [
        (role_layer(cfg, role), color, linetype, lineweight, description)
        for role, color, linetype, lineweight, description in _LAYER_ROWS
    ]


def layer_map(config: ElecConfig | None = None) -> dict[str, tuple[int, str, float]]:
    """name -> (colour, linetype, lineweight), what a missing layer is made with."""
    return {
        name: (color, linetype, lineweight)
        for name, color, linetype, lineweight, _d in layer_defs(config)
    }


async def ensure_layers(
    backend: AutoCADBackend, config: ElecConfig | None = None
) -> dict[str, bool]:
    """Create every electrical layer the drawing lacks, from the configuration.

    Returns ``{layer_name: created}``; a layer already present is ``False``.
    """
    cfg = config or DEFAULT_CONFIG
    existing = {layer.name.lower() for layer in await backend.layer_list()}
    created: dict[str, bool] = {}
    for name, color, linetype, lineweight, _d in layer_defs(cfg):
        if name.lower() in existing:
            # Several roles may deliberately share one workplace layer.  Keep
            # the first creation verdict instead of trying to create that name
            # again for the next role (live AutoCAD rejects the duplicate).
            created.setdefault(name, False)
            continue
        await backend.layer_create(name=name, color=color, linetype=linetype, lineweight=lineweight)
        created[name] = True
        # Update the snapshot as well as the backend: duplicate role names in
        # one configuration must not cause a second create call.
        existing.add(name.lower())
    return created
