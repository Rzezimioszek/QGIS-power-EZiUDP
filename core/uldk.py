# -*- coding: utf-8 -*-
"""Budowa zapytań i parsowanie odpowiedzi ULDK (https://uldk.gugik.gov.pl). Bez QGIS."""
import re
from urllib.parse import urlencode

ULDK_URL = "https://uldk.gugik.gov.pl/"
ATTRIBUTION = "Źródło: Główny Urząd Geodezji i Kartografii (GUGiK), Usługa Lokalizacji Działek Katastralnych (ULDK)"
ATTRIBUTION_SHORT = "Źródło: GUGiK, ULDK"

# poziom wyszukiwania -> (obiekt w nazwie żądania, pole nazwy w result)
LEVELS = {
    "wojewodztwa": ("Voivodeship", "voivodeship"),
    "powiaty": ("County", "county"),
    "gminy": ("Commune", "commune"),
}


class UldkError(Exception):
    pass


def level_from_teryt(teryt):
    """Poziom jednostki na podstawie kodu: WW, WWPP, WWPPGG_R."""
    t = str(teryt or "").strip()
    if re.fullmatch(r"\d{6}_\d", t):
        return "gminy"
    if re.fullmatch(r"\d{4}", t):
        return "powiaty"
    if re.fullmatch(r"\d{2}", t):
        return "wojewodztwa"
    return None


def _result_fields(level):
    return ["teryt", LEVELS[level][1], "geom_wkt"]


def url_by_xy(x, y, level, srid=2180):
    """x, y - współrzędne w kolejności WKT (dla EPSG:2180: wschód, północ)."""
    obj, _ = LEVELS[level]
    params = {
        "request": f"Get{obj}ByXY",
        "xy": f"{x:.2f},{y:.2f},{srid}",
        "result": ",".join(_result_fields(level)),
        "srid": "2180",
    }
    return ULDK_URL + "?" + urlencode(params, safe=",")


def url_by_id(teryt, level):
    obj, _ = LEVELS[level]
    params = {
        "request": f"Get{obj}ById",
        "id": str(teryt).strip(),
        "result": ",".join(_result_fields(level)),
        "srid": "2180",
    }
    return ULDK_URL + "?" + urlencode(params, safe=",")


def parse_response(text, level):
    """Zwraca listę słowników {'teryt', 'name', 'wkt'} (WKT w EPSG:2180).

    Odpowiedź: 1. linia - status ('0' = OK, '-1 ...' = błąd), kolejne - pola rozdzielone '|'.
    """
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    lines = [item.strip() for item in (text or "").replace("\r", "").split("\n") if item.strip()]
    if not lines:
        raise UldkError("Pusta odpowiedź ULDK.")
    status = lines[0]
    if not re.fullmatch(r"\d+", status):
        raise UldkError(status[:300])
    if status != "0" and len(lines) == 1:
        raise UldkError(f"ULDK: status {status}")

    out = []
    for line in lines[1:]:
        parts = line.split("|")
        if len(parts) < 3:
            continue
        teryt, name, wkt = parts[0].strip(), parts[1].strip(), "|".join(parts[2:]).strip()
        wkt = re.sub(r"^SRID=\d+;", "", wkt)
        if not wkt:
            continue
        out.append({"teryt": teryt, "name": name, "wkt": wkt, "level": level})
    if not out:
        raise UldkError("ULDK nie zwróciło jednostki dla wskazanego miejsca.")
    return out
