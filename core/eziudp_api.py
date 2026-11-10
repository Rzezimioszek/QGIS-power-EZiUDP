# -*- coding: utf-8 -*-
"""API EZiUDP: adresy zapytań, odpowiedzi JSON -> Zbior, pobieranie całej ewidencji partiami."""
from urllib.parse import urlencode

from .models import Zbior

EZIUDP_API = "https://integracja.gugik.gov.pl/eziudp/api.php"
PAGE_SIZE = 2000
MAX_PAGES = 500  # bezpiecznik


def search_url(teryt, rodzaj, organ="", fraza="", adres=""):
    params = {"teryt": teryt, "rodzaj": rodzaj, "nazwa": organ, "zbior": fraza, "adres": adres, "format": "json"}
    return f"{EZIUDP_API}?{urlencode(params)}"


def page_url(index, count=PAGE_SIZE):
    return f"{EZIUDP_API}?{urlencode({'format': 'json', 'count': count, 'index': index})}"


def _total(meta):
    if not isinstance(meta, dict):
        return 0
    try:
        return int(meta.get("count") or 0)
    except (TypeError, ValueError):
        return 0


def parse_page(data):
    """Odpowiedź API (lista [{metadata, data}] albo obiekt) -> (wpisy, liczba z metadanych)."""
    if data is None or not isinstance(data, (list, dict)):
        raise ValueError("niepoprawna odpowiedź API")
    entries, total = [], 0
    for result_set in data if isinstance(data, list) else [data]:
        if isinstance(result_set, dict):
            total = max(total, _total(result_set.get("metadata")))
            entries.extend(e for e in result_set.get("data") or [] if isinstance(e, dict))
    return entries, total


def zbiory_from_response(data, rodzaj=""):
    entries, _ = parse_page(data)
    return [Zbior.from_api(e, rodzaj) for e in entries]


def download_all(fetch_json, progress=None, cancelled=None, page_size=PAGE_SIZE):
    """Pobiera całą ewidencję stronami. fetch_json(url) -> dane JSON.

    Kończy na niepełnej stronie albo gdy strona nie wnosi nowych rekordów
    (API zignorowało stronicowanie).
    """
    zbiory, seen, index, total = [], set(), 0, 0
    for _page in range(MAX_PAGES):
        if cancelled is not None and cancelled():
            raise InterruptedError("Przerwano aktualizację.")
        batch, page_total = parse_page(fetch_json(page_url(index, page_size)))
        total = max(total, page_total)
        new = [e for e in batch if (e.get("idiip"), e.get("zbior")) not in seen]
        seen.update((e.get("idiip"), e.get("zbior")) for e in batch)
        zbiory.extend(Zbior.from_api(e) for e in new)
        if progress is not None and total:
            progress(min(95.0, 95.0 * len(zbiory) / total))
        if len(batch) < page_size or not new:
            break
        index += page_size
    if not zbiory:
        raise ValueError("API zwróciło pustą listę zbiorów")
    return zbiory
