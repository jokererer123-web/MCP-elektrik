"""10 x 8 m daire elektrik tesisatı: MCP `elec` araçlarıyla üretim.

Repo kökünden çalıştırın (ezdxf, fastmcp, matplotlib gerekir):

    python projeler/daire-10x8-elektrik/uret.py

Çıktılar bu klasöre yazılır:
  daire_elektrik.dxf        referans plan + ELEKTRIK + ELEKTRIK-HAT (kontrol için)
  elektrik_katmanlari.dxf   yalnız elektrik katmanları (0,0 noktasına INSERT edilir)
  elektrik_ciz.lsp          açık AutoCAD çizimine elektrik katmanlarını ekler (ELEKCIZ)
  onizleme.png              önizleme

Birim metredir. Plan (DUVAR/KAPI/PENCERE/YAZI) verilen koordinatlardan yeniden
kurulmuş bir referanstır; asıl çizimin yerine geçmez.
"""

from __future__ import annotations

import asyncio
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ELK, HAT = "ELEKTRIK", "ELEKTRIK-HAT"

# Çizim metre; elec config'i yerleşim uzunluklarını mm olarak saklar ve
# config_from, metre override'larını mm'ye çevirir. scale, kağıt mm başına
# çizim birimidir: 5 mm sembol x 1:50 = 0,25 m.
CFG = {
    "units": "m",
    "scale": 0.05,  # 5 mm sembol x 1:50 = 0,25 m
    "switch_height_mm": 1.10,
    "socket_height_mm": 0.30,
    **{
        f"layer_{role}": ELK
        for role in (
            "switch",
            "socket",
            "luminaire",
            "box",
            "panel",
            "low_current",
            "text",
            "symbol",
        )
    },
    **{f"layer_{role}": HAT for role in ("control_line", "circuit_line", "low_current_line")},
}

# -- cihazlar: (etiket, sembol, x, y, dönüş, devre) ------------------------------
# Priz dönüşü toprak işaretini duvara çevirir: güney 0, doğu 90, kuzey 180, batı 270.
LAMP, SW, SOCK = "luminaire_ceiling", "switch_single", "socket_grounded"
DEVICES = [
    ("L1", LAMP, 2.2, 1.9, 0, "D1"),  # yatak odası
    ("L2", LAMP, 5.5, 1.9, 0, "D1"),  # antre
    ("L3", LAMP, 8.3, 1.9, 0, "D1"),  # banyo
    ("L4", LAMP, 2.85, 5.7, 0, "D1"),  # salon
    ("L5", LAMP, 7.65, 5.7, 0, "D1"),  # mutfak
    ("A1", SW, 4.85, 0.475, 0, "D1"),  # ana kapı (antre)
    ("A2", SW, 3.925, 2.25, 90, "D1"),  # yatak odası kapısı
    ("A3", SW, 6.525, 1.55, 90, "D1"),  # banyo kapısı, antre tarafı
    ("A4", SW, 4.1, 3.875, 0, "D1"),  # salon kapısı
    ("A5", SW, 6.9, 3.875, 0, "D1"),  # mutfak kapısı
    ("P1", SOCK, 0.6, 6.25, 270, "D2"),  # salon, TV yanı
    ("P2", SOCK, 5.075, 4.95, 90, "D2"),
    ("P3", SOCK, 5.075, 6.7, 90, "D2"),
    ("P4", SOCK, 4.5, 7.4, 180, "D2"),
    ("P5", SOCK, 0.6, 0.85, 270, "D3"),  # yatak başı, ikili
    ("P6", SOCK, 0.6, 2.95, 270, "D3"),  # yatak başı, ikili
    ("P7", SOCK, 3.8, 1.2, 90, "D3"),  # yatağın karşısı
    ("P8", SOCK, 6.5, 7.4, 180, "D4"),  # tezgah
    ("P9", SOCK, 8.8, 7.4, 180, "D4"),
    ("P10", SOCK, 9.4, 6.75, 90, "D4"),
    ("P11", SOCK, 9.4, 4.95, 90, "D4"),
    ("P12", SOCK, 9.4, 5.85, 90, "D5"),  # ocak
    ("P13", SOCK, 9.4, 4.15, 90, "D6"),  # buzdolabı
    ("P14", SOCK, 7.15, 0.6, 0, "D7"),  # banyo
    ("P15", SOCK, 7.65, 0.6, 0, "D7"),
    ("P16", SOCK, 6.4, 0.8, 90, "D3"),  # antre
    ("TV1", "lc_tv", 0.475, 5.7, 0, None),
    ("PANO", "panel_main", 4.5, 0.9, 90, None),
]
BELL = (4.85, -0.2)  # zil butonu, ana kapının dışında, kol tarafı
DOUBLE = {"P5", "P6"}
# anahtar -> armatür (kumanda hattı)
CONTROL = [("A1", "L2"), ("A2", "L1"), ("A3", "L3"), ("A4", "L4"), ("A5", "L5")]

