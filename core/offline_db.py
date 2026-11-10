# -*- coding: utf-8 -*-
"""Baza offline (SQLite) z kopią EZiUDP. Bez QGIS - można używać w wątku w tle."""
import json
import os
import sqlite3
from datetime import date

from .models import Zbior

SCHEMA = """
CREATE TABLE IF NOT EXISTS eziudp_data (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idiip TEXT,
    teryt TEXT,
    nazwa TEXT,
    organ TEXT,
    rodzaj TEXT,
    regon TEXT,
    obszar TEXT,
    przepis TEXT,
    kody TEXT,
    tematy TEXT,
    data_zgloszenia TEXT,
    data_dodania TEXT,
    csw_url TEXT,
    wms_url TEXT,
    wfs_url TEXT,
    inspect_url TEXT,
    UNIQUE(nazwa, teryt, wms_url, wfs_url)
)
"""
_COLUMNS = ("idiip", "teryt", "nazwa", "organ", "rodzaj", "regon", "obszar", "przepis", "kody", "tematy",
            "data_zgloszenia", "data_dodania", "csw_url", "wms_url", "wfs_url", "inspect_url")


# zapytanie jako stały napis (kolumny = _COLUMNS) - bez składania SQL w czasie działania
_SELECT_EXPORT = ("SELECT idiip, teryt, nazwa, organ, rodzaj, regon, obszar, przepis, kody, tematy, "
                  "data_zgloszenia, data_dodania, csw_url, wms_url, wfs_url, inspect_url "
                  "FROM eziudp_data ORDER BY id")
META_SCHEMA = "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)"


def init_db(path):
    conn = sqlite3.connect(path)
    try:
        conn.execute(SCHEMA)
        conn.execute(META_SCHEMA)
        conn.commit()
    finally:
        conn.close()


def _set_meta(conn, **values):
    conn.executemany("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", list(values.items()))


def get_meta(path, key, default=""):
    conn = sqlite3.connect(path)
    try:
        conn.execute(META_SCHEMA)
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default
    finally:
        conn.close()


def count(path):
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT COUNT(*) FROM eziudp_data").fetchone()[0]
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


# ----------------------------------------------------------------------
# Kopia dołączona do wtyczki (tekstowy JSON) <-> baza w profilu QGIS
# ----------------------------------------------------------------------
def export_json(db_path, json_path, data_date):
    """Zapisuje bazę jako JSON: {"data_date", "columns", "rows"} (tekst - bez plików binarnych w paczce)."""
    conn = sqlite3.connect(db_path)
    try:
        rows = [list(r) for r in conn.execute(_SELECT_EXPORT)]
    finally:
        conn.close()
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({"data_date": data_date, "columns": list(_COLUMNS), "rows": rows}, f,
                  ensure_ascii=False, separators=(",", ":"))
    return len(rows)


def import_json(db_path, json_path):
    """Zastępuje zawartość bazy danymi z pliku JSON (jedna transakcja). Zwraca liczbę rekordów."""
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)
    columns = [c for c in data.get("columns", []) if c in _COLUMNS]
    index = [data["columns"].index(c) for c in columns]
    rows = [[row[i] for i in index] for row in data.get("rows", [])]
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        with conn:
            conn.execute("DELETE FROM eziudp_data")
            conn.executemany(
                f"INSERT OR IGNORE INTO eziudp_data ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                rows)
            _set_meta(conn, data_date=str(data.get("data_date", "")), source="wtyczka")
        return conn.execute("SELECT COUNT(*) FROM eziudp_data").fetchone()[0]
    finally:
        conn.close()


def bundled_date(json_path):
    """Data danych w kopii dołączonej do wtyczki (bez wczytywania całego pliku)."""
    try:
        with open(json_path, encoding="utf-8") as f:
            head = f.read(200)
        marker = '"data_date":"'
        start = head.index(marker) + len(marker)
        return head[start:head.index('"', start)]
    except (OSError, ValueError):
        return ""


def ensure_db(db_path, bundled_json):
    """Przygotowuje bazę w profilu QGIS. Kopia z wtyczki jest wczytywana, gdy baza jest pusta
    albo starsza niż dane dołączone do (nowszej) wersji wtyczki. Zwraca True, jeśli wczytano kopię."""
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    init_db(db_path)
    if not os.path.exists(bundled_json):
        return False
    if count(db_path) and get_meta(db_path, "data_date") >= bundled_date(bundled_json):
        return False
    import_json(db_path, bundled_json)
    return True


def _row(z):
    urls = lambda cat: "\n".join(z.uslugi.get(cat, []))  # noqa: E731 - wszystkie adresy, po jednym w linii
    return (z.idiip, z.teryt, z.nazwa, z.organ, z.rodzaj, z.regon, z.obszar, z.przepis,
            ",".join(z.kody), ",".join(z.tematy), z.data_zgloszenia, z.data_dodania,
            urls("wyszukiwania"), urls("przegladania"), urls("pobierania"), z.inspect)


def write_backup(path, zbiory):
    """Zastępuje zawartość bazy w jednej transakcji (błąd = stara baza zostaje). Zwraca liczbę rekordów."""
    init_db(path)
    conn = sqlite3.connect(path)
    try:
        with conn:
            conn.execute("DELETE FROM eziudp_data")
            conn.executemany(
                f"INSERT OR IGNORE INTO eziudp_data ({', '.join(_COLUMNS)}) "
                f"VALUES ({', '.join('?' * len(_COLUMNS))})",
                [_row(z) for z in zbiory])
            _set_meta(conn, data_date=date.today().isoformat(), source="api")
        return conn.execute("SELECT COUNT(*) FROM eziudp_data").fetchone()[0]
    finally:
        conn.close()


def search(path, teryt="", organ="", fraza="", rodzaj="", adres=""):
    """Wyszukiwanie offline. `teryt` i `rodzaj` - już znormalizowane (core.teryt)."""
    query = "SELECT * FROM eziudp_data WHERE 1=1"
    params = []
    # filtr poziomu jednostki działa także przy pustym TERYT
    if rodzaj == "powiaty":
        query += " AND LENGTH(teryt) = 4"
    elif rodzaj == "gminy":
        query += " AND LENGTH(teryt) > 4"
    elif rodzaj == "wojewodztwa":
        query += " AND LENGTH(teryt) = 2 AND teryt <> 'PL'"
    elif rodzaj == "centralne":
        query += " AND teryt = 'PL'"
    if teryt and rodzaj != "centralne":
        query += " AND teryt LIKE ?"
        params.append(f"{teryt}%")
    if organ:
        query += " AND organ LIKE ?"
        params.append(f"%{organ}%")
    if fraza:
        query += " AND nazwa LIKE ?"
        params.append(f"%{fraza}%")
    if adres:
        query += " AND (wms_url LIKE ? OR wfs_url LIKE ? OR csw_url LIKE ?)"
        params.extend([f"%{adres}%"] * 3)
    query += " ORDER BY teryt, nazwa"

    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return [Zbior.from_db(r, rodzaj) for r in conn.execute(query, params)]
    finally:
        conn.close()
