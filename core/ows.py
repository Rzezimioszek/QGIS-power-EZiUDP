# -*- coding: utf-8 -*-
"""
Rozpoznawanie typu usług z EZiUDP, budowa adresów GetCapabilities
oraz parsowanie dokumentów Capabilities (WMS, WFS, WMTS, WCS).

Moduł nie importuje QGIS - można go testować zwykłym Pythonem.
"""
import json
import re
from . import safexml
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

# Domyślny typ usługi dla kategorii z API EZiUDP (klucze obiektu "uslugi")
CATEGORY_DEFAULT = {
    "przegladania": "WMS",
    "pobierania": "WFS",
    "wyszukiwania": "CSW",
    "przeksztalcania": "WPS",
    "uruchamiania": "WPS",
}

KNOWN_KINDS = ("WMS", "WMTS", "WFS", "WCS", "OAPIF", "ATOM", "CSW", "SOS", "WPS")
# Usługi, które QGIS potrafi dodać jako warstwę (OAPIF = OGC API - Features)
ADDABLE_KINDS = ("WMS", "WMTS", "WFS", "WCS", "OAPIF")
# Nazwy typów wyświetlane użytkownikowi (domyślnie sam typ)
KIND_LABELS = {"OAPIF": "OGC API"}
# Tokeny ścieżki jednoznacznie wskazujące typ (sprawdzane tylko w ścieżce i
# zapytaniu, nigdy w nazwie hosta - np. "sosnowiec.webewid.pl" to nie SOS)
DISTINCT_PATH_TOKENS = ("wmts", "wcs", "atom", "sos", "csw", "wps")

_PREFIX_RE = re.compile(r"^\s*([A-Za-z]{2,6})\s*=\s*(?=https?://)", re.I)
_SERVICE_PARAMS = {"service", "request", "version", "acceptversions"}


@dataclass(frozen=True)
class ServiceRef:
    kind: str       # WMS, WMTS, WFS, WCS, ATOM, CSW, SOS, WPS
    url: str        # adres bez prefiksu typu, bez białych znaków
    raw: str        # wartość oryginalna z EZiUDP
    category: str = ""


def _path_tokens(url):
    parts = urlsplit(url)
    text = (parts.path + "?" + parts.query).lower()
    return {t for t in re.split(r"[^a-z0-9]+", text) if t}


def _kind_from_prefix(s):
    """('TYP=' zdjęty, typ lub None). Prefiks jest opcjonalny."""
    m = _PREFIX_RE.match(s)
    if not m:
        return s, None
    prefix = m.group(1).upper()
    return s[m.end():].strip(), (prefix if prefix in KNOWN_KINDS else None)


def _kind_from_query(s):
    query = {k.lower(): v for k, v in parse_qsl(urlsplit(s).query, keep_blank_values=True)}
    svc = query.get("service", "").strip().upper()
    return svc if svc in KNOWN_KINDS else None


def _kind_from_path(tokens):
    for token in DISTINCT_PATH_TOKENS:
        if token in tokens:
            return token.upper()
    return None


def classify_service(raw, category=""):
    """Zwraca ServiceRef dla adresu z EZiUDP albo None dla pustej wartości.

    Kolejność: prefiks "TYP=" (opcjonalny) -> parametr SERVICE w adresie ->
    jednoznaczny token w ścieżce -> domyślny typ kategorii.
    """
    s = str(raw).strip() if raw is not None else ""
    if not s:
        return None
    s, kind = _kind_from_prefix(s)
    tokens = _path_tokens(s)
    kind = (kind or _kind_from_query(s) or _kind_from_path(tokens) or CATEGORY_DEFAULT.get(category)
            or ("WFS" if "wfs" in tokens else "WMS"))
    return ServiceRef(kind, s, str(raw), category)