# -- devreler: ad, renk (ACI), panodan çıkan tek hat polylineleri -----------------
CIRCUITS = {
    "D1": (
        "Aydınlatma",
        30,
        [
            [(4.45, 1.15), (4.45, 1.9), (5.375, 1.9)],
            [(4.45, 1.9), (2.325, 1.9)],
            [(2.85, 1.9), (2.85, 5.575)],
            [(5.5, 1.775), (5.5, 1.35), (8.3, 1.35), (8.3, 1.775)],
            [(5.37, 1.9), (5.37, 5.7), (7.525, 5.7)],
        ],
    ),
    "D2": (
        "Salon prizleri",
        5,
        [
            [
                (4.36, 1.15),
                (4.36, 4.75),
                (4.85, 4.75),
                (4.85, 7.1),
                (0.95, 7.1),
                (0.95, 6.25),
                (0.725, 6.25),
            ],
            [(4.85, 4.95), (4.95, 4.95)],
            [(4.85, 6.7), (4.95, 6.7)],
            [(4.5, 7.1), (4.5, 7.275)],
        ],
    ),
    "D3": (
        "Yatak odası + antre prizleri",
        94,
        [
            [(4.35, 0.75), (0.95, 0.75), (0.95, 2.95), (0.725, 2.95)],
            [(0.95, 0.85), (0.725, 0.85)],
            [(3.5, 0.75), (3.5, 1.2), (3.675, 1.2)],
            [(4.65, 0.8), (6.275, 0.8)],
        ],
    ),
    "D4": (
        "Mutfak tezgah prizleri",
        6,
        [
            [(4.65, 1.1), (6.675, 1.1), (6.675, 7.1), (9.1, 7.1), (9.1, 4.95), (9.275, 4.95)],
            [(6.675, 7.1), (6.5, 7.1), (6.5, 7.275)],
            [(8.8, 7.1), (8.8, 7.275)],
            [(9.1, 6.75), (9.275, 6.75)],
        ],
    ),
    "D5": ("Ocak", 12, [[(4.6, 1.15), (4.6, 1.6), (5.6, 1.6), (5.6, 5.85), (9.275, 5.85)]]),
    "D6": (
        "Buzdolabı",
        140,
        [
            [
                (4.55, 1.15),
                (4.55, 1.7),
                (5.66, 1.7),
                (5.66, 4.7),
                (9.0, 4.7),
                (9.0, 4.15),
                (9.275, 4.15),
            ]
        ],
    ),
    "D7": (
        "Banyo prizleri (IP44)",
        200,
        [
            [(4.65, 1.0), (7.65, 1.0), (7.65, 0.725)],
            [(7.15, 1.0), (7.15, 0.725)],
        ],
    ),
}

# -- yazılar: (metin, x, y, devre rengi ya da None) -------------------------------
LABELS = [
    ("D1", 3.2, 1.94, "D1"),
    ("D2", 2.45, 7.14, "D2"),
    ("D3", 2.0, 0.79, "D3"),
    ("D3", 5.15, 0.86, "D3"),
    ("D4", 7.55, 7.14, "D4"),
    ("D5", 8.0, 5.89, "D5"),
    ("D6", 8.0, 4.74, "D6"),
    ("D7", 6.9, 1.04, "D7"),
    ("D2", 0.5, 6.42, None),
    ("D2", 4.9, 5.11, None),
    ("D2", 4.9, 6.86, None),
    ("D2", 4.66, 7.36, None),
    ("D3 2x", 0.36, 1.02, None),
    ("D3 2x", 0.36, 3.12, None),
    ("D3", 3.63, 1.36, None),
    ("D4", 6.66, 7.36, None),
    ("D4", 8.96, 7.36, None),
    ("D4", 9.2, 6.91, None),
    ("D4", 9.2, 5.11, None),
    ("D5 OCAK", 9.15, 6.01, None),
    ("D6 BUZD.", 9.15, 4.31, None),
    ("D7", 6.9, 0.76, None),
    ("D7", 7.72, 0.76, None),
    ("D3", 6.3, 0.54, None),
    ("PANO", 4.27, 0.47, None),
    ("ZİL", 4.45, -0.26, None),
]

