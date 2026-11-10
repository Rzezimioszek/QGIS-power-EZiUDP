# -*- coding: utf-8 -*-
"""Normalizacja kodów TERYT używanych w wyszukiwaniu (bez zależności od QGIS)."""

# Etykieta z listy rodzajów w UI -> wartość parametru `rodzaj` API EZiUDP
UNIT_TYPES = {
    "powiaty": "powiaty",
    "gminy": "gminy",
    "wojewodztwa": "wojewodztwa",
    "jednostki centralne": "centralne",
    "centralne": "centralne",
}


def normalize_search_teryt(teryt, unit_label):
    """Zwraca (teryt, rodzaj) w postaci oczekiwanej przez API EZiUDP.

    Gminy są szukane po 6 cyfrach (WWPPGG), bo jedna gmina miejsko-wiejska
    ma w EZiUDP i ULDK różne kody rodzaju (_3, _4, _5).
    """
    rodzaj = UNIT_TYPES.get(unit_label, unit_label)
    teryt = (teryt or "").strip()
    digits = teryt.split("_")[0]
    if rodzaj == "powiaty":
        if len(digits) == 3 and digits.isdigit():
            digits = "0" + digits
        teryt = digits[:4]
    elif rodzaj == "wojewodztwa":
        if len(digits) == 1 and digits.isdigit():
            digits = "0" + digits
        teryt = digits[:2]
    elif rodzaj == "gminy":
        teryt = digits[:6]
    elif rodzaj == "centralne":
        teryt = "PL"
    return teryt, rodzaj


def teryt_prefix(teryt):
    """Prefiks do dopasowania jednostek w warstwach zasięgów (WW, WWPP, WWPPGG)."""
    digits = str(teryt or "").strip().split("_")[0]
    if len(digits) == 3 and digits.isdigit():
        return "0" + digits
    if len(digits) >= 6:
        return digits[:6]
    if len(digits) >= 4:
        return digits[:4]
    return digits[:2]
