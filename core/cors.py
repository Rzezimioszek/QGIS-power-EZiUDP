# -*- coding: utf-8 -*-
"""Dostęp z przeglądarki (CORS) - ocena nagłówków odpowiedzi. Bez importów QGIS.

QGIS nie zważa na CORS, ale mapy w przeglądarce (OpenLayers, Leaflet, MapLibre…) tak: strona
z innej domeny może odczytać odpowiedź tylko wtedy, gdy serwer na to pozwala. Wysyłane są dwa
zapytania z nagłówkiem Origin obcej strony:
  GET      - adres GetCapabilities (proste zapytanie: czy serwer dopuszcza inne domeny?),
  OPTIONS  - zapytanie wstępne (preflight) przed POST z Content-Type (treść XML/JSON, własne nagłówki).
Przeniesione z wtyczki Power OGC (1.3.0).
"""
from .service_info import NO, WARN, YES, Param, Section

ORIGIN = "https://example.org"     # strona w domenie, której serwer nie może znać
PREFLIGHT_METHOD = "POST"
PREFLIGHT_HEADERS = "content-type"
TIP = ("Ma znaczenie dla stron WWW w innych domenach (OpenLayers, Leaflet, MapLibre…). "
       "Nie dotyczy QGIS ani innych programów desktopowych.")
PREFLIGHT_TIP = ("Przeglądarka pyta metodą OPTIONS przed POST z treścią XML/JSON (np. WFS GetFeature "
                 "w POST) albo przed wysłaniem nagłówków takich jak Authorization.")
LABEL_DOMAINS = "Zapytania z innych domen"
LABEL_PREFLIGHT = "Zapytania wstępne (POST, własne nagłówki)"


def _list(value):
    return [x.strip() for x in (value or "").split(",") if x.strip()]


def _simple(sec, headers, status, error):
    allow = headers.get("access-control-allow-origin", "").strip()
    if error and not headers:
        sec.add(LABEL_DOMAINS, f"nie sprawdzono: {error}", "", TIP)
    elif allow == "*":
        sec.add(LABEL_DOMAINS, "wszystkie domeny (Access-Control-Allow-Origin: *)", YES, TIP)
    elif allow == ORIGIN:
        sec.add(LABEL_DOMAINS, "wszystkie domeny – serwer powtarza domenę strony", YES, TIP)
        if "origin" not in [x.lower() for x in _list(headers.get("vary"))]:
            sec.add("Vary: Origin", "brak – pamięć podręczna może dać jednej domenie odpowiedź przeznaczoną dla innej",
                    WARN, "Serwer, który powtarza Origin, powinien wysyłać 'Vary: Origin'.")
    elif allow:
        sec.add(LABEL_DOMAINS, f"tylko: {allow}", WARN, "Strony w innych domenach są blokowane.")
    else:
        sec.add(LABEL_DOMAINS, "zablokowane – przeglądarki nie pozwalają stronom czytać odpowiedzi", NO,
                TIP + " Obrazy (WMS GetMap, kafle) nadal można wyświetlić; odczyt danych "
                      "(GetFeatureInfo, WFS, piksele) wymaga serwera pośredniczącego (proxy).")
    if allow:
        cred = headers.get("access-control-allow-credentials", "").strip().lower() == "true"
        ok = cred and allow != "*"
        sec.add("Z logowaniem (ciasteczka, uwierzytelnianie HTTP)", "" if ok else "niedozwolone",
                YES if ok else NO, "Access-Control-Allow-Credentials: true razem z nazwaną domeną.")
        sec.add("Nagłówki dostępne dla skryptów", ", ".join(_list(headers.get("access-control-expose-headers"))))


def _preflight(sec, headers, status, error):
    allow = headers.get("access-control-allow-origin", "").strip()
    if error and not headers:
        sec.add(LABEL_PREFLIGHT, f"nie sprawdzono: {error}", "", PREFLIGHT_TIP)
        return
    if not allow:
        sec.add(LABEL_PREFLIGHT, "zablokowane", NO, PREFLIGHT_TIP)
        return
    if status and not 200 <= status < 300:
        sec.add(LABEL_PREFLIGHT, f"serwer odpowiada na OPTIONS kodem HTTP {status}", NO, PREFLIGHT_TIP)
        return
    methods = _list(headers.get("access-control-allow-methods"))
    allowed = _list(headers.get("access-control-allow-headers"))
    # bez Allow-Methods przeglądarki i tak dopuszczają GET, HEAD i POST; Content-Type z wartością
    # XML/JSON musi być wymieniony w Allow-Headers (albo "*")
    post = not methods or "*" in methods or PREFLIGHT_METHOD in [m.upper() for m in methods]
    ctype = "*" in allowed or PREFLIGHT_HEADERS in [h.lower() for h in allowed]
    parts = [] if ctype else ["nagłówek Content-Type niedozwolony"]
    if methods:
        parts.append("metody: " + ", ".join(methods))
    if allowed:
        parts.append("nagłówki: " + ", ".join(allowed))
    age = headers.get("access-control-max-age", "").strip()
    if age.isdigit():
        parts.append(f"zapamiętywane przez {age} s")
    sec.add(LABEL_PREFLIGHT, "; ".join(parts), YES if post and ctype else WARN, PREFLIGHT_TIP)


def section(url, get, options):
    """get / options: (nagłówki: dict z nazwami małymi literami, status, błąd) albo None w trakcie sprawdzania."""
    sec = Section("Dostęp z przeglądarki (CORS)")
    if get is None or options is None:
        sec.items.append(Param("Sprawdzanie…", tip=TIP))
        return sec
    headers, status, error = get
    _simple(sec, headers, status, error)
    _preflight(sec, *options)
    if url.lower().startswith("http://"):
        sec.add("HTTPS", "strony serwowane przez HTTPS nie mogą używać adresu http:// (mixed content)", WARN)
    else:
        sec.add("HTTPS", "", YES)
    sec.add("Sprawdzono", f"{url} · Origin: {ORIGIN}" + (f" · HTTP {status}" if status else ""))
    return sec
