"""The standards and regulations the ``elec`` package cites, with their sources.

The package's rule is that no article number is written from memory: each
constant in :mod:`engineering.elec.schedule` and :mod:`engineering.elec.place`
names the entry here, and each entry names the public source it was checked
against. A source is a starting point for the designer, not the signed
project - see the README's engineer sign-off note.

Every entry was checked on the web on 2026-12-20. The list is deliberately
short: an article the package does not use is not cited. Several public links
are manufacturer or training-material summaries, not the licensed TS text;
they are starting points for review, not a substitute for the applicable
standard or an engineer's signed design. The registry does not claim that a
secondary source is normative.
"""

from __future__ import annotations

from typing import NamedTuple

__all__ = ["Reference", "REFERENCES", "reference", "REFERENCE_IDS"]


class Reference(NamedTuple):
    id: str
    title: str
    article: str
    source: str
    used_for: str


REFERENCES: tuple[Reference, ...] = (
    Reference(
        "eiity-57",
        "Elektrik İç Tesisleri Yönetmeliği",
        "Madde 57 - yapı bağlantı kutusundan tüketiciye gerilim düşümü: "
        "aydınlatma ve prizde %1,5, motor devrelerinde %3",
        "https://www.mosfetenerji.com.tr/hesaplayicilar/kablo-kesiti-hesaplama/",
        "voltage_drop limit (schedule.py)",
    ),
    Reference(
        "hd60364-4-41",
        "TS HD 60364-4-41 - Alçak gerilim elektrik tesisleri, Bölüm 4-41: "
        "Elektrik çarpmasına karşı koruma",
        "411.3.3 - 32 A'ye kadar olan son devre prizlerde, 30 mA'yi geçmeyen "
        "artık akımıyla koruma yapan kaçak akım rölesi",
        "https://www.yilkomer.com/wp-content/uploads/2021/11/"
        "Kacak-Akim-Rolesi-Teknik-Secimi-ve-Standartlar.pdf",
        "rcd_socket_ma = 30 mA (config.py)",
    ),
    Reference(
        "hd60364-4-43",
        "TS HD 60364-4-43 - Aşırı akıma karşı koruma",
        "Ib ≤ In ≤ Iz (ve I2 ≤ 1,45 × Iz)",
        "https://library.e.abb.com/public/114371fcc8e0456096db42d614bead67/"
        "2CDC400002D0201_view.pdf",
        "protective device and ampacity ordering (schedule.py); verify the licensed TS text",
    ),
    Reference(
        "hd60364-5-52-b",
        "TS HD 60364-5-52 Ek B - akım taşıma kapasiteleri",
        "PVC yalıtımlı bakır, 30 °C: iki yüklü iletken (tek faz) ve üç yüklü "
        "iletken (üç faz) tabloları, B1 / B2 / C döşeme yöntemleri",
        "https://www.mosfetenerji.com.tr/hesaplayicilar/kablo-kesiti-hesaplama/ "
        "ve https://www.vektorx.com/rehber/"
        "kw-gore-kablo-kesiti-hesaplama-sik-sorulan-sorular/",
        "AMPACITY_SINGLE / AMPACITY_THREE (schedule.py)",
    ),
    Reference(
        "hd60364-5-52-corrections",
        "TS HD 60364-5-52 - düzeltme katsayıları",
        "Çizelge B.52.14 (ortam sıcaklığı, PVC: 35 °C 0,94 / 40 °C 0,87) ve "
        "Çizelge B.52.17 (gruplama: 2 devre 0,80 / 3 devre 0,70 / 4 devre 0,65)",
        "https://www.vektorx.com/rehber/kw-gore-kablo-kesiti-hesaplama-sik-sorulan-sorular/",
        "TEMP_FACTOR / GROUP_FACTOR (schedule.py)",
    ),
    Reference(
        "hd60364-7-701",
        "TS HD 60364-7-701 - ıslak hacimler (banyo) bölgesel zonalar",
        "Zona 1: küvet / duş teknesi üzeri, döşeme seviyesinden 2,25 m "
        "yüksekliğe kadar; Zona 2: Zona 1 sınırından 0,60 m dışa doğru band; "
        "2,5 m'ye kadar priz yasağı",
        "https://electricalexchange.co.uk/blog/bathroom-electrical-zones "
        "ve https://www.elec-mate.com/guides/bathroom-electrical-zones-bs7671",
        "bathroom_zone2_band_mm / bathroom_socket_exclusion_mm (config.py, place.py)",
    ),
    Reference(
        "topraklama",
        "Elektrik Tesislerinde Topraklama Yönetmeliği (30.11.2000) ve "
        "TS HD 60364-5-54 - topraklama düzenlemeleri ve koruyucu iletkenler",
        "Topraklama sisteminin tasarımı ve kurulumu TS HD 60364-5-54 ve "
        "TS HD 60364-4-41'e göre yapılır; koruma iletkeni kesiti",
        "https://burhaniye.meb.gov.tr/meb_iys_dosyalar/2016_11/"
        "21040547_16_elektrik_tesislerinde_topraklamalar_yonetmeligi.pdf",
        "topraklı priz sembolü ve PE iletkeni notu (symbols.py, README)",
    ),
    Reference(
        "bykhy-74",
        "Binaların Yangından Korunması Hakkında Yönetmelik (RG 19.12.2007/26735)",
        "Madde 74-75 - yangın algılama ve uyarı sistemi TS EN 54 serisine uygun; "
        "ihbar butonlarına yatay erişim 60 m'yi geçmez, montaj 1,1-1,3 m",
        "https://voltguard.com.tr/bilgi/yangin-algilama-uyari-sistemleri.html",
        "yangın alarm butonu / siren / duman dedektörü sembolleri (symbols.py)",
    ),
    Reference(
        "en54-series",
        "TS EN 54 serisi - yangın algılama ve alarm sistemleri",
        "TS EN 54-2 panel, 54-3 siren, 54-4 güç kaynağı, 54-5 ısı dedektörü, "
        "54-7 duman dedektörü, 54-11 ihbar butonu, 54-23 flaşör",
        "https://aspek.com.tr/sartnameler/adresli-yangin-algilama",
        "zayıf akım yangın sembolleri (symbols.py)",
    ),
    Reference(
        "en54-14-6.5.2.3",
        "TS EN 54-14 - yangın algılama sistemlerinin planlanması, tasarımı, kurulumu ve bakımı",
        "6.5.2.3 - duman dedektörü yerleşimi: azami algılama yarıçapı 6,2 m",
        "https://www.emo.org.tr/ekler/e59cd57158866fd_ek.pdf",
        "duman dedektörü yerleşim notu (README, bilinen eksikler)",
    ),
)

REFERENCE_IDS: tuple[str, ...] = tuple(entry.id for entry in REFERENCES)

_BY_ID: dict[str, Reference] = {entry.id: entry for entry in REFERENCES}


def reference(reference_id: str) -> Reference:
    """One entry by id, or a refusal naming the known ids."""
    entry = _BY_ID.get(reference_id)
    if entry is None:
        raise ValueError(
            f"standards: no reference {reference_id!r}; known: {', '.join(REFERENCE_IDS)}."
        )
    return entry
