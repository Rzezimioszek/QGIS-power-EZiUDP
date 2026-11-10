# -*- coding: utf-8 -*-
"""CSW 2.0.2: wyszukanie metadanych zbioru (ISO 19139) po identyfikatorze z EZiUDP."""
import html
from dataclasses import dataclass, field

from . import xmlutil as X
from .ows import strip_service_params, add_query_params

GMD = "http://www.isotc211.org/2005/gmd"


@dataclass
class CswRecord:
    file_id: str = ""
    title: str = ""
    abstract: str = ""
    type: str = ""
    date: str = ""
    identifiers: list = field(default_factory=list)  # [(codeSpace, code)]
    keywords: list = field(default_factory=list)
    organisation: str = ""
    email: str = ""
    bbox: tuple = ()                                  # (W, S, E, N) w stopniach
    links: list = field(default_factory=list)         # [(nazwa/protokół, url)]
    lineage: str = ""

    def matches(self, record_id):
        """Czy rekord opisuje zbiór o identyfikatorze z EZiUDP (np. PL.PZGiK.2)."""
        rid = (record_id or "").strip().lower()
        if not rid:
            return False
        for cs, code in self.identifiers:
            cs, code = cs.strip().lower(), code.strip().lower()
            candidates = {code, f"{cs}{code}", f"{cs}.{code}", f"{cs.rstrip('.')}.{code}", f"{cs}/{code}"}
            if rid in candidates or code.endswith("/" + rid) or code.endswith("#" + rid):
                return True
        return False


def getrecords_url(csw_url, text, max_records=10, type_names="gmd:MD_Metadata"):
    """GetRecords (KVP) z filtrem OGC AnyText LIKE '%text%', odpowiedź w ISO 19139."""
    literal = (text or "").replace("<", "").replace(">", "").replace("&", "")
    constraint = ('<Filter xmlns="http://www.opengis.net/ogc"><PropertyIsLike wildCard="%" singleChar="_" '
                  f'escapeChar="\\"><PropertyName>AnyText</PropertyName><Literal>%{literal}%</Literal>'
                  '</PropertyIsLike></Filter>')
    params = {
        "SERVICE": "CSW", "VERSION": "2.0.2", "REQUEST": "GetRecords",
        "TYPENAMES": type_names, "NAMESPACE": f"xmlns(gmd={GMD})",
        "RESULTTYPE": "results", "ELEMENTSETNAME": "full", "OUTPUTSCHEMA": GMD,
        "MAXRECORDS": str(max_records), "CONSTRAINTLANGUAGE": "FILTER",
        "CONSTRAINT_LANGUAGE_VERSION": "1.1.0", "CONSTRAINT": constraint,
    }
    return add_query_params(strip_service_params(csw_url), params)


def getrecordbyid_url(csw_url, file_id):
    return add_query_params(strip_service_params(csw_url), {
        "SERVICE": "CSW", "VERSION": "2.0.2", "REQUEST": "GetRecordById", "ID": file_id,
        "OUTPUTSCHEMA": GMD, "ELEMENTSETNAME": "full"})


def parse_records(data):
    root = X.parse(data)
    exc = X.exception_text(root)
    if exc:
        raise X.XmlError(exc)
    return [_record(md) for md in X.descendants(root, "MD_Metadata")]


def _first_or_none(items):
    return items[0] if items else None


def _identifiers(citation):
    out = []
    for idel in X.path(citation, "identifier", "*"):
        code = X.path_text(idel, "code")
        if code:
            out.append((X.path_text(idel, "codeSpace"), code))
    return out


def _keywords(ident):
    out = []
    for kw in X.descendants(ident, "keyword"):
        t = X.text(kw)
        if t and t not in out:
            out.append(t)
    return out


def _bbox(ident):
    box = X.first(ident, "EX_GeographicBoundingBox")
    if box is None:
        return ()
    try:
        return tuple(float(X.path_text(box, n)) for n in
                     ("westBoundLongitude", "southBoundLatitude", "eastBoundLongitude", "northBoundLatitude"))
    except ValueError:
        return ()


def _online_links(md):
    out = []
    for res in X.descendants(X.child(md, "distributionInfo"), "CI_OnlineResource"):
        url = X.path_text(res, "linkage")
        label = X.path_text(res, "name") or X.path_text(res, "protocol") or "link"
        if url and (label, url) not in out:
            out.append((label, url))
    return out


