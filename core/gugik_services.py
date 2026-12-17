# -*- coding: utf-8 -*-
"""Wykaz usług Geoportalu Krajowego (GUGiK): https://www.geoportal.gov.pl/pl/usluga/wykaz-uslug/

Strona wczytuje listę z pliku data.js (obiekt JavaScript `GPSR_DATA`, w praktyce JSON):
katalogi (katalogWMS, katalogWFS, katalogWMTS, katalogWCS, katalogATOM, katalogOGCFeatures…)
z zagnieżdżonymi folderami ("folders") i usługami ("services": name, serviceUrl, type, abstract…).

Usługi o tej samej nazwie (np. WMS i WMTS „Ortofotomapa”) są łączone w jedną kartę.
Moduł nie importuje QGIS - można go testować zwykłym Pythonem.
"""
import json
from dataclasses import dataclass, field

from .models import Zbior

PAGE_URL = "https://www.geoportal.gov.pl/pl/usluga/wykaz-uslug/"
DATA_URL = "https://www.geoportal.gov.pl/wp-content/plugins/wykaz-uslug-v10/data.js"
GUGIK = "Główny Urząd Geodezji i Kartografii"
OTHER_INSTITUTIONS = "DaneInnychInstytucji"   # folder z usługami innych instytucji

# typ z wykazu -> (typ wtyczki, kategoria usług EZiUDP)
KINDS = {
    "WMS": ("WMS", "przegladania"),
    "WMTS": ("WMTS", "przegladania"),
    "WFS": ("WFS", "pobierania"),
    "WCS": ("WCS", "pobierania"),
    "ATOM": ("ATOM", "pobierania"),
    "OAPIF": ("OAPIF", "pobierania"),
}
# katalog -> typ dla usług bez jednoznacznego "type" (np. "service" w katalogu OGC API)
CATALOG_KINDS = {"katalogOGCFeatures": "OAPIF", "katalogOGCMaps": "", "katalogOGCTiles": "",
                 "katalogOGCCoverages": ""}

# opis miejsca usług leżących bezpośrednio w katalogu (bez folderów)
CATALOG_LABELS = {"katalogATOM": "Usługi pobierania ATOM", "katalogWCS": "Usługi WCS",
                  "katalogOGCFeatures": "OGC API - Features", "katalogWMS": "Usługi WMS",
                  "katalogWFS": "Usługi WFS", "katalogWMTS": "Usługi WMTS"}


class WykazError(Exception):
    pass


@dataclass
class Entry:
    kind: str
    name: str
    url: str
    abstract: str = ""
    version: str = ""
    folders: list = field(default_factory=list)   # nazwy folderów od katalogu w dół
    organ: str = GUGIK


def parse_data_js(text):
    """Treść data.js -> dict katalogów. Rzuca WykazError."""
    if isinstance(text, bytes):
        text = text.decode("utf-8-sig", errors="replace")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise WykazError("Plik wykazu nie zawiera danych usług.")
    try:
        data = json.loads(text[start:end + 1])
    except ValueError as e:
        raise WykazError(f"Nie udało się odczytać wykazu usług ({e}).")
    if not isinstance(data, dict):
        raise WykazError("Nieoczekiwany format wykazu usług.")
    return data


def _kind(service, catalog):
    raw = str(service.get("type") or "").strip().upper()
    if raw in KINDS:
        return raw
    return CATALOG_KINDS.get(catalog, "")


def _walk(node, catalog, folders, organ, out):
    for folder in node.get("folders") or []:
        if not isinstance(folder, dict):
            continue
        name = str(folder.get("name") or folder.get("path") or "").strip()
        sub_organ = name if node.get("path") == OTHER_INSTITUTIONS else organ
        _walk(folder, catalog, folders + [name], sub_organ, out)
    for service in node.get("services") or []:
        if not isinstance(service, dict):
            continue
        if service.get("services") or service.get("folders"):   # folder zapisany jako usługa
            _walk(service, catalog, folders + [str(service.get("name") or "")], organ, out)
            continue
        kind, url = _kind(service, catalog), str(service.get("serviceUrl") or "").strip()
        if not kind or not url.lower().startswith(("http://", "https://")):
            continue
        name = " ".join(str(service.get("name") or service.get("path") or url).split())
        abstract = " ".join(str(service.get("abstract") or "").split())
        out.append(Entry(kind, name, url, "" if abstract == name else abstract,
                         str(service.get("version") or ""), list(folders) or [CATALOG_LABELS.get(catalog, "")],
                         organ))


CATALOG_ORDER = ("katalogWMS", "katalogWMTS", "katalogWFS", "katalogOGCFeatures", "katalogWCS", "katalogATOM")


def entries(data):
    """dict katalogów -> [Entry]: WMS, WMTS, WFS, OGC API, WCS, ATOM, potem pozostałe (OpenLS i puste pomijane)."""
    out = []
    ordered = sorted(data, key=lambda k: CATALOG_ORDER.index(k) if k in CATALOG_ORDER else len(CATALOG_ORDER))
    for catalog in ordered:
        node = data[catalog]
        if isinstance(node, dict):
            _walk(node, catalog, [], GUGIK, out)
    return out


def _group_key(name):
    return " ".join(name.lower().replace("–", "-").split())


def to_zbiory(items):
    """[Entry] -> [Zbior]: jedna karta na nazwę usługi, ze wszystkimi jej typami."""
    groups = {}
    for e in items:
        z = groups.get(_group_key(e.name))
        if z is None:
            z = Zbior(nazwa=e.name, organ=e.organ, obszar=" › ".join(f for f in e.folders if f),
                      rodzaj="centralne", opis=e.abstract, inspect=PAGE_URL, zrodlo="gugik",
                      uslugi={c: [] for _k, c in KINDS.values()})
            groups[_group_key(e.name)] = z
        kind, category = KINDS[e.kind]
        value = f"{kind}={e.url}"   # prefiks typu - adres nie zawsze go zdradza
        if value not in z.uslugi[category]:
            z.uslugi[category].append(value)
        if e.abstract and e.abstract not in z.opis:
            z.opis = f"{z.opis}\n{e.abstract}".strip()
    return list(groups.values())


def load(text):
    """Treść data.js -> [Zbior]. Rzuca WykazError."""
    zbiory = to_zbiory(entries(parse_data_js(text)))
    if not zbiory:
        raise WykazError("Wykaz usług jest pusty.")
    return zbiory
