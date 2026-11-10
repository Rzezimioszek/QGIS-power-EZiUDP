# -*- coding: utf-8 -*-
"""
Bezpieczne parsowanie XML z usług sieciowych.

Jeśli dostępny jest pakiet defusedxml - używamy go. W przeciwnym razie odrzucamy dokumenty
z deklaracjami encji (<!ENTITY ...>), co blokuje ataki typu "billion laughs" i XXE
(odpowiada domyślnym ustawieniom defusedxml). Zwykły <!DOCTYPE ...> bez encji jest
dopuszczony, bo używają go np. dokumenty WMS 1.1.1. Parser expat nie pobiera
zewnętrznych DTD.
"""
import re
import xml.etree.ElementTree as _ET  # nosec B405 - parsowanie wyłącznie przez fromstring() poniżej

try:  # pragma: no cover - zależy od środowiska QGIS
    from defusedxml import ElementTree as _DEFUSED
    from defusedxml import DefusedXmlException as _DefusedError
except ImportError:  # pragma: no cover
    _DEFUSED = None
    _DefusedError = None

ParseError = _ET.ParseError
_ENTITY_DECL = re.compile(rb"<!ENTITY", re.IGNORECASE)


def fromstring(data):
    """Odpowiednik ElementTree.fromstring z blokadą encji. Rzuca ParseError."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    if _DEFUSED is not None:
        try:
            return _DEFUSED.fromstring(data)
        except _DefusedError as e:
            raise ParseError(f"Dokument XML odrzucony ze względów bezpieczeństwa: {e}")
    if _ENTITY_DECL.search(data):
        raise ParseError("Dokument XML zawiera deklaracje encji - odrzucony ze względów bezpieczeństwa.")
    return _ET.fromstring(data)  # nosec B314 - encje zablokowane powyżej, expat nie pobiera zewnętrznych DTD
