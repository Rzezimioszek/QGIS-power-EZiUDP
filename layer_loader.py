# -*- coding: utf-8 -*-
"""
Pobieranie Capabilities i tworzenie warstw QGIS (WMS, WMTS, WFS, WCS).

Adresy są budowane przez QgsDataSourceUri, więc parametry usług (np. ?map=)
nie są gubione, a CRS dobierany jest do projektu, jeśli usługa go oferuje.
"""
from qgis.core import (
    QgsDataSourceUri, QgsRasterLayer, QgsVectorLayer, QgsProject,
    QgsMessageLog, Qgis
)

from .core import ows
from . import net

LOG_TAG = "Power_EZiUDP"
FALLBACK_CRS = "EPSG:2180"


FetchError = net.NetError  # zgodność wsteczna


def http_get(url, timeout=20):
    """Zgodność wsteczna - zapytania idą przez sieć QGIS (proxy, uwierzytelnianie)."""
    return net.http_get(url, timeout=timeout)


def fetch_capabilities(ref):
    """Zwraca (Capabilities, adres). Rzuca NetError. Bezpieczne w wątku w tle."""
    url = ows.capabilities_url(ref)
    resp = net.http_get(url, timeout=30)
    caps = ows.parse_capabilities(resp.content, ref.kind)
    if caps.error:
        raise net.NetError(caps.error, url=url)
    return caps, url


def _preferred_crs():
    project = QgsProject.instance().crs().authid()
    return [c for c in (project, FALLBACK_CRS) if c]


def _encoded(uri):
    return bytes(uri.encodedUri().data()).decode("utf-8")


def _uri(base_url, **params):
    uri = QgsDataSourceUri()
    uri.setParam("url", base_url)
    for key, value in params.items():
        uri.setParam(key, value)
    return uri


def _wms_layer(ref, caps, cap_layer, title, **_opts):
    uri = _uri(ows.strip_service_params(ref.url), layers=cap_layer.name, styles="",
               format=ows.pick_format(caps.formats) or "image/png",
               crs=ows.choose_crs(cap_layer.crs, _preferred_crs()) or FALLBACK_CRS)
    return QgsRasterLayer(_encoded(uri), title, "wms")


def _wmts_layer(ref, caps, cap_layer, title, **_opts):
    chosen = ows.choose_tile_matrix_set(cap_layer.tile_matrix_sets, _preferred_crs(), FALLBACK_CRS)
    if chosen is None:
        return None
    uri = _uri(ows.strip_service_params(ref.url), layers=cap_layer.name,
               styles=cap_layer.styles[0] if cap_layer.styles else "default",
               format=ows.pick_format(cap_layer.formats) or "image/png",
               tileMatrixSet=chosen[0], crs=chosen[1])
    return QgsRasterLayer(_encoded(uri), title, "wms")


def _wcs_layer(ref, caps, cap_layer, title, **_opts):
    uri = _uri(ows.strip_service_params(ref.url), identifier=cap_layer.name)
    return QgsRasterLayer(_encoded(uri), title, "wcs")


def _wfs_uri(ref, cap_layer, version, restrict_extent, page_size):
    uri = _uri(ows.strip_service_params(ref.url), typename=cap_layer.name, version=version)
    if restrict_extent:
        uri.setParam("restrictToRequestBBOX", "1")
    if page_size:
        uri.setParam("pagingEnabled", "true")
        uri.setParam("pageSize", str(int(page_size)))
    project = QgsProject.instance().crs().authid()
    if project and project in [ows.normalize_crs(c) for c in cap_layer.crs]:
        uri.setParam("srsname", project)
    return uri.uri(False)


def _wfs_layer(ref, caps, cap_layer, title, restrict_extent=False, page_size=None):
    """Wersja z Capabilities, a gdy warstwa nie powstanie - negocjacja 'auto'."""
    layer = QgsVectorLayer(_wfs_uri(ref, cap_layer, caps.version or "auto", restrict_extent, page_size),
                           title, "WFS")
    if not layer.isValid() and caps.version:
        layer = QgsVectorLayer(_wfs_uri(ref, cap_layer, "auto", restrict_extent, page_size), title, "WFS")
    return layer


def _oapif_layer(ref, caps, cap_layer, title, restrict_extent=False, page_size=None):
    """OGC API - Features: adres strony głównej usługi + identyfikator kolekcji."""
    base = ref.url.strip().rstrip("/")
    if base.endswith("/collections"):
        base = base[:-len("/collections")]
    uri = _uri(base, typename=cap_layer.name)
    if restrict_extent:
        uri.setParam("restrictToRequestBBOX", "1")
    if page_size:
        uri.setParam("pageSize", str(int(page_size)))
    project = QgsProject.instance().crs().authid()
    if project and project in [ows.normalize_crs(c) for c in cap_layer.crs]:
        uri.setParam("srsname", project)
    return QgsVectorLayer(uri.uri(False), title, "OAPIF")


_LAYER_FACTORIES = {"WMS": _wms_layer, "WMTS": _wmts_layer, "WCS": _wcs_layer, "WFS": _wfs_layer,
                    "OAPIF": _oapif_layer}


def make_layer(ref, caps, cap_layer, restrict_extent=False, page_size=None):
    """Tworzy (jeszcze niedodaną) warstwę QGIS. Zwraca None dla nieobsługiwanego typu."""
    factory = _LAYER_FACTORIES.get(ref.kind)
    if factory is None:
        return None
    return factory(ref, caps, cap_layer, cap_layer.title or cap_layer.name,
                   restrict_extent=restrict_extent, page_size=page_size)


def add_layers(ref, caps, names, restrict_extent=False, page_size=None):
    """Dodaje wybrane warstwy do projektu. Zwraca (dodane, nieudane)."""
    by_name = {item.name: item for item in caps.layers}
    added, failed = [], []
    for name in names:
        cap_layer = by_name.get(name)
        layer = make_layer(ref, caps, cap_layer, restrict_extent, page_size) if cap_layer else None
        if layer is not None and layer.isValid():
            QgsProject.instance().addMapLayer(layer)
            added.append(name)
        else:
            if layer is not None:
                QgsMessageLog.logMessage(
                    f"Nieprawidłowa warstwa {ref.kind} {name}: {layer.source()}", LOG_TAG, Qgis.MessageLevel.Warning)
            failed.append(name)
    return added, failed
