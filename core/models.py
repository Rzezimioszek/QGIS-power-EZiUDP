# -*- coding: utf-8 -*-
"""Model zbioru danych z EZiUDP - wspólny dla wyników online (API) i offline (SQLite)."""
import re
from dataclasses import dataclass, field

from . import ows

CATEGORIES = ("przegladania", "pobierania", "wyszukiwania", "przeksztalcania", "uruchamiania")
CATEGORY_LABELS = {
    "przegladania": "Przeglądania",
    "pobierania": "Pobierania",
    "wyszukiwania": "Wyszukiwania",
    "przeksztalcania": "Przekształcania",
    "uruchamiania": "Uruchamiania",
}
# kolumny bazy offline v1 -> kategoria usług
DB_SERVICE_COLUMNS = {"wms_url": "przegladania", "wfs_url": "pobierania", "csw_url": "wyszukiwania"}
EZIUDP_BASE = "https://integracja.gugik.gov.pl/eziudp/"


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if v is not None and str(v).strip()]
    text = str(value)
    if not text.strip():
        return []
    # w bazie offline listy są zapisane po przecinku (kody/tematy) albo w liniach (adresy)
    return [t.strip() for t in re.split(r"[\n,]", text) if t.strip()]


@dataclass
class Zbior:
    idiip: str = ""
    nazwa: str = ""
    organ: str = ""
    teryt: str = ""
    obszar: str = ""
    rodzaj: str = ""          # rodzaj jednostki z wyszukiwania (powiaty, gminy, ...)
    numer: str = ""
    jednostka: str = ""
    regon: str = ""
    przepis: str = ""
    kody: list = field(default_factory=list)
    tematy: list = field(default_factory=list)
    data_zgloszenia: str = ""
    data_dodania: str = ""
    uslugi: dict = field(default_factory=dict)  # kategoria -> [adresy w postaci z API]
    inspect: str = ""         # strona szczegółów (względna do EZiUDP lub pełny URL)
    zrodlo: str = "api"       # api | offline | wbudowane | gugik
    opis: str = ""            # opis usług (wykaz GUGiK)

    # ------------------------------------------------------------ fabryki
    @classmethod
    def from_api(cls, entry, rodzaj=""):
        uslugi_raw = entry.get("uslugi") or {}
        if not isinstance(uslugi_raw, dict):
            uslugi_raw = {}
        idiip = str(entry.get("idiip") or "")
        return cls(
            idiip=idiip,
            nazwa=str(entry.get("zbior") or ""),
            organ=str(entry.get("organ") or ""),
            teryt=str(entry.get("teryt") or ""),
            obszar=str(entry.get("obszar") or ""),
            rodzaj=rodzaj,
            numer=str(entry.get("numer") or ""),
            jednostka=str(entry.get("jednostka") or ""),
            regon=str(entry.get("regon") or ""),
            przepis=str(entry.get("przepis") or ""),
            kody=_as_list(entry.get("kody")),
            tematy=_as_list(entry.get("tematy")),
            data_zgloszenia=str(entry.get("data_zgloszenia") or ""),
            data_dodania=str(entry.get("data_dodania") or ""),
            uslugi={c: _as_list(uslugi_raw.get(c)) for c in CATEGORIES},
            inspect=f"index.php?idiip={idiip}" if idiip else "",
            zrodlo="api",
        )

    @classmethod
    def from_db(cls, row, rodzaj=""):
        """`row` - sqlite3.Row lub dict z kolumnami tabeli eziudp_data."""
        get = (lambda k: row[k] if k in row.keys() else "") if hasattr(row, "keys") else row.get
        uslugi = {c: [] for c in CATEGORIES}
        for col, cat in DB_SERVICE_COLUMNS.items():
            uslugi[cat] = [u.strip() for u in str(get(col) or "").splitlines() if u.strip()]
        return cls(
            idiip=str(get("idiip") or ""),
            nazwa=str(get("nazwa") or ""),
            organ=str(get("organ") or ""),
            teryt=str(get("teryt") or ""),
            obszar=str(get("obszar") or ""),
            rodzaj=rodzaj or str(get("rodzaj") or ""),
            regon=str(get("regon") or ""),
            przepis=str(get("przepis") or ""),
            kody=_as_list(get("kody")),
            tematy=_as_list(get("tematy")),
            data_zgloszenia=str(get("data_zgloszenia") or ""),
            data_dodania=str(get("data_dodania") or ""),
            uslugi=uslugi,
            inspect=str(get("inspect_url") or ""),
            zrodlo="offline",
        )

    # ------------------------------------------------------------ pomocnicze
    @property
    def baza(self):
        """Skrót zbioru z nawiasu w nazwie, np. 'EGIB' dla '... (EGiB)'."""
        m = re.search(r"\(([^()]*)\)", self.nazwa or "")
        return m.group(1).strip().upper() if m else "X"

    @property
    def inspect_url(self):
        if not self.inspect:
            return ""
        return self.inspect if self.inspect.startswith("http") else EZIUDP_BASE + self.inspect

    def services(self, category):
        return ows.classify_many(self.uslugi.get(category, []), category)

    def all_services(self):
        """[(kategoria, ServiceRef)] dla wszystkich kategorii."""
        return [(c, r) for c in CATEGORIES for r in self.services(c)]

    def service_counts(self):
        """Liczba adresów wg typu usługi, w kolejności pierwszego wystąpienia: {'WMS': 2, 'WFS': 1}."""
        counts = {}
        for _, ref in self.all_services():
            counts[ref.kind] = counts.get(ref.kind, 0) + 1
        return counts

    def has_map_services(self):
        return bool(self.services("przegladania") or self.services("pobierania"))