# -- referans plan ---------------------------------------------------------------
H_FACES = [  # (y, x0, x1, boşluklar)
    (0.0, 0.0, 10.0, [(1.4, 2.6), (5.05, 5.95), (8.0, 8.6)]),
    (8.0, 0.0, 10.0, [(2.3, 3.5), (7.35, 7.95)]),
    (0.25, 0.25, 4.15, [(1.4, 2.6)]),
    (0.25, 4.25, 6.75, [(5.05, 5.95)]),
    (0.25, 6.85, 9.75, [(8.0, 8.6)]),
    (7.75, 0.25, 5.45, [(2.3, 3.5)]),
    (7.75, 5.55, 9.75, [(7.35, 7.95)]),
    (3.55, 0.25, 4.15, []),
    (3.55, 4.25, 6.75, [(4.4, 5.3), (5.7, 6.6)]),
    (3.55, 6.85, 9.75, []),
    (3.65, 0.25, 5.45, [(4.4, 5.3)]),
    (3.65, 5.55, 9.75, [(5.7, 6.6)]),
]
V_FACES = [  # (x, y0, y1, boşluklar)
    (0.0, 0.0, 8.0, []),
    (10.0, 0.0, 8.0, []),
    (0.25, 0.25, 3.55, []),
    (0.25, 3.65, 7.75, []),
    (9.75, 0.25, 3.55, []),
    (9.75, 3.65, 7.75, []),
    (4.15, 0.25, 3.55, [(2.5, 3.4)]),
    (4.25, 0.25, 3.55, [(2.5, 3.4)]),
    (6.75, 0.25, 3.55, [(1.8, 2.7)]),
    (6.85, 0.25, 3.55, [(1.8, 2.7)]),
    (5.45, 3.65, 7.75, []),
    (5.55, 3.65, 7.75, []),
]
# kapılar: (menteşe, kanat ucu, yay başlangıcı, yay bitişi). Menteşe yakın köşede.
DOORS = [
    ((5.95, 0.25), (5.95, 1.15), 90, 180),  # ana kapı
    ((4.15, 3.4), (3.25, 3.4), 180, 270),  # yatak odası
    ((6.85, 2.7), (7.75, 2.7), 270, 360),  # banyo
    ((5.3, 3.65), (5.3, 4.55), 90, 180),  # salon
    ((5.7, 3.65), (5.7, 4.55), 0, 90),  # mutfak
]
# (x0, x1, y0, y1) yatay duvarda, (y0, y1, x0, x1) düşey duvarda açıklık söveleri
H_OPENINGS = [(5.05, 5.95, 0.0, 0.25), (4.4, 5.3, 3.55, 3.65), (5.7, 6.6, 3.55, 3.65)]
V_OPENINGS = [(2.5, 3.4, 4.15, 4.25), (1.8, 2.7, 6.75, 6.85)]
WINDOWS = [(1.4, 2.6, 0.0), (8.0, 8.6, 0.0), (2.3, 3.5, 7.75), (7.35, 7.95, 7.75)]
ROOM_NAMES = [
    ("YATAK ODASI", 1.45, 2.35),
    ("ANTRE", 4.75, 2.85),
    ("BANYO", 7.7, 2.35),
    ("SALON", 1.6, 4.65),
    ("MUTFAK", 7.2, 6.35),
]


def spans(start: float, end: float, gaps: list[tuple[float, float]]):
    """[start, end] aralığının boşluklar dışındaki, sıfır uzunluk olmayan parçaları.

    Boşluklar aralığın dışına taşabilir veya birbiriyle çakışabilir; bunlar
    kırpılır. Böylece duvar çiziminde negatif/ters segment üretmez.
    """
    if not (math.isfinite(start) and math.isfinite(end)) or end < start:
        raise ValueError(f"spans: expected a finite ordered interval, got {(start, end)!r}.")
    cursor = start
    for raw_a, raw_b in sorted(gaps):
        if not (math.isfinite(raw_a) and math.isfinite(raw_b)):
            raise ValueError(f"spans: non-finite gap {(raw_a, raw_b)!r}.")
        a = max(start, min(end, raw_a))
        b = max(start, min(end, raw_b))
        if b <= a or b <= cursor:
            continue
        a = max(a, cursor)
        if a > cursor:
            yield cursor, a
        cursor = max(cursor, b)
        if cursor >= end:
            break
    if end > cursor:
        yield cursor, end


