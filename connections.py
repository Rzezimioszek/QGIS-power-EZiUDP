# -*- coding: utf-8 -*-
"""Zapisywanie usług jako połączeń QGIS (Przeglądarka / Menedżer źródeł danych / MetaSearch).

Przeniesione z wtyczki Power OGC (1.2.0). QGIS nie ma wspólnego API do tego, więc ustawienia
są zapisywane bezpośrednio, w układzie QGIS >= 3.30:
  connections/ows/items/<wms|wfs|wcs>/connections/items/<nazwa>/…  (WMTS razem z WMS)
  MetaSearch/<nazwa>/…                                              (CSW)
Hasła nie są zapisywane; istniejące połączenia nie są zmieniane.
"""
import re
from urllib.parse import parse_qsl, urlsplit, urlunsplit, urlencode

from qgis.core import QgsSettings

from .core import ows

SAVABLE_KINDS = ("WMS", "WMTS", "WFS", "OAPIF", "WCS", "CSW")
OAPIF_VERSION = "OGC_API_FEATURES"   # wersja połączenia WFS oznaczająca OGC API - Features
CSW_TYPE = "OGC CSW 2.0.2"
KIND_LABELS = {"WMS": "WMS/WMTS", "WMTS": "WMS/WMTS", "WFS": "WFS / OGC API Features",
               "OAPIF": "WFS / OGC API Features", "WCS": "WCS",
               "CSW": "MetaSearch (CSW)"}


def _group(kind):
    """Grupa ustawień z połączeniami danego rodzaju (bez końcowego ukośnika)."""
    if kind == "CSW":
        return "MetaSearch"
    part = {"WMTS": "wms", "OAPIF": "wfs"}.get(kind, kind.lower())
    return f"connections/ows/items/{part}/connections/items"


def _names(kind):
    s = QgsSettings()
    s.beginGroup(_group(kind))
    names = s.childGroups()
    s.endGroup()
    return names


def connection_url(ref):
    """Adres zapisywany w połączeniu: WMTS - GetCapabilities (QGIS rozpoznaje po nim WMTS), reszta - bez
    parametrów SERVICE/REQUEST/VERSION. Bez użytkownika i hasła w adresie."""
    if ref.kind == "WMTS":
        url = ows.capabilities_url(ref)
    elif ref.kind == "OAPIF":
        url = ref.url.strip()
    else:
        url = ows.strip_service_params(ref.url)
    p = urlsplit(url)
    netloc = p.netloc.rsplit("@", 1)[-1]
    return urlunsplit((p.scheme, netloc, p.path, p.query, p.fragment))


def _same(url):
    """Adres do porównań: małe litery, bez parametrów usługi i końcowych znaków ?&/."""
    p = urlsplit(url.strip())
    query = sorted((k.lower(), v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                   if k.lower() not in ("service", "request", "version", "acceptversions"))
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), urlencode(query), "")).rstrip("?&/")


def find(ref):
    """Nazwa istniejącego połączenia do tego samego adresu albo ""."""
    s, group, target = QgsSettings(), _group(ref.kind), _same(connection_url(ref))
    for name in _names(ref.kind):
        url = str(s.value(f"{group}/{name}/url", "") or "")
        if url and _same(url) == target:
            return name
    return ""


def clean_name(name):
    """Ukośniki rozdzielają grupy w ustawieniach."""
    return " ".join(re.sub(r"[\\/]+", "-", name or "").split())[:80].strip()


def unique_name(kind, name):
    taken = {n.lower() for n in _names(kind)}
    out, n = name, 2
    while out.lower() in taken:
        out, n = f"{name} ({n})", n + 1
    return out


def suggested_name(ref, zbior=None):
    """Np. 'EGiB – powiat krakowski (WMS)'."""
    parts = []
    if zbior is not None:
        where = "" if zbior.zrodlo == "gugik" else (zbior.obszar or zbior.organ)   # wykaz: długie ścieżki folderów
        parts = [p for p in (zbior.nazwa, where) if p]
    base = " – ".join(parts) or (urlsplit(ref.url).hostname or ref.kind)
    if len(base) > 64:   # nazwy z wykazu GUGiK bywają bardzo długie - cięcie na granicy słowa
        base = base[:64].rsplit(" ", 1)[0].rstrip(" -–,") + "…"
    return unique_name(ref.kind, clean_name(f"{base} ({ows.kind_label(ref.kind)})"))


def save(ref, name):
    """Dodaje połączenie do QGIS. Rzuca ValueError, gdy nazwa jest pusta lub zajęta."""
    if ref.kind not in SAVABLE_KINDS:
        raise ValueError(f"QGIS nie ma połączeń typu {ref.kind}")
    name = clean_name(name)
    if not name:
        raise ValueError("Podaj nazwę połączenia")
    if name.lower() in {n.lower() for n in _names(ref.kind)}:
        raise ValueError("Połączenie o tej nazwie już istnieje")
    s = QgsSettings()
    base = f"{_group(ref.kind)}/{name}/"
    s.setValue(base + "url", connection_url(ref))
    if ref.kind == "CSW":
        s.setValue(base + "catalog-type", CSW_TYPE)
    elif ref.kind == "WFS":
        s.setValue(base + "version", "auto")
    elif ref.kind == "OAPIF":
        s.setValue(base + "version", OAPIF_VERSION)
    return name
