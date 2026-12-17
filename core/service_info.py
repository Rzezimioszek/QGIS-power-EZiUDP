# -*- coding: utf-8 -*-
"""Co oferuje usługa - odczyt z dokumentu GetCapabilities (WMS, WMTS, WFS, WCS, CSW).

Przeniesione z zakładki „Usługa” wtyczki Power OGC. Wynik to lista sekcji (Section):
  - możliwości: wiersze tak / nie / uwaga (stronicowanie, filtry, GetFeatureInfo, REST…),
  - parametry: etykieta + wartość (limity, formaty, układy współrzędnych, dostawca…),
  - operacje: zapytania z metodami HTTP i parametrami ogłaszanymi przez usługę.

Moduł nie importuje QGIS - można go testować zwykłym Pythonem.
"""
import re
from dataclasses import dataclass, field

from . import safexml
from .ows import normalize_crs, parse_capabilities

YES, NO, WARN, UNKNOWN = "yes", "no", "warn", "unknown"
SUPPORTED_KINDS = ("WMS", "WMTS", "WFS", "WCS", "CSW")


@dataclass
class Param:
    label: str
    value: str = ""
    state: str = ""              # YES | NO | WARN | UNKNOWN | "" (zwykła wartość)
    tip: str = ""


@dataclass
class Section:
    title: str
    items: list = field(default_factory=list)

    def add(self, label, value="", state="", tip=""):
        """Wiersze bez wartości są pomijane; wiersze ze stanem są pokazywane zawsze."""
        value = " ".join(str(value).split()) if value is not None else ""
        if value or state:
            self.items.append(Param(label, value, state, tip))


@dataclass
class ServiceInfo:
    kind: str
    version: str = ""
    title: str = ""
    sections: list = field(default_factory=list)
    error: str = ""


# --------------------------------------------------------------------------- XML

def local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def child(el, name):
    if el is None:
        return None
    for c in el:
        if local(c.tag) == name:
            return c
    return None


def children(el, name):
    return [c for c in el if local(c.tag) == name] if el is not None else []


def text(el, name, default=""):
    c = child(el, name)
    return (c.text or "").strip() if c is not None and c.text else default


def _flag(value):
    return UNKNOWN if value is None else (YES if value else NO)


def _join(values):
    return ", ".join(dict.fromkeys(v for v in values if v))


def _texts(el, name):
    return [c.text.strip() for c in children(el, name) if c.text and c.text.strip()]


def _find(el, *path):
    for name in path:
        if el is None:
            return None
        el = child(el, name)
    return el


def _desc(root, name):
    return [e for e in root.iter() if local(e.tag) == name]


def _href(el):
    if el is None:
        return ""
    for k, v in el.attrib.items():
        if local(k) == "href":
            return v.strip()
    return ""