def trim(a: tuple[float, float], b: tuple[float, float], r: float = 0.125):
    """Kumanda hattını iki sembolün kenarında başlatıp bitirir.

    Nokta aynıysa veya sembol yarıçapları hattı tersine çeviriyorsa sessizce
    sıfır uzunluklu bir hat üretmek yerine açık bir hata verir.
    """
    if not math.isfinite(r) or r < 0:
        raise ValueError(f"trim: radius must be finite and non-negative, got {r!r}.")
    length = math.dist(a, b)
    if length <= 1e-12:
        raise ValueError("trim: the two symbol centres must be distinct.")
    if length <= 2.0 * r:
        raise ValueError(
            f"trim: distance {length:g} is too short for two {r:g} trims; "
            "the control line would reverse."
        )
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    return (a[0] + ux * r, a[1] + uy * r), (b[0] - ux * r, b[1] - uy * r)


class Cad:
    def __init__(self, client):
        self.client = client

    async def __call__(self, tool: str, **args):
        result = await self.client.call_tool(tool, args)
        data = result.structured_content or {}
        return data.get("result", data)

    async def line(self, p, q, layer):
        return await self("entity_create_line", x1=p[0], y1=p[1], x2=q[0], y2=q[1], layer=layer)

    async def text(self, s, x, y, h, layer):
        return await self("entity_create_text", text=s, x=x, y=y, height=h, layer=layer)


async def draw_plan(cad: Cad) -> None:
    for y, x0, x1, gaps in H_FACES:
        for a, b in spans(x0, x1, gaps):
            await cad.line((a, y), (b, y), "DUVAR")
    for x, y0, y1, gaps in V_FACES:
        for a, b in spans(y0, y1, gaps):
            await cad.line((x, a), (x, b), "DUVAR")
    for x0, x1, y0, y1 in H_OPENINGS:
        for x in (x0, x1):
            await cad.line((x, y0), (x, y1), "DUVAR")
    for y0, y1, x0, x1 in V_OPENINGS:
        for y in (y0, y1):
            await cad.line((x0, y), (x1, y), "DUVAR")
    for x0, x1, y in WINDOWS:
        for x in (x0, x1):
            await cad.line((x, y), (x, y + 0.25), "DUVAR")
        for dy in (0.1, 0.15):
            await cad.line((x0, y + dy), (x1, y + dy), "PENCERE")
    for hinge, leaf, a0, a1 in DOORS:
        await cad.line(hinge, leaf, "KAPI")
        await cad(
            "entity_create_arc",
            cx=hinge[0], cy=hinge[1], radius=0.9, start_angle=a0, end_angle=a1, layer="KAPI",
        )  # fmt: skip
    for name, x, y in ROOM_NAMES:
        await cad.text(name, x, y, 0.18, "YAZI")


async def draw_symbol_sample(cad: Cad, entities: list[dict], x: float, y: float) -> None:
    """Lejant için sembolü blok değil, düz çizgi olarak çizer (sayımı bozmasın)."""
    for e in entities:
        if e["type"] == "line":
            await cad.line((x + e["x1"], y + e["y1"]), (x + e["x2"], y + e["y2"]), ELK)
        elif e["type"] == "circle":
            await cad(
                "entity_create_circle", cx=x + e["cx"], cy=y + e["cy"], radius=e["r"], layer=ELK
            )
        elif e["type"] == "arc":
            await cad(
                "entity_create_arc",
                cx=x + e["cx"], cy=y + e["cy"], radius=e["r"],
                start_angle=e["start_deg"], end_angle=e["end_deg"], layer=ELK,
            )  # fmt: skip
        elif e["type"] == "polyline":
            points = [[x + px, y + py] for px, py in e["points"]]
            await cad("entity_create_polyline", points=points, closed=e["closed"], layer=ELK)
        elif e["type"] == "text":
            await cad.text(e["text"], x + e["x"], y + e["y"], e["height"], ELK)


