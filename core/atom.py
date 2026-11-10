# -*- coding: utf-8 -*-
"""Kanały ATOM (INSPIRE pobieranie predefiniowane): kanał usługi -> kanały zbiorów -> pliki."""
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit, unquote

from . import xmlutil as X
from .ows import normalize_crs

ATOM_TYPES = ("application/atom+xml",)
DOWNLOAD_RELS = ("alternate", "section", "enclosure", "")


@dataclass
class AtomLink:
    href: str
    rel: str = "alternate"
    type: str = ""
    title: str = ""
    length: int = 0
    hreflang: str = ""

    @property
    def is_feed(self):
        t = self.type.lower()
        return any(a in t for a in ATOM_TYPES) or (not t and self.href.lower().endswith((".atom", "atom.xml")))

    @property
    def file_name(self):
        name = os.path.basename(unquote(urlsplit(self.href).path)) or "pobrany_plik"
        return re.sub(r"[^\w.\-]+", "_", name)

    @property
    def format_label(self):
        t = (self.type or "").lower()
        for key, label in (("gml", "GML"), ("geopackage", "GPKG"), ("gpkg", "GPKG"), ("zip", "ZIP"),
                           ("tiff", "GeoTIFF"), ("shp", "SHP"), ("shapefile", "SHP"), ("json", "GeoJSON"),
                           ("xml", "XML"), ("parquet", "GeoParquet"), ("pdf", "PDF")):
            if key in t:
                return label
        ext = os.path.splitext(self.file_name)[1].lstrip(".").upper()
        return ext or (self.type or "?")


@dataclass
class AtomEntry:
    title: str
    id: str = ""
    updated: str = ""
    summary: str = ""
    crs: list = field(default_factory=list)
    links: list = field(default_factory=list)
    dataset_code: str = ""
    dataset_namespace: str = ""

    @property
    def feed_links(self):
        return [item for item in self.links if item.is_feed and item.rel in ("alternate", "")]

    @property
    def downloads(self):
        return [item for item in self.links if not item.is_feed and item.rel in DOWNLOAD_RELS]


@dataclass
class AtomFeed:
    title: str = ""
    subtitle: str = ""
    updated: str = ""
    url: str = ""
    entries: list = field(default_factory=list)
    links: list = field(default_factory=list)


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _link(el, base):
    href = (el.get("href") or "").strip()
    if not href:
        return None
    return AtomLink(urljoin(base, href), (el.get("rel") or "alternate").strip(), (el.get("type") or "").strip(),
                    (el.get("title") or "").strip(), _int(el.get("length")), (el.get("hreflang") or "").strip())


def parse_feed(data, url=""):
    root = X.parse(data)
    if X.ln(root.tag) != "feed":
        exc = X.exception_text(root)
        raise X.XmlError(exc or f"To nie jest kanał ATOM (element główny: {X.ln(root.tag)}).")
    feed = AtomFeed(title=X.text(X.child(root, "title")), subtitle=X.text(X.child(root, "subtitle")),
                    updated=X.text(X.child(root, "updated")), url=url)
    feed.links = [item for item in (_link(e, url) for e in X.children(root, "link")) if item]
    for e in X.children(root, "entry"):
        entry = AtomEntry(title=X.text(X.child(e, "title")) or "(bez tytułu)", id=X.text(X.child(e, "id")),
                          updated=X.text(X.child(e, "updated")), summary=X.text(X.child(e, "summary")))
        entry.links = [item for item in (_link(x, url) for x in X.children(e, "link")) if item]
        entry.crs = [normalize_crs(c.get("term", "")) or c.get("label", "") for c in X.children(e, "category")]
        entry.dataset_code = X.text(X.child(e, "spatial_dataset_identifier_code"))
        entry.dataset_namespace = X.text(X.child(e, "spatial_dataset_identifier_namespace"))
        feed.entries.append(entry)
    return feed


def human_size(n):
    if not n:
        return ""
    for unit in ("B", "kB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0
