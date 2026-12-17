# -*- coding: utf-8 -*-
"""
Jednostki administracyjne: geometria z ULDK (dokładna) lub z plików GeoJSON (uproszczona),
transformacje do CRS mapy i podświetlenie na mapie.

Wewnętrznie wszystkie geometrie są w EPSG:2180.
"""
from dataclasses import dataclass

from qgis.PyQt.QtCore import QSettings
from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsGeometry, QgsProject,
    QgsFeatureRequest, QgsRectangle, QgsPointXY, QgsMessageLog, Qgis, QgsJsonUtils, QgsVectorLayer
)
from qgis.gui import QgsRubberBand

from .core import uldk
from .core.teryt import teryt_prefix
from . import net

CRS_2180 = QgsCoordinateReferenceSystem("EPSG:2180")
SETTINGS_SOURCE = "Power_EZiUDP/geometry_source"
SOURCE_AUTO, SOURCE_ULDK, SOURCE_OFFLINE = "auto", "uldk", "offline"
SOURCE_LABELS = {
    SOURCE_AUTO: "Automatycznie (ULDK, przy braku połączenia offline)",
    SOURCE_ULDK: "Zawsze ULDK (dokładna geometria)",
    SOURCE_OFFLINE: "Zawsze offline (uproszczona geometria)",
}
ULDK_TIMEOUT = 10


def load_geojson_layer(path, name):
    """Plik GeoJSON z katalogu wtyczki -> warstwa w pamięci (EPSG:2180).

    Nie przez OGR: warstwa OGR trzyma plik otwarty, a na Windowsie zablokowany plik
    uniemożliwia aktualizację wtyczki (instalator nie może usunąć starego katalogu).
    Zwraca None, gdy pliku nie da się odczytać.
    """
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    fields = QgsJsonUtils.stringToFields(text)
    features = QgsJsonUtils.stringToFeatureList(text, fields)
    layer = QgsVectorLayer("MultiPolygon?crs=EPSG:2180&index=yes", name, "memory")
    provider = layer.dataProvider()
    provider.addAttributes(fields.toList())
    layer.updateFields()
    for feat in features:
        if feat.hasGeometry():
            geom = QgsGeometry(feat.geometry())
            geom.convertToMultiType()
            feat.setGeometry(geom)
    provider.addFeatures(features)
    layer.updateExtents()
    return layer if layer.isValid() and layer.featureCount() else None


SETTINGS_KEEP_HIGHLIGHT = "Power_EZiUDP/keep_highlight"


def keep_highlight():
    """Czy zostawiać trwałe podświetlenie wybranej jednostki (domyślnie: tylko mignięcie)."""
    return QSettings().value(SETTINGS_KEEP_HIGHLIGHT, False, type=bool)


def geometry_source():
    value = QSettings().value(SETTINGS_SOURCE, SOURCE_AUTO, type=str)
    return value if value in SOURCE_LABELS else SOURCE_AUTO


@dataclass
class Unit:
    teryt: str
    name: str
    level: str
    geometry: QgsGeometry   # EPSG:2180
    source: str             # "ULDK" | "offline"


# ----------------------------------------------------------------- CRS
def canvas_crs(canvas):
    return canvas.mapSettings().destinationCrs()


def to_2180(point, src_crs):
    if src_crs == CRS_2180:
        return QgsPointXY(point)
    return QgsCoordinateTransform(src_crs, CRS_2180, QgsProject.instance()).transform(point)


def geom_to(geom_2180, dest_crs):
    g = QgsGeometry(geom_2180)
    if dest_crs.isValid() and dest_crs != CRS_2180:
        g.transform(QgsCoordinateTransform(CRS_2180, dest_crs, QgsProject.instance()))
    return g


def rect_to(rect, src_crs, dest_crs):
    if not dest_crs.isValid() or src_crs == dest_crs:
        return QgsRectangle(rect)
    return QgsCoordinateTransform(src_crs, dest_crs, QgsProject.instance()).transformBoundingBox(rect)


# ----------------------------------------------------------------- ULDK (w tle)
def uldk_at_point(x, y, level):
    """Wywoływać w zadaniu w tle. x, y w EPSG:2180."""
    response = net.http_get(uldk.url_by_xy(x, y, level), timeout=ULDK_TIMEOUT)
    return _units_from_uldk(response.text(), level)[0]


_BY_ID_CACHE = {}  # (poziom, teryt) -> Unit; granice jednostek zmieniają się rzadko