async def draw_legend(cad: Cad, bell_entities: list[dict], colors: dict[str, int]) -> list:
    from engineering.elec.config import config_from
    from engineering.elec.symbols import block_spec

    cfg = config_from(CFG)

    def count(symbol, double=None):
        return sum(
            1 for d in DEVICES if d[1] == symbol and (double is None or (d[0] in DOUBLE) == double)
        )

    rows = [
        (LAMP, f"Tavan aydınlatma ({count(LAMP)})"),
        (SW, f"Anahtar, h = 1,10 m ({count(SW)})"),
        (SOCK, f"Topraklı priz ({count(SOCK, double=False)})"),
        ("double", f"İkili topraklı priz ({count(SOCK, double=True)})"),
        ("lc_tv", f"TV prizi ({count('lc_tv')})"),
        ("panel_main", f"Sigorta panosu ({count('panel_main')})"),
        ("bell", "Zil butonu (1)"),
    ]
    await cad.text("ELEKTRİK LEJANTI", 11.5, 7.75, 0.22, ELK)
    y = 7.2
    for symbol, label in rows:
        if symbol == "bell":
            await draw_symbol_sample(cad, bell_entities, 11.8, y)
        else:
            name = SOCK if symbol == "double" else symbol
            await draw_symbol_sample(cad, block_spec(name, cfg)["entities"], 11.8, y)
            if symbol == "double":
                await cad.text("2x", 11.98, y + 0.05, 0.11, ELK)
        await cad.text(label, 12.4, y - 0.07, 0.16, ELK)
        y -= 0.55
    await cad.text("DEVRELER (panodan)", 11.5, 3.2, 0.2, ELK)
    colored = []
    y = 2.8
    for key, (name, _color, _paths) in CIRCUITS.items():
        sample = await cad.line((11.5, y + 0.06), (12.2, y + 0.06), HAT)
        label = await cad.text(f"{key}  {name}", 12.4, y, 0.16, ELK)
        colored += [(sample["handle"], colors[key]), (label["handle"], colors[key])]
        y -= 0.33
    notes = [
        "Kesikli hat: anahtar - armatür kumandası",
        "Priz devreleri 30 mA kaçak akım korumalı olacak.",
        "TV anten hattı ve zil hattı çizilmedi.",
        "Ön çizimdir; yetkili elektrik mühendisi onayı gerekir.",
    ]
    for i, note in enumerate(notes):
        await cad.text(note, 11.5, 0.35 - i * 0.3, 0.14, ELK)
    return colored


async def build(dxf_path: Path) -> tuple[list, list]:
    """MCP araçlarıyla çizer; (renklenecek handle'lar, kumanda handle'ları) döner."""
    from fastmcp import Client

    import server

    colors = {key: value[1] for key, value in CIRCUITS.items()}
    colored: list[tuple[str, int]] = []
    control_handles: list[str] = []
    position = {d[0]: (d[2], d[3]) for d in DEVICES}

    async with Client(server.mcp) as client:
        cad = Cad(client)
        await cad("drawing_new", bootstrap=False)
        # Katmanlar önceden açılır: paket aynı adlı rolleri tek tek yaratmaya çalışmasın.
        for name, color in [("DUVAR", 7), ("KAPI", 8), ("PENCERE", 4), ("YAZI", 7)]:
            await cad("layer_create", name=name, color=color)
        await cad("layer_create", name=ELK, color=10, lineweight=25)
        await cad("layer_create", name=HAT, color=8, lineweight=18)
        await draw_plan(cad)

        for tag, symbol, x, y, rotation, _circuit in DEVICES:
            await cad(
                "elec_symbol_insert",
                symbol=symbol, x=x, y=y, rotation=rotation, tag=tag, config=CFG,
            )  # fmt: skip

        bell_entities = [
            {"type": "circle", "cx": 0.0, "cy": 0.0, "r": 0.1, "layer": "0"},
            {"type": "circle", "cx": 0.0, "cy": 0.0, "r": 0.035, "layer": "0"},
        ]
        attdef = {
            "tag": "TAG", "prompt": "Sembol etiketi", "default": "zil_butonu",
            "x": 0.0, "y": -0.2, "height": 0.09, "invisible": True,
        }  # fmt: skip
        await cad("block_define", name="ELEC_ZIL_BUTONU", entities=bell_entities, attdefs=[attdef])
        await cad(
            "block_insert",
            name="ELEC_ZIL_BUTONU", x=BELL[0], y=BELL[1], attributes={"TAG": "ZIL"}, layer=ELK,
        )  # fmt: skip

        async def wire(points, kind):
            args = {
                "from_": {"x": points[0][0], "y": points[0][1]},
                "to": {"x": points[-1][0], "y": points[-1][1]},
                "kind": kind,
                "route": [list(p) for p in points[1:-1]] or "direct",
                "config": CFG,
            }
            return (await cad("elec_line_draw", **args))["handle"]

        for _name, color, paths in CIRCUITS.values():
            for path in paths:
                colored.append((await wire(path, "circuit"), color))
        for switch, lamp in CONTROL:
            handle = await wire(list(trim(position[switch], position[lamp])), "control")
            control_handles.append(handle)
            colored.append((handle, colors["D1"]))

        for text, x, y, circuit in LABELS:
            layer = HAT if circuit else ELK
            item = await cad.text(text, x, y, 0.11, layer)
            if circuit:
                colored.append((item["handle"], colors[circuit]))

        colored += await draw_legend(cad, bell_entities, colors)
        sample = await cad.line((11.5, 0.66), (12.2, 0.66), HAT)
        control_handles.append(sample["handle"])
        colored.append((sample["handle"], colors["D1"]))

        await cad("drawing_save", path=str(dxf_path))
    return colored, control_handles


