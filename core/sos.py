# -*- coding: utf-8 -*-
"""SOS (1.0 / 2.0): oferty z GetCapabilities i stacje z GetFeatureOfInterest."""
from dataclasses import dataclass, field

from . import xmlutil as X
from .ows import strip_service_params, add_query_params


@dataclass
class SosOffering:
    identifier: str
    name: str = ""
    procedures: list = field(default_factory=list)
    properties: list = field(default_factory=list)
    time_begin: str = ""
    time_end: str = ""
    response_formats: list = field(default_factory=list)


@dataclass
class SosCapabilities:
    title: str = ""
    provider: str = ""
    version: str = ""
    offerings: list = field(default_factory=list)


@dataclass
class SosFeature:
    identifier: str
    name: str = ""
    srs: str = ""
    coords: tuple = ()   # liczby w kolejności z GML (oś wg srsName)


def _value(el):
    """Tekst albo xlink:href (SOS 1.0 używa odnośników)."""
    if el is None:
        return ""
    return (el.text or "").strip() or el.get(X.XLINK_HREF, "").strip()


def parse_capabilities(data):
    root = X.parse(data)
    exc = X.exception_text(root)
    if exc:
        raise X.XmlError(exc)
    caps = SosCapabilities(version=root.get("version", ""))
    sid = X.child(root, "ServiceIdentification")
    caps.title = X.text(X.child(sid, "Title"))
    caps.provider = X.text(X.child(X.child(root, "ServiceProvider"), "ProviderName"))
    for off in X.descendants(root, "ObservationOffering"):
        ident = _value(X.child(off, "identifier")) or X.gml_id(off)
        o = SosOffering(identifier=ident, name=_value(X.child(off, "name")))
        o.procedures = [v for v in (_value(p) for p in X.children(off, "procedure")) if v]
        props = X.children(off, "observableProperty") + X.children(off, "observedProperty")
        o.properties = [v for v in (_value(p) for p in props) if v]
        o.response_formats = [v for v in (_value(p) for p in X.children(off, "responseFormat")) if v]
        o.time_begin = X.text(X.first(off, "beginPosition"))
        o.time_end = X.text(X.first(off, "endPosition"))
        caps.offerings.append(o)
    if not caps.offerings and not caps.title:
        raise X.XmlError(f"To nie wygląda na GetCapabilities SOS (element główny: {X.ln(root.tag)}).")
    return caps


def capabilities_url(url):
    return add_query_params(strip_service_params(url), {"service": "SOS", "request": "GetCapabilities"})


def foi_url(url, version="2.0.0"):
    return add_query_params(strip_service_params(url), {
        "service": "SOS", "version": version or "2.0.0", "request": "GetFeatureOfInterest"})


def observation_url(url, offering, version="2.0.0"):
    return add_query_params(strip_service_params(url), {
        "service": "SOS", "version": version or "2.0.0", "request": "GetObservation", "offering": offering})


FEATURE_TAGS = ("SF_SpatialSamplingFeature", "SF_SamplingPoint", "SamplingPoint", "MonitoringPoint",
                "EnvironmentalMonitoringFacility")


def parse_features(data):
    root = X.parse(data)
    exc = X.exception_text(root)
    if exc:
        raise X.XmlError(exc)
    features, seen = [], set()
    candidates = [d for d in root.iter() if X.ln(d.tag) in FEATURE_TAGS]
    for f in candidates:
        point = X.first(f, "Point")
        pos = X.first(point, "pos") if point is not None else None
        if pos is None or not (pos.text or "").strip():
            continue
        try:
            coords = tuple(float(v) for v in pos.text.split()[:2])
        except ValueError:
            continue
        ident = X.text(X.child(f, "identifier")) or X.gml_id(f)
        if ident in seen:
            continue
        seen.add(ident)
        srs = point.get("srsName", "") or pos.get("srsName", "")
        features.append(SosFeature(ident, X.text(X.child(f, "name")), srs, coords))
    return features


def axis_is_authority_order(srs):
    """URN/URI EPSG (np. urn:ogc:def:crs:EPSG::4326) - kolejność osi wg EPSG (dla 4326: szer., dł.)."""
    s = (srs or "").lower()
    return s.startswith("urn:") or "opengis.net/def/crs" in s