def classify_many(raw_values, category=""):
    """Lista ServiceRef bez pustych i bez duplikatów (po typie i adresie)."""
    if raw_values is None:
        return []
    if isinstance(raw_values, str):
        raw_values = raw_values.splitlines()
    out, seen = [], set()
    for raw in raw_values:
        ref = classify_service(raw, category)
        if ref and (ref.kind, ref.url) not in seen:
            seen.add((ref.kind, ref.url))
            out.append(ref)
    return out


def strip_service_params(url):
    """Usuwa SERVICE/REQUEST/VERSION, zachowując pozostałe parametry (np. map=)."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if k.lower() not in _SERVICE_PARAMS]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def add_query_params(url, params):
    """Dokleja parametry poprawnie (& albo ?)."""
    extra = urlencode(params)
    if not extra:
        return url
    sep = "&" if urlsplit(url).query else ("" if url.endswith("?") else "?")
    return f"{url}{sep}{extra}"


def kind_label(kind):
    return KIND_LABELS.get(kind, kind)


def oapi_collections_url(url):
    """Lista kolekcji OGC API (JSON) - parametry adresu (np. klucz) zostają."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() != "f"]
    path = parts.path.rstrip("/")
    if not path.endswith("/collections"):
        path += "/collections"
    return urlunsplit((parts.scheme, parts.netloc, path, urlencode(query + [("f", "json")]), ""))


def capabilities_url(ref):
    """Adres GetCapabilities dla usługi (dla ATOM - sam kanał, dla OGC API - lista kolekcji)."""
    if ref.kind == "ATOM":
        return ref.url
    if ref.kind == "OAPIF":
        return oapi_collections_url(ref.url)
    return add_query_params(strip_service_params(ref.url),
                            {"SERVICE": ref.kind, "REQUEST": "GetCapabilities"})


CSW_BROWSER_URL = "https://integracja.gugik.gov.pl/eziudp/csw/wyszukiwarka.php"


def csw_browser_url(csw_url, record_id=""):
    """Link do wyszukiwarki metadanych CSW w Krajowej Integracji (GUGiK).

    Z `record_id` (np. identyfikator zbioru PL.PZGiK.2) - wyszukanie rekordów zbioru,
    bez - przegląd rekordów usługi.
    """
    params = [
        ("start_position", "1"), ("export_target", ""), ("submitted", "1"), ("url_mode", "manual"),
        ("csw_url", strip_service_params(csw_url)), ("pzgik_codespace", ""), ("keyword", ""),
        ("search_property", "AnyText"), ("search_mode", "standard"), ("max_records", "10"),
        ("record_id", record_id or ""), ("property_name", "Subject" if record_id else ""),
        ("operation", "GetRecords"), ("schema", "http://www.isotc211.org/2005/gmd"),
    ]
    return f"{CSW_BROWSER_URL}?{urlencode(params)}"