def _record(md):
    r = CswRecord()
    r.file_id = X.path_text(md, "fileIdentifier")
    scope = X.first(X.child(md, "hierarchyLevel"), "MD_ScopeCode")
    r.type = scope.get("codeListValue", "") if scope is not None else ""
    ident = _first_or_none(X.path(md, "identificationInfo", "*"))
    citation = _first_or_none(X.path(ident, "citation", "CI_Citation"))
    r.title = X.path_text(citation, "title")
    r.abstract = X.path_text(ident, "abstract")
    r.date = X.path_text(citation, "date", "CI_Date", "date")
    r.identifiers = _identifiers(citation)
    r.keywords = _keywords(ident)
    # uwaga: element XML bez dzieci jest "fałszywy" - porównujemy z None, nie używamy "or"
    party = X.first(ident, "CI_ResponsibleParty")
    if party is None:
        party = X.first(md, "CI_ResponsibleParty")
    if party is not None:
        r.organisation = X.path_text(party, "organisationName")
        r.email = X.text(X.first(party, "electronicMailAddress"))
    r.bbox = _bbox(ident)
    r.links = _online_links(md)
    r.lineage = X.text(X.first(X.child(md, "dataQualityInfo"), "statement"))
    return r


def best_records(records, record_id):
    """(dopasowane, pozostałe) - dopasowanie dokładne po identyfikatorze zbioru."""
    exact = [r for r in records if r.matches(record_id)]
    return exact, [r for r in records if r not in exact]


# ----------------------------------------------------------------------
# Prezentacja (HTML dla QLabel)
# ----------------------------------------------------------------------
def _link(url, text):
    return f"<a href='{html.escape(url, quote=True)}'>{html.escape(text)}</a>"


def _shorten(text, limit):
    return text if len(text) < limit else text[:limit] + "…"


def _contact(r):
    contact = html.escape(r.organisation)
    if r.email:
        contact += (" · " if contact else "") + _link(f"mailto:{r.email}", r.email)
    return f"Kontakt: {contact}"


def record_html(r, csw_url):
    meta = " · ".join(x for x in (r.type, r.date) if x)
    lines = [
        (True, lambda: f"<b>{html.escape(r.title or r.file_id)}</b>"),
        (meta, lambda: f"<span style='color:gray'>{html.escape(meta)}</span>"),
        (r.abstract, lambda: html.escape(_shorten(r.abstract, 600))),
        (r.organisation or r.email, lambda: _contact(r)),
        (r.keywords, lambda: "Słowa kluczowe: " + html.escape(", ".join(r.keywords[:12]))),
        (r.bbox, lambda: "Zasięg (W, S, E, N): " + ", ".join(f"{v:.3f}" for v in r.bbox)),
        (r.links, lambda: "Zasoby: " + " · ".join(_link(u, n) for n, u in r.links[:8])),
        (r.lineage, lambda: "Pochodzenie: " + html.escape(_shorten(r.lineage, 300))),
        (r.file_id, lambda: _link(getrecordbyid_url(csw_url, r.file_id), "Pełny rekord metadanych (XML)")),
    ]
    return "<br>".join(render() for condition, render in lines if condition)


def _similar_html(rest, csw_url, record_id):
    def item(r):
        xml = f" – {_link(getrecordbyid_url(csw_url, r.file_id), 'XML')}" if r.file_id else ""
        return f"<li>{html.escape(r.title or r.file_id)}{xml}</li>"
    return (f"Nie znaleziono rekordu z identyfikatorem <code>{html.escape(record_id)}</code>. "
            f"Rekordy zawierające ten tekst:<ul>{''.join(item(r) for r in rest[:8])}</ul>")


def records_html(exact, rest, csw_url, record_id, browser_url):
    if exact:
        body = "<hr>".join(record_html(r, csw_url) for r in exact)
    elif rest:
        body = _similar_html(rest, csw_url, record_id)
    else:
        body = f"Usługa nie zwróciła rekordów dla <code>{html.escape(record_id)}</code>."
    return body + "<br>" + _link(browser_url, "Otwórz w wyszukiwarce CSW GUGiK")