def finish(dxf_path: Path, colored: list, control_handles: list):
    """MCP araçlarının vermediği ayarlar: birim, renk, kesikli çizgi, Türkçe yazı tipi."""
    import ezdxf

    doc = ezdxf.readfile(dxf_path)
    doc.header["$INSUNITS"] = 6  # metre
    doc.header["$MEASUREMENT"] = 1
    doc.styles.add("ELEK-ARIAL", font="arial.ttf")
    doc.linetypes.add("ELEK-KESIK", pattern=[0.2, 0.12, -0.08], description="Kesikli __ __")
    for handle, color in colored:
        doc.entitydb[handle].dxf.color = color
    for handle in control_handles:
        doc.entitydb[handle].dxf.linetype = "ELEK-KESIK"
    for text in doc.modelspace().query("TEXT"):
        text.dxf.style = "ELEK-ARIAL"
    for block in doc.blocks:
        if block.name.startswith("ELEC_"):
            block.block_record.dxf.units = 6
            for entity in block.query("TEXT"):
                entity.dxf.style = "ELEK-ARIAL"
    doc.saveas(dxf_path)
    return doc


def write_electrical_only(dxf_path: Path, out: Path):
    """Keep electrical modelspace content and remove unused reference layers.

    Deleting entities alone leaves DUVAR/KAPI/PENCERE/YAZI layer records in the
    DXF. They are not geometry, but they make an electrical-only handoff look
    like a full architectural drawing and can be re-used accidentally.
    """
    import ezdxf

    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()
    for entity in list(msp):
        if entity.dxf.layer not in (ELK, HAT):
            msp.delete_entity(entity)

    # Include block and paperspace entities when deciding whether a layer is
    # still referenced; never remove a layer that another layout still uses.
    used_layers = set()
    for entity in doc.entitydb.values():
        dxf = getattr(entity, "dxf", None)
        if dxf is not None and dxf.hasattr("layer"):
            used_layers.add(dxf.layer.upper())
    keep = {"0", "DEFPOINTS", ELK, HAT}
    for layer in list(doc.layers):
        name = layer.dxf.name.upper()
        if name not in keep and name not in used_layers:
            doc.layers.remove(layer.dxf.name)
    doc.saveas(out)
    return doc


# -- AutoLISP ----------------------------------------------------------------------