def short_url(url, max_len=60):
    parts = urlsplit(url)
    text = (parts.netloc + parts.path).rstrip("/") or url
    if len(text) > max_len:
        text = text[:max_len // 2 - 1] + "…" + text[-(max_len // 2 - 1):]
    return text


# ----------------------------------------------------------------------
# CRS
# ----------------------------------------------------------------------
_EPSG_RE = re.compile(r"epsg[^0-9]*(?:[\d.]+[:/])*(\d+)\s*$", re.I)


def normalize_crs(value):
    """'urn:ogc:def:crs:EPSG::2180', '.../EPSG/0/2180', 'EPSG:2180' -> 'EPSG:2180'."""
    s = (value or "").strip()
    if not s:
        return ""
    up = s.upper()
    if up in ("CRS:84", "OGC:CRS84") or up.endswith("CRS84"):
        return "CRS:84"
    m = _EPSG_RE.search(s)
    if m:
        return f"EPSG:{int(m.group(1))}"
    return s


def choose_crs(available, preferred):
    """Pierwszy z preferowanych CRS obecny w liście dostępnych, inaczej pierwszy dostępny."""
    norm = [normalize_crs(c) for c in available or [] if c]
    norm = [c for c in norm if c]
    for p in preferred:
        p = normalize_crs(p)
        if p and p in norm:
            return p
    return norm[0] if norm else ""


def choose_tile_matrix_set(links, preferred, fallback_crs="EPSG:2180"):
    """WMTS: (id zestawu kafli, CRS) - pierwszy zgodny z preferowanym CRS, inaczej pierwszy dostępny."""
    for p in preferred:
        for tms_id, tms_crs in links:
            if normalize_crs(tms_crs) == normalize_crs(p):
                return tms_id, normalize_crs(p)
    if links:
        tms_id, tms_crs = links[0]
        return tms_id, normalize_crs(tms_crs) or fallback_crs
    return None


def pick_format(formats, preferred=("image/png", "image/png8", "image/jpeg", "image/jpg")):
    low = {f.lower(): f for f in formats or []}
    for p in preferred:
        if p in low:
            return low[p]
    return formats[0] if formats else ""


# ----------------------------------------------------------------------
# Capabilities
# ----------------------------------------------------------------------
@dataclass
class CapLayer:
    name: str
    title: str
    crs: list = field(default_factory=list)
    formats: list = field(default_factory=list)
    styles: list = field(default_factory=list)
    tile_matrix_sets: list = field(default_factory=list)  # [(id, crs)] - WMTS


@dataclass
class Capabilities:
    kind: str
    version: str = ""
    title: str = ""
    layers: list = field(default_factory=list)
    formats: list = field(default_factory=list)  # WMS: formaty GetMap
    error: str = ""


def _ln(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child(el, name):
    if el is None:
        return None
    for c in el:
        if _ln(c.tag) == name:
            return c
    return None


def _children(el, name):
    if el is None:
        return []
    return [c for c in el if _ln(c.tag) == name]


def _text(el, name):
    c = _child(el, name)
    return (c.text or "").strip() if c is not None and c.text else ""


def _texts(el, *names):
    out = []
    for name in names:
        for c in _children(el, name):
            if c.text and c.text.strip():
                out.extend(c.text.split())
    return out


def _dedupe(seq):
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _exception_text(root):
    texts = [t.strip() for t in root.itertext() if t and t.strip()]
    return " ".join(texts)[:500] or "Serwer zwrócił wyjątek usługi."


def parse_oapi_collections(data):
    """Lista kolekcji OGC API - Features (/collections, JSON) -> Capabilities('OAPIF')."""
    caps = Capabilities("OAPIF")
    try:
        doc = json.loads(data.decode("utf-8-sig") if isinstance(data, bytes) else data)
    except (ValueError, UnicodeDecodeError) as e:
        caps.error = f"Odpowiedź nie jest poprawnym JSON ({e})."
        return caps
    if not isinstance(doc, dict):
        caps.error = "Nieoczekiwana odpowiedź usługi OGC API."
        return caps
    caps.title = str(doc.get("title") or "")
    for col in doc.get("collections") or []:
        if not isinstance(col, dict) or not col.get("id"):
            continue
        if col.get("itemType", "feature") != "feature":
            continue
        crs = [normalize_crs(c) for c in col.get("crs") or [] if isinstance(c, str)]
        caps.layers.append(CapLayer(str(col["id"]), str(col.get("title") or col["id"]), _dedupe(crs)))
    if not caps.layers:
        caps.error = "Usługa OGC API nie udostępnia kolekcji obiektów."
    return caps


def parse_capabilities(data, kind):
    """Parsuje dokument Capabilities. Błędy są zwracane w polu `error`."""
    if kind == "OAPIF":
        return parse_oapi_collections(data)
    try:
        root = safexml.fromstring(data)
    except safexml.ParseError as e:
        return Capabilities(kind, error=f"Odpowiedź nie jest poprawnym XML ({e}).")

    root_name = _ln(root.tag)
    if root_name in ("ServiceExceptionReport", "ExceptionReport"):
        return Capabilities(kind, error=_exception_text(root))

    caps = Capabilities(kind, version=root.get("version", ""))
    parser = _PARSERS.get(kind)
    if parser is None:
        caps.error = f"Brak obsługi dodawania warstw dla usługi {kind}."
        return caps
    try:
        parser(root, caps)
    except (AttributeError, TypeError, ValueError) as e:  # nieoczekiwana struktura dokumentu
        caps.error = f"Nie udało się odczytać Capabilities: {e}"

    if not caps.error and not caps.layers:
        caps.error = (f"Dokument nie zawiera warstw {kind} "
                      f"(element główny: {root_name or '?'}).")
    return caps


def _service_title(root):
    return _text(_child(root, "Service"), "Title") or \
        _text(_child(root, "ServiceIdentification"), "Title")


def _parse_wms(root, caps):
    caps.title = _service_title(root)
    capability = _child(root, "Capability")
    get_map = _child(_child(capability, "Request"), "GetMap")
    caps.formats = _texts(get_map, "Format")

    def walk(layer, inherited_crs, inherited_styles):
        crs = _dedupe(inherited_crs + _texts(layer, "CRS", "SRS"))
        styles = _dedupe(inherited_styles + [_text(s, "Name") for s in _children(layer, "Style") if _text(s, "Name")])
        name = _text(layer, "Name")
        if name:
            caps.layers.append(CapLayer(name, _text(layer, "Title") or name, crs, [], styles))
        for sub in _children(layer, "Layer"):
            walk(sub, crs, styles)

    for top in _children(capability, "Layer"):
        walk(top, [], [])


def _parse_wfs(root, caps):
    caps.title = _service_title(root)
    for ft in _children(_child(root, "FeatureTypeList"), "FeatureType"):
        name = _text(ft, "Name")
        if not name:
            continue
        crs = _dedupe(_texts(ft, "DefaultCRS", "DefaultSRS", "SRS", "OtherCRS", "OtherSRS"))
        caps.layers.append(CapLayer(name, _text(ft, "Title") or name, crs))


def _parse_wmts(root, caps):
    caps.title = _service_title(root)
    contents = _child(root, "Contents")
    tms_crs = {_text(t, "Identifier"): _text(t, "SupportedCRS")
               for t in _children(contents, "TileMatrixSet")}
    for layer in _children(contents, "Layer"):
        name = _text(layer, "Identifier")
        if not name:
            continue
        styles = []
        for st in _children(layer, "Style"):
            ident = _text(st, "Identifier")
            if ident:
                if st.get("isDefault", "").lower() == "true":
                    styles.insert(0, ident)
                else:
                    styles.append(ident)
        links = []
        for link in _children(layer, "TileMatrixSetLink"):
            tid = _text(link, "TileMatrixSet")
            if tid:
                links.append((tid, tms_crs.get(tid, "")))
        crs = _dedupe([normalize_crs(c) for _, c in links if c])
        caps.layers.append(CapLayer(name, _text(layer, "Title") or name, crs,
                                    _texts(layer, "Format"), styles, links))


def _parse_wcs(root, caps):
    caps.title = _service_title(root)
    contents = _child(root, "Contents")
    for cs in _children(contents, "CoverageSummary"):
        name = _text(cs, "CoverageId") or _text(cs, "Identifier")
        if name:
            caps.layers.append(CapLayer(name, _text(cs, "Title") or name))
    # WCS 1.0.0
    for brief in _children(_child(root, "ContentMetadata"), "CoverageOfferingBrief"):
        name = _text(brief, "name")
        if name:
            caps.layers.append(CapLayer(name, _text(brief, "label") or name))


_PARSERS = {"WMS": _parse_wms, "WFS": _parse_wfs, "WMTS": _parse_wmts, "WCS": _parse_wcs}