def _int(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _num(n):
    return f"{n:,}".replace(",", " ")


# --------------------------------------------------------------------------- OWS Common

class _Operation:
    def __init__(self, name):
        self.name, self.methods, self.encodings, self.params = name, [], [], {}


class _Ows:
    """OperationsMetadata (WFS 1.1+, WMTS, WCS 1.1+, CSW) albo Capability/Request (WMS, WFS/WCS 1.0)."""

    def __init__(self, root):
        self.ops, self.params, self.constraints = {}, {}, {}
        om = child(root, "OperationsMetadata")
        if om is not None:
            self._read_operations_metadata(om)
        req = _find(root, "Capability", "Request")
        for op in (req if req is not None else []):
            if isinstance(op.tag, str):
                self._read_request(op)
        for conf in _desc(root, "Conformance"):      # fes:Filter_Capabilities/Conformance
            for c in children(conf, "Constraint"):
                self._constraint(c)

    def _read_operations_metadata(self, om):
        for op in children(om, "Operation"):
            o = self._op(op.get("name") or "")
            for m in ("Get", "Post"):
                for el in _desc(op, m):
                    o.methods.append(m.upper())
                    for c in children(el, "Constraint"):
                        if (c.get("name") or "").lower() == "getencoding":
                            o.encodings += self._domain(c)[1]
            for p in children(op, "Parameter"):
                o.params[p.get("name") or ""] = self._domain(p)
            for c in children(op, "Constraint"):
                self._constraint(c)
        for p in children(om, "Parameter"):
            self.params[p.get("name") or ""] = self._domain(p)
        for c in children(om, "Constraint"):
            self._constraint(c)

    def _read_request(self, op):
        o = self._op(local(op.tag))
        for m in ("Get", "Post"):
            o.methods += [m.upper()] * bool(_desc(op, m))
        formats = _texts(op, "Format")
        for rf in children(op, "ResultFormat"):
            formats += [local(x.tag) for x in rf if isinstance(x.tag, str)]
        if formats:
            o.params["format"] = ("", formats)

    def _op(self, name):
        return self.ops.setdefault(name, _Operation(name))

    def _constraint(self, el):
        self.constraints.setdefault((el.get("name") or "").lower(), self._domain(el))

    @staticmethod
    def _domain(el):
        """(wartość domyślna, [wartości dozwolone]) dla ows:Parameter / ows:Constraint."""
        default, values = "", []
        for e in el.iter():
            t = (e.text or "").strip()
            tag = local(e.tag)
            if tag == "DefaultValue":
                default = t
            elif tag == "Value" and t:
                values.append(t)
            elif tag == "Range":
                values.append(f"{text(e, 'MinimumValue')}…{text(e, 'MaximumValue')}")
        return default, values

    def has(self, name):
        return name in self.ops

    def flag(self, name):
        """True / False / None, gdy usługa tego nie deklaruje."""
        d = self.constraints.get(name.lower())
        if d is None:
            return None
        value = (d[0] or (d[1][0] if d[1] else "")).upper()
        return {"TRUE": True, "FALSE": False}.get(value)

    def number(self, *names):
        for n in names:
            d = self.constraints.get(n.lower())
            if d is not None:
                v = _int(d[0] or (d[1][0] if d[1] else ""))
                if v:
                    return v
        return None

    def param(self, op, *names):
        pools = [self.ops[op].params] if op in self.ops else []
        for pool in pools + [self.params]:
            for key, (default, values) in pool.items():
                if key.lower() in names:
                    return values or ([default] if default else [])
        return []

    def section(self):
        sec = Section("Operacje i parametry zapytań")
        shared = [f"{k} = {_join(v[1] or [v[0]])}" for k, v in self.params.items()]
        for o in self.ops.values():
            params = [f"{k}: {_join(v[1] or [v[0]])}" if _join(v[1] or [v[0]]) else k for k, v in o.params.items()]
            methods = " / ".join(dict.fromkeys(o.methods + o.encodings))
            sec.add(o.name, " · ".join(([methods] if methods else []) + params) or "–")
        if shared:
            sec.add("Wszystkie operacje", " · ".join(shared))
        return sec


# --------------------------------------------------------------------------- sekcje wspólne

def _keywords(svc):
    kw = []
    for name in ("Keywords", "KeywordList", "keywords"):
        for box in children(svc, name):
            kw += (box.text or "").split(",") if not len(box) else [(k.text or "").strip() for k in box]
    return _join(k.strip() for k in kw)


def _general(root, version):
    """Tytuł, wersje, dostawca, kontakt, opłaty - z ServiceIdentification/Provider albo <Service>."""
    sec = Section("O usłudze")
    si = child(root, "ServiceIdentification")
    svc = si if si is not None else child(root, "Service")
    sp = child(root, "ServiceProvider")
    sec.add("Wersja", version)
    if si is not None:
        sec.add("Obsługiwane wersje", _join(
            x for v in _texts(si, "ServiceTypeVersion") for x in re.split(r"[,\s]+", v)))
    if svc is not None:
        sec.add("Opis", text(svc, "Abstract") or text(svc, "description"))
        sec.add("Słowa kluczowe", _keywords(svc))
    contact = _find(svc, "ContactInformation")
    if sp is not None:
        sec.add("Dostawca", text(sp, "ProviderName"))
        sec.add("Strona", _href(child(sp, "ProviderSite")))
        for label, tag in (("Kontakt", "IndividualName"), ("E-mail", "ElectronicMailAddress"), ("Telefon", "Voice")):
            sec.add(label, _join((e.text or "").strip() for e in _desc(sp, tag)))
    elif contact is not None:
        for label, tag in (("Dostawca", "ContactOrganization"), ("Kontakt", "ContactPerson"),
                           ("E-mail", "ContactElectronicMailAddress"), ("Telefon", "ContactVoiceTelephone")):
            sec.add(label, _join((e.text or "").strip() for e in _desc(contact, tag)))
    if svc is not None:
        sec.add("Opłaty", _join(text(svc, t) for t in ("Fees", "fees")))
        sec.add("Ograniczenia dostępu", _join(text(svc, t) for t in ("AccessConstraints", "accessConstraints")))
    sec.add("Numer aktualizacji (updateSequence)", root.get("updateSequence") or "")
    return sec


def _inspire(root):
    sec = Section("INSPIRE")
    for ext in _desc(root, "ExtendedCapabilities") + _desc(root, "ExtendedCapabilities_Type"):
        if "inspire" not in ext.tag.lower():
            continue
        sec.add("Typ usługi", _join((e.text or "").strip() for e in _desc(ext, "SpatialDataServiceType")))
        sec.add("Języki", _join((e.text or "").strip() for e in _desc(ext, "Language")))
        sec.add("Rekord metadanych", _join(
            text(e, "URL") for e in _desc(ext, "MetadataUrl") + _desc(ext, "MetadataURL")))
        sec.add("Zgodność", _join((e.text or "").strip() for e in _desc(ext, "Degree")))
        break
    return sec


def _crs_of_layers(layers, sec):
    """Układy wspólne dla wszystkich warstw - na początku listy."""
    counts = {}
    for lyr in layers:
        for c in dict.fromkeys(normalize_crs(x) for x in lyr.crs):
            if c:
                counts[c] = counts.get(c, 0) + 1
    if counts:
        ordered = sorted(counts, key=lambda c: -counts[c])
        sec.add(f"Układy współrzędnych ({len(ordered)})", ", ".join(ordered))


_OPERATORS = {"equalto": "=", "notequalto": "≠", "lessthan": "<", "greaterthan": ">", "lessthanequalto": "≤",
              "lessthanorequalto": "≤", "greaterthanequalto": "≥", "greaterthanorequalto": "≥",
              "nullcheck": "Null", "simple_comparisons": "=, ≠, <, >, ≤, ≥"}


def _filter_operators(caps):
    comp, spatial, temporal, funcs = [], [], [], []
    for e in caps.iter():
        tag, name = local(e.tag), e.get("name") or ""
        if tag == "ComparisonOperator":
            comp.append(name or (e.text or "").strip())
        elif tag == "SpatialOperator":
            spatial.append(name)
        elif tag == "TemporalOperator":
            temporal.append(name)
        elif tag in ("Function", "FunctionName", "Function_Name"):
            funcs.append(name or (e.text or "").strip())
        elif tag in ("Spatial_Operators", "Comparison_Operators"):       # WFS 1.0
            (spatial if tag.startswith("S") else comp).extend(local(x.tag) for x in e if isinstance(x.tag, str))
    return comp, spatial, temporal, funcs


def _filters(root, sec):
    caps = next(iter(_desc(root, "Filter_Capabilities")), None)
    if caps is None:
        return
    comp, spatial, temporal, funcs = _filter_operators(caps)
    names = [_OPERATORS.get(c.lower(), c) for c in (re.sub(r"^PropertyIs", "", x) for x in comp)]
    sec.add("Filtry atrybutowe", _join(names), _flag(bool(comp)))
    sec.add("Filtry przestrzenne", _join(spatial), _flag(bool(spatial)))
    sec.add("Filtry czasowe", _join(temporal), _flag(bool(temporal)))
    if funcs:
        sec.add("Funkcje w filtrach", _join(funcs), YES)


# --------------------------------------------------------------------------- jedna funkcja na typ usługi

def _wfs_paging(caps, ows, f):
    v2 = caps.version.startswith("2")
    paging = ows.flag("ImplementsResultPaging")
    page = ows.number("CountDefault", "DefaultMaxFeatures")
    if paging:
        f.add("Stronicowanie", f"domyślna strona: {_num(page)} obiektów" if page else "", YES)
    elif paging is False or not v2:
        why = "" if v2 else f"WFS {caps.version} nie definiuje stronicowania"
        if page:
            why = f"serwer zwraca najwyżej {_num(page)} obiektów na zapytanie – duże warstwy mogą być niekompletne"
        f.add("Stronicowanie", why, WARN if page else NO)
    else:
        f.add("Stronicowanie", "nie zadeklarowano", UNKNOWN)
    return page


def _wfs(root, caps, ows):
    f, lim = Section("Możliwości"), Section("Limity i formaty")
    v2 = caps.version.startswith("2")
    page = _wfs_paging(caps, ows, f)
    _filters(root, f)
    if v2 or ows.flag("ImplementsSorting") is not None:
        f.add("Sortowanie", "", _flag(ows.flag("ImplementsSorting")))
    if v2:
        joins = [label for name, label in (("ImplementsStandardJoins", "atrybutowe"),
                                           ("ImplementsSpatialJoins", "przestrzenne"),
                                           ("ImplementsTemporalJoins", "czasowe")) if ows.flag(name)]
        f.add("Złączenia warstw", _join(joins), _flag(bool(joins)))
        f.add("Zapytania zapisane (stored queries)", "", _flag(ows.has("ListStoredQueries")))
    edit = ows.flag("ImplementsTransactionalWFS")
    f.add("Edycja (WFS-T)", "", _flag(ows.has("Transaction") if edit is None else edit))
    f.add("Blokowanie obiektów", "", _flag(bool(ows.flag("ImplementsLockingWFS")) or ows.has("LockFeature")))
    lim.add("Warstwy", len(caps.layers))
    lim.add("Limit obiektów na zapytanie", _num(page) if page else "")
    lim.add("Wersje protokołu", _join(ows.param("GetCapabilities", "acceptversions")))
    lim.add("Formaty wyjściowe", _join(ows.param("GetFeature", "outputformat", "format")))
    _crs_of_layers(caps.layers, lim)
    return [f, lim]


def _named_layers_with_legend(layers):
    return sum(1 for e in layers if any(_desc(s, "LegendURL") for s in children(e, "Style")))


def _getmap_formats(caps, ows):
    """Formaty GetMap w całości (np. 'image/png; mode=8bit'), a gdy ich brak - z parsera warstw."""
    return ows.param("GetMap", "format") or caps.formats


def _wms_features(root, caps, ows, f):
    layers = [e for e in _desc(root, "Layer") if text(e, "Name")]
    queryable = sum(1 for e in layers if (e.get("queryable") or "").lower() in ("1", "true"))
    info_op = ows.has("GetFeatureInfo")
    if info_op:
        f.add("Informacja o obiekcie (GetFeatureInfo)", f"{queryable} z {len(layers)} warstw",
              YES if queryable else WARN)
    else:
        f.add("Informacja o obiekcie (GetFeatureInfo)", "", NO)
    legends = _named_layers_with_legend(layers)
    f.add("Legenda", f"{legends} z {len(layers)} warstw" if legends else "",
          _flag(bool(legends) or ows.has("GetLegendGraphic")))
    transparent = [x for x in _getmap_formats(caps, ows) if "png" in x.lower() or "gif" in x.lower()]
    f.add("Przezroczyste tło", _join(transparent), _flag(bool(transparent)))
    dims = {}
    for e in _desc(root, "Dimension") + _desc(root, "Extent"):
        dims.setdefault((e.get("name") or "").lower(), (e.text or "").strip())
    f.add("Wymiar czasu", "", _flag("time" in dims))
    other = [d for d in dims if d not in ("time", "")]
    if other:
        f.add("Inne wymiary", _join(other), YES)
    sld = next(iter(_desc(root, "UserDefinedSymbolization")), None)
    f.add("Własne style (SLD)", "", _flag(sld is not None and (sld.get("SupportSLD") or "").lower() in ("1", "true")))
    scaled = sum(1 for e in layers if any(child(e, t) is not None for t in (
        "MinScaleDenominator", "MaxScaleDenominator", "ScaleHint")))
    if scaled:
        f.add("Zakresy skal", f"{scaled} z {len(layers)} warstw – poza zakresem skali niewidoczne", WARN)
    return dims


def _wms(root, caps, ows):
    f, lim = Section("Możliwości"), Section("Limity i formaty")
    dims = _wms_features(root, caps, ows, f)
    svc = child(root, "Service")
    w, h = (_int(text(svc, k)) for k in ("MaxWidth", "MaxHeight"))
    lim.add("Warstwy", len(caps.layers))
    lim.add("Maksymalny rozmiar obrazu", f"{w or '–'} × {h or '–'} px" if w or h else "")
    lim.add("Warstw w jednym zapytaniu", text(svc, "LayerLimit"))
    lim.add("Formaty obrazu", _join(_getmap_formats(caps, ows)))
    lim.add("Formaty GetFeatureInfo", _join(ows.param("GetFeatureInfo", "format")))
    lim.add("Zakres czasu", dims.get("time", ""))
    _crs_of_layers(caps.layers, lim)
    return [f, lim]


def _tile_matrix_sets(contents):
    tms, mercator = Section("Zestawy kafli (TileMatrixSet)"), False
    for t in children(contents, "TileMatrixSet"):
        crs = normalize_crs(text(t, "SupportedCRS"))
        mercator = mercator or crs in ("EPSG:3857", "EPSG:900913")
        mats = children(t, "TileMatrix")
        sizes = _join(f"{text(m, 'TileWidth')}×{text(m, 'TileHeight')}" for m in mats)
        scales = [s for s in (_float(text(m, "ScaleDenominator")) for m in mats) if s is not None]
        rng = f"1:{max(scales):,.0f} – 1:{min(scales):,.0f}".replace(",", " ") if scales else ""
        tms.add(text(t, "Identifier"), " · ".join(x for x in (
            crs, f"poziomów: {len(mats)}", sizes + " px" if sizes else "", rng) if x))
    return tms, mercator


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _wmts(root, caps, ows):
    f, lim = Section("Możliwości"), Section("Limity i formaty")
    contents = child(root, "Contents")
    layers = children(contents, "Layer")
    enc = [e.upper() for o in ows.ops.values() for e in o.encodings]
    rest = any(e.startswith("REST") for e in enc) or any(children(e, "ResourceURL") for e in layers)
    f.add("Zapytania KVP (GetTile)", "", _flag("KVP" in enc or (ows.has("GetTile") and not enc)))
    f.add("Adresy REST", "", _flag(rest))
    f.add("Informacja o obiekcie (GetFeatureInfo)", "",
          _flag(ows.has("GetFeatureInfo") or any(children(e, "InfoFormat") for e in layers)))
    legends = _named_layers_with_legend(layers)
    f.add("Legenda", f"{legends} z {len(layers)} warstw" if legends else "", _flag(bool(legends)))
    dims = _join(text(d, "Identifier") for e in layers for d in children(e, "Dimension"))
    f.add("Wymiary (np. czas)", dims, _flag(bool(dims)))
    tms, mercator = _tile_matrix_sets(contents)
    f.add("Web Mercator (EPSG:3857)", "", _flag(mercator))
    lim.add("Warstwy", len(caps.layers))
    lim.add("Formaty obrazu", _join(x for lyr in caps.layers for x in lyr.formats))
    lim.add("Formaty GetFeatureInfo", _join(x for e in layers for x in _texts(e, "InfoFormat")))
    _crs_of_layers(caps.layers, lim)
    return [f, lim, tms]


_WCS_PROFILES = (("Wycinanie przestrzenne", "wcs/2.0/conf/core"),
                 ("Zmiana układu (CRS wyjściowy)", "service-extension_crs"),
                 ("Skalowanie", "service-extension_scaling"),
                 ("Wybór kanałów", "range-subsetting"),
                 ("Interpolacja", "service-extension_interpolation"),
                 ("GeoTIFF", "geotiff-coverage"),
                 ("Przetwarzanie (WCPS)", "processcoverages"),
                 ("Edycja (WCS-T)", "transaction"))


def _wcs(root, caps, ows):
    f, lim = Section("Możliwości"), Section("Limity i formaty")
    profiles = [p.lower() for p in _texts(child(root, "ServiceIdentification"), "Profile")]
    formats = _join(e.text.strip() for e in _desc(root, "formatSupported") if e.text) or _join(
        e.text.strip() for e in _desc(root, "SupportedFormat") + _desc(root, "formats") if e.text)
    if profiles:
        for label, part in _WCS_PROFILES:
            ok = any(part in p for p in profiles)
            ok = ok or (part == "wcs/2.0/conf/core" and any("wcs_2.0" in p for p in profiles))
            ok = ok or (part == "geotiff-coverage" and "tif" in formats.lower())
            f.add(label, "", _flag(ok))
    else:
        f.add("Wycinanie przestrzenne", "", _flag(ows.has("GetCoverage")))
        f.add("DescribeCoverage", "", _flag(ows.has("DescribeCoverage")))
    lim.add("Pokrycia", len(caps.layers))
    lim.add("Formaty wyjściowe", formats)
    crs = list(dict.fromkeys(normalize_crs(e.text) for e in _desc(root, "crsSupported") if e.text))
    if crs:
        lim.add(f"Układy współrzędnych ({len(crs)})", ", ".join(crs))
    lim.add("Interpolacja", _join((e.text or "").strip().split("/")[-1] for e in _desc(
        root, "InterpolationSupported") + _desc(root, "interpolationMethod")))
    return [f, lim]


def _csw(root, _caps, ows):
    f, lim = Section("Możliwości"), Section("Limity i formaty")
    schemas = ows.param("GetRecords", "outputschema")
    f.add("Rekordy ISO 19139", "", _flag(any("gmd" in s for s in schemas) if schemas else None))
    langs = ows.param("GetRecords", "constraintlanguage")
    f.add("Zapytania CQL", "", _flag(any("CQL" in x.upper() for x in langs) if langs else None))
    _filters(root, f)
    f.add("Rekord po identyfikatorze (GetRecordById)", "", _flag(ows.has("GetRecordById")))
    f.add("Harvesting", "", _flag(ows.has("Harvest")))
    f.add("Edycja (CSW-T)", "", _flag(ows.has("Transaction")))
    lim.add("Formaty wyjściowe", _join(ows.param("GetRecords", "outputformat")))
    lim.add("Schematy rekordów", _join(schemas))
    lim.add("Typy rekordów", _join(ows.param("GetRecords", "typenames")))
    queryables = [v for k, (_d, vals) in ows.constraints.items() if "queryables" in k for v in vals]
    lim.add(f"Pola do wyszukiwania ({len(queryables)})", _join(queryables))
    return [f, lim]


_BUILDERS = {"WFS": _wfs, "WMS": _wms, "WMTS": _wmts, "WCS": _wcs, "CSW": _csw}


def _service_title(root):
    return text(child(root, "Service"), "Title") or text(child(root, "ServiceIdentification"), "Title")


def from_capabilities(data, kind):
    """Dokument GetCapabilities (bytes) -> ServiceInfo. Błędy w polu `error`."""
    if kind not in _BUILDERS:
        return ServiceInfo(kind, error=f"Brak opisu możliwości dla usługi {kind}.")
    try:
        root = safexml.fromstring(data)
    except safexml.ParseError as e:
        return ServiceInfo(kind, error=f"Odpowiedź nie jest poprawnym XML ({e}).")
    if local(root.tag) in ("ServiceExceptionReport", "ExceptionReport"):
        msg = " ".join(t.strip() for t in root.itertext() if t and t.strip())[:500]
        return ServiceInfo(kind, error=msg or "Serwer zwrócił wyjątek usługi.")
    caps = parse_capabilities(data, kind) if kind != "CSW" else None
    if caps is None or (caps.error and not caps.layers):
        caps = _Caps(kind, root.get("version", ""))
    info = ServiceInfo(kind, version=caps.version, title=_service_title(root))
    ows = _Ows(root)
    sections = _BUILDERS[kind](root, caps, ows) + [ows.section(), _general(root, caps.version), _inspire(root)]
    info.sections = [s for s in sections if s.items]
    return info


@dataclass
class _Caps:
    """Minimalny odpowiednik ows.Capabilities (CSW, dokumenty bez warstw)."""
    kind: str
    version: str = ""
    layers: list = field(default_factory=list)
    formats: list = field(default_factory=list)
