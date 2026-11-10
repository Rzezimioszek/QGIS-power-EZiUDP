# -*- coding: utf-8 -*-
"""Pomocnicze funkcje XML niezależne od przestrzeni nazw (porównanie po nazwie lokalnej)."""
from . import safexml

XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
GML_ID_ATTRS = ("{http://www.opengis.net/gml/3.2}id", "{http://www.opengis.net/gml}id", "id")


class XmlError(Exception):
    pass


def parse(data):
    try:
        return safexml.fromstring(data)
    except safexml.ParseError as e:
        raise XmlError(f"Odpowiedź nie jest poprawnym XML ({e}).")


def ln(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def children(el, name=None):
    if el is None:
        return []
    return [c for c in el if name is None or ln(c.tag) == name]


def child(el, name):
    for c in children(el, name):
        return c
    return None


def descendants(el, name):
    if el is None:
        return []
    return [d for d in el.iter() if ln(d.tag) == name]


def first(el, name):
    for d in descendants(el, name):
        return d
    return None


def path(el, *names):
    """Zejście po kolejnych dzieciach; '*' = dowolne dziecko. Zwraca listę elementów."""
    current = [el] if el is not None else []
    for name in names:
        nxt = []
        for c in current:
            nxt.extend(children(c) if name == "*" else children(c, name))
        current = nxt
    return current


def text(el):
    """Tekst elementu ISO (CharacterString/Anchor/Date/...), a gdy go brak - tekst własny."""
    if el is None:
        return ""
    for c in el:
        if ln(c.tag) in ("CharacterString", "Anchor", "Date", "DateTime", "Decimal", "URL",
                         "LocalisedCharacterString", "Boolean", "Integer", "Real"):
            return (c.text or "").strip()
    return (el.text or "").strip()


def path_text(el, *names):
    for found in path(el, *names):
        t = text(found)
        if t:
            return t
    return ""


def exception_text(root):
    if ln(root.tag) in ("ExceptionReport", "ServiceExceptionReport"):
        return " ".join(t.strip() for t in root.itertext() if t and t.strip())[:400] or "Wyjątek usługi."
    return ""


def gml_id(el):
    for attr in GML_ID_ATTRS:
        if el.get(attr):
            return el.get(attr)
    return ""