def _s(value: str) -> str:
    """AutoLISP kaynak dizgisi; Unicode kodu için çift ters bölü kullanır.

    AutoLISP ``\\\\`` operatörü runtime'da tek ``\\`` üretir; dolayısıyla kaynakta
    ``\\\\U+0130`` yazmak, entmake'e DXF'nin ``\\U+0130`` kodunu verir. Tek ters
    bölüyle kaynak yazmak AutoLISP escape işlemini bozar.
    """
    out = []
    for ch in value:
        if ch in '\\"':
            out.append("\\" + ch)
        elif ord(ch) > 127:
            out.append(f"\\\\U+{ord(ch):04X}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _n(value: float) -> str:
    return f"{value:.4f}"


def _p(code: int, point, dims: int = 3) -> str:
    values = [point[0], point[1], 0.0][:dims]
    return f"({code} " + " ".join(_n(v) for v in values) + ")"


def _common(entity) -> list[str]:
    codes = [f"(8 . {_s(entity.dxf.layer)})"]
    if entity.dxf.hasattr("color") and entity.dxf.color != 256:
        codes.append(f"(62 . {entity.dxf.color})")
    if entity.dxf.hasattr("linetype") and entity.dxf.linetype.upper() != "BYLAYER":
        codes.append(f"(6 . {_s(entity.dxf.linetype)})")
    return codes


def _entmake(codes: list[str]) -> str:
    return "(entmake '(" + " ".join(codes) + "))"


def _convert(entity, block_names: dict[str, str] | None = None) -> list[str]:
    kind = entity.dxftype()
    head = [f"(0 . {_s(kind)})", *_common(entity)]
    d = entity.dxf
    if kind == "LINE":
        return [_entmake([*head, _p(10, d.start), _p(11, d.end)])]
    if kind == "CIRCLE":
        return [_entmake([*head, _p(10, d.center), f"(40 . {_n(d.radius)})"])]
    if kind == "ARC":
        angles = [
            f"(50 . {_n(math.radians(d.start_angle))})",
            f"(51 . {_n(math.radians(d.end_angle))})",
        ]
        return [_entmake([*head, _p(10, d.center), f"(40 . {_n(d.radius)})", *angles])]
    if kind == "LWPOLYLINE":
        points = [_p(10, point, 2) for point in entity.get_points("xy")]
        codes = [head[0], '(100 . "AcDbEntity")', *head[1:], '(100 . "AcDbPolyline")']
        return [
            _entmake([*codes, f"(90 . {len(points)})", f"(70 . {int(entity.closed)})", *points])
        ]
    if kind in ("TEXT", "ATTRIB", "ATTDEF"):
        codes = [*head, _p(10, d.insert), f"(40 . {_n(d.height)})"]
        if kind == "TEXT":
            codes.append(f"(1 . {_s(d.text)})")
        else:
            codes += [f"(1 . {_s(d.text)})", f"(2 . {_s(d.tag)})", f"(70 . {d.flags})"]
            if kind == "ATTDEF":
                codes.append(f"(3 . {_s(d.get('prompt', d.tag))})")
        if d.hasattr("style"):
            codes.append(f"(7 . {_s(d.style)})")
        if d.get("rotation", 0):
            codes.append(f"(50 . {_n(math.radians(d.rotation))})")
        halign, valign = d.get("halign", 0), d.get("valign", 0)
        if halign or valign:
            vcode = 73 if kind == "TEXT" else 74
            codes += [f"(72 . {halign})", f"({vcode} . {valign})", _p(11, d.align_point)]
        return [_entmake(codes)]
    if kind == "INSERT":
        block_name = (block_names or {}).get(d.name, d.name)
        codes = [
            '(0 . "INSERT")', "(66 . 1)", f"(2 . {_s(block_name)})", *_common(entity), _p(10, d.insert),
            f"(41 . {_n(d.get('xscale', 1.0))})", f"(42 . {_n(d.get('yscale', 1.0))})",
            f"(43 . {_n(d.get('zscale', 1.0))})", f"(50 . {_n(math.radians(d.get('rotation', 0.0)))})",
        ]  # fmt: skip
        lines = [_entmake(codes)]
        for attrib in entity.attribs:
            lines += _convert(attrib, block_names)
        lines.append(_entmake(['(0 . "SEQEND")', f"(8 . {_s(d.layer)})"]))
        return lines
    raise ValueError(f"LISP'e çevrilmeyen nesne tipi: {kind}")


def write_lisp(doc, out: Path) -> None:
    msp = list(doc.modelspace())
    used = sorted({e.dxf.name for e in msp if e.dxftype() == "INSERT"})
    # Do not reuse a generic ELEC_* definition that may already exist in the
    # target drawing with different geometry. The project-specific namespace is
    # stable across repeated ELEKCIZ runs and cannot collide with another
    # project that happens to use the same catalogue symbols.
    block_names = {name: f"ELEKCIZ_10X8_{name}" for name in used}
    marker = "ELEKCIZ_10X8_MARKER"
    body = []
    for name, color, weight in [(ELK, 10, 25), (HAT, 8, 18)]:
        record = [
            '(0 . "LAYER")', '(100 . "AcDbSymbolTableRecord")', '(100 . "AcDbLayerTableRecord")',
            f"(2 . {_s(name)})", "(70 . 0)", f"(62 . {color})", '(6 . "Continuous")',
            f"(370 . {weight})",
        ]  # fmt: skip
        body.append(f'(if (not (tblsearch "LAYER" {_s(name)})) {_entmake(record)})')
    ltype = [
        '(0 . "LTYPE")', '(100 . "AcDbSymbolTableRecord")', '(100 . "AcDbLinetypeTableRecord")',
        '(2 . "ELEK-KESIK")', "(70 . 0)", '(3 . "Kesikli __ __")', "(72 . 65)", "(73 . 2)",
        "(40 . 0.2000)", "(49 . 0.1200)", "(74 . 0)", "(49 . -0.0800)", "(74 . 0)",
    ]  # fmt: skip
    body.append(f'(if (not (tblsearch "LTYPE" "ELEK-KESIK")) {_entmake(ltype)})')
    style = [
        '(0 . "STYLE")', '(100 . "AcDbSymbolTableRecord")', '(100 . "AcDbTextStyleTableRecord")',
        '(2 . "ELEK-ARIAL")', "(70 . 0)", "(40 . 0.0000)", "(41 . 1.0000)", "(50 . 0.0000)",
        "(71 . 0)", "(42 . 0.2000)", '(3 . "arial.ttf")', '(4 . "")',
    ]  # fmt: skip
    body.append(f'(if (not (tblsearch "STYLE" "ELEK-ARIAL")) {_entmake(style)})')
    # A dedicated marker, rather than the first symbol block, is the repeat
    # guard. It is defined for both full and lines-only drawings. For a
    # lines-only document the INSERT also keeps a visible-in-block-table marker
    # on Defpoints, outside the two electrical layers used for entity counts.
    marker_block = [
        _entmake(['(0 . "BLOCK")', f"(2 . {_s(marker)})", "(70 . 2)", _p(10, (0, 0))]),
        _entmake(['(0 . "CIRCLE")', '(8 . "0")', _p(10, (0, 0)), "(40 . 0.001)"]),
        _entmake(['(0 . "ENDBLK")', '(8 . "0")']),
    ]
    body.append(
        f'(if (not (tblsearch "BLOCK" {_s(marker)}))\n'
        f"      (progn\n        {' '.join(marker_block)}))"
    )
    if not used:
        body.append(
            _entmake(
                [
                    '(0 . "INSERT")',
                    f"(2 . {_s(marker)})",
                    '(8 . "Defpoints")',
                    _p(10, (0, 0)),
                ]
            )
        )
    for name in used:
        block = doc.blocks[name]
        output_name = block_names[name]
        lines = [
            _entmake(['(0 . "BLOCK")', f"(2 . {_s(output_name)})", "(70 . 2)", _p(10, (0, 0))])
        ]
        for entity in block:
            lines += _convert(entity, block_names)
        lines.append(_entmake(['(0 . "ENDBLK")', '(8 . "0")']))
        inner = "\n        ".join(lines)
        body.append(
            f'(if (not (tblsearch "BLOCK" {_s(output_name)}))\n      (progn\n        {inner}))'
        )
    for entity in msp:
        body += _convert(entity, block_names)

    text = "\n      ".join(body)
    # The dedicated project marker is a persistent repeat-run guard. A
    # pre-existing generic electrical layer must not suppress a new drawing,
    # while a second ELEKCIZ run must not duplicate the project.
    out.write_text(
        "; 10x8 m daire elektrik tesisati - yalnizca ELEKTRIK ve ELEKTRIK-HAT katmanlarini ekler.\n"
        "; Cizim birimi metre, plan baslangici 0,0 olmali. APPLOAD ile yukleyip ELEKCIZ yazin.\n"
        "; Blok adlari ELEKCIZ_10X8_ onekli: baska projelerle cakismaz.\n"
        "; Geri almak icin bir kez U (UNDO) yeterli.\n"
        "(defun c:ELEKCIZ (/ ss n)\n"
        f'  (if (tblsearch "BLOCK" {_s(marker)})\n'
        '    (princ "\\nELEKCIZ: bu projenin bloklari zaten var; cizim tekrarlanmadi.")\n'
        "    (progn\n"
        '      (command "_.UNDO" "_BEgin")\n'
        f"      {text}\n"
        '      (command "_.UNDO" "_End")\n'
        f'      (setq ss (ssget "_X" \'((8 . "{ELK},{HAT}"))))\n'
        "      (setq n (if ss (sslength ss) 0))\n"
        f'      (princ (strcat "\\nELEKCIZ: {len(msp)} nesne islendi; katmanlarda toplam "\n'
        '             (itoa n) " nesne var."))\n'
        "    )\n"
        "  )\n"
        "  (princ))\n"
        '(princ "\\nELEKCIZ komutu hazir.")\n'
        "(princ)\n",
        encoding="ascii",
    )


def render(doc, out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

    fig = plt.figure(figsize=(18, 9.5))
    ax = fig.add_axes((0, 0, 1, 1))
    config = Configuration(
        background_policy=BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.COLOR,
        lineweight_scaling=0.7,
    )
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=config).draw_layout(
        doc.modelspace(), finalize=True
    )
    fig.savefig(out, dpi=200)
    plt.close(fig)


def main() -> None:
    os.environ.update(AUTOCAD_MCP_BACKEND="ezdxf", DISCOVERY_MODE="off", LOG_LEVEL="WARNING")
    sys.path.insert(0, str(ROOT))
    full = HERE / "daire_elektrik.dxf"
    colored, control_handles = asyncio.run(build(full))
    doc = finish(full, colored, control_handles)
    electrical = write_electrical_only(full, HERE / "elektrik_katmanlari.dxf")
    write_lisp(electrical, HERE / "elektrik_ciz.lsp")
    render(doc, HERE / "onizleme.png")
    print("tamam:", HERE)


if __name__ == "__main__":
    main()