def uldk_by_id(teryt, level):
    """Wywoływać w zadaniu w tle. Wynik jest zapamiętywany na czas sesji QGIS."""
    key = (level, str(teryt).strip())
    if key not in _BY_ID_CACHE:
        response = net.http_get(uldk.url_by_id(teryt, level), timeout=ULDK_TIMEOUT)
        _BY_ID_CACHE[key] = _units_from_uldk(response.text(), level)[0]
    unit = _BY_ID_CACHE[key]
    return Unit(unit.teryt, unit.name, unit.level, QgsGeometry(unit.geometry), unit.source)


def _units_from_uldk(text, level):
    units = []
    for item in uldk.parse_response(text, level):
        geom = QgsGeometry.fromWkt(item["wkt"])
        if geom is None or geom.isNull() or geom.isEmpty():
            continue
        units.append(Unit(item["teryt"], item["name"], level, geom, "ULDK"))
    if not units:
        raise uldk.UldkError("ULDK zwróciło niepoprawną geometrię.")
    return units


# ----------------------------------------------------------------- offline (GeoJSON)
def _name_of(feature):
    names = feature.fields().names()
    for candidate in ("NAZWA", "Nazwa", "JPT_NAZWA_"):
        if candidate in names:
            return str(feature[candidate] or "")
    return ""


def offline_features_at_point(layer, point_2180):
    """Obiekty warstwy GeoJSON zawierające punkt (EPSG:2180)."""
    if layer is None or not layer.isValid():
        return []
    pt = QgsPointXY(point_2180)
    if layer.crs() != CRS_2180:
        pt = QgsCoordinateTransform(CRS_2180, layer.crs(), QgsProject.instance()).transform(pt)
    rect = QgsRectangle(pt.x() - 0.01, pt.y() - 0.01, pt.x() + 0.01, pt.y() + 0.01)
    point_geom = QgsGeometry.fromPointXY(pt)
    return [f for f in layer.getFeatures(QgsFeatureRequest().setFilterRect(rect))
            if f.geometry().contains(point_geom)]


def offline_unit(layer, feature, level):
    geom = QgsGeometry(feature.geometry())
    if layer.crs() != CRS_2180:
        geom.transform(QgsCoordinateTransform(layer.crs(), CRS_2180, QgsProject.instance()))
    return Unit(str(feature["TERYT"]), _name_of(feature), level, geom, "offline")


def offline_extent(layer, teryt):
    """Łączny zasięg (EPSG:2180) jednostek pasujących do TERYT; 'PL' - cały kraj."""
    if layer is None or not layer.isValid() or not teryt:
        return None
    teryt = str(teryt).strip()
    if teryt.upper() == "PL":
        rect = QgsRectangle(layer.extent())
    else:
        prefix = teryt_prefix(teryt)
        if not prefix.isdigit():
            return None
        rect = None
        request = QgsFeatureRequest().setFilterExpression(f"\"TERYT\" LIKE '{prefix}%'")
        for f in layer.getFeatures(request):
            bb = f.geometry().boundingBox()
            if rect is None:
                rect = QgsRectangle(bb)
            else:
                rect.combineExtentWith(bb)
    if rect is None or rect.isEmpty():
        return None
    return rect_to(rect, layer.crs(), CRS_2180)


# ----------------------------------------------------------------- podświetlenie
class UnitHighlight:
    """Podświetlenie wybranej jednostki - przerysowywane przy zmianie CRS mapy."""

    def __init__(self, canvas):
        self.canvas = canvas
        self.band = None
        self.geometry = None
        canvas.destinationCrsChanged.connect(self._redraw)

    def show(self, geom_2180):
        self.geometry = QgsGeometry(geom_2180)
        self._redraw()

    def _redraw(self):
        if self.geometry is None:
            return
        if self.band is None:
            self.band = QgsRubberBand(self.canvas)
            self.band.setFillColor(QColor(255, 200, 0, 50))
            self.band.setStrokeColor(QColor(230, 120, 0, 220))
            self.band.setWidth(2)
        g = geom_to(self.geometry, canvas_crs(self.canvas))
        self.band.setToGeometry(g, None)

    def clear(self):
        self.geometry = None
        if self.band is not None:
            self.band.reset()

    def remove(self):
        try:
            self.canvas.destinationCrsChanged.disconnect(self._redraw)
        except (TypeError, RuntimeError) as e:  # już rozłączone / mapa usunięta
            QgsMessageLog.logMessage(f"UnitHighlight.remove: {e}", "Power_EZiUDP", Qgis.MessageLevel.Info)
        if self.band is not None:
            try:
                self.band.reset()
                self.canvas.scene().removeItem(self.band)
            except RuntimeError as e:  # obiekt C++ już usunięty przy zamykaniu QGIS
                QgsMessageLog.logMessage(f"UnitHighlight.remove: {e}", "Power_EZiUDP", Qgis.MessageLevel.Info)
            self.band = None
