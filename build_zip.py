#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Budowanie paczki ZIP wtyczki Power EZiUDP do repozytorium QGIS (plugins.qgis.org).

Do paczki trafiają WYŁĄCZNIE pliki z białej listy poniżej - pliki robocze (testy, kopie,
narzędzia deweloperskie, __pycache__, stara baza SQLite) nie mogą się do niej dostać.

Użycie (z folderu wtyczki):
    python build_zip.py                      # dist/Power_EZiUDP-<wersja>.zip
    python build_zip.py --out C:/paczki      # inny folder docelowy
    python build_zip.py --backup ŚCIEŻKA     # najpierw odśwież backup.json z bazy SQLite
                                             # (np. %APPDATA%/QGIS/QGIS4/profiles/default/Power_EZiUDP/backup.sqlite)
    python build_zip.py --test               # najpierw testy z folderu test/ (test_core_*.py)
    python build_zip.py --scan               # dodatkowo bandit / flake8 / detect-secrets (jeśli zainstalowane)
    python build_zip.py --qt6 pyqt5_to_pyqt6.py
        # oficjalny test zgodności z Qt6 (ten sam co na plugins.qgis.org). Pobierz go z
        # https://github.com/qgis/QGIS/blob/master/scripts/pyqt5_to_pyqt6/pyqt5_to_pyqt6.py
        # i uruchom build_zip.py Pythonem z QGIS 4 (OSGeo4W Shell / python-qgis), aby sprawdzić także enumy QGIS.

Zawsze (bez opcji) sprawdzane są: metadane, biała lista, składnia .py i enumy QGIS bez zakresu
(np. Qgis.Warning zamiast Qgis.MessageLevel.Warning) - to blokowało publikację wersji 2.4.0.
Skrypt nie jest częścią paczki.
"""
import argparse
import configparser
import os
import py_compile
import re
import shutil
import subprocess  # nosec B404 - tylko uruchamianie narzędzi z listą argumentów, bez powłoki
import sys
import tempfile
import time
import zipfile
from datetime import date

PLUGIN_NAME = "Power_EZiUDP"
HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- biała lista
ROOT_FILES = [
    "__init__.py",
    "Power_EZiUDP.py",
    "Power_EZiUDP_dockwidget.py",
    "Power_EZiUDP_dockwidget_base.ui",
    "pyqt_compat.py",
    "layer_loader.py",
    "net.py",
    "tasks.py",
    "units.py",
    "results_view.py",
    "search_panel.py",
    "service_browsers.py",
    "service_info_dialog.py",
    "connections.py",
    "style.qss",
    "metadata.txt",
    "LICENSE",
    "icon.png",
    "icon1.png",
    "backup.json",
    "wojewodztwa.geojson",
    "powiaty.geojson",
    "gminy.geojson",
]
# podfoldery: (folder, dozwolone rozszerzenia) - pakowane są wszystkie pasujące pliki
FOLDERS = [
    ("core", (".py",)),
    ("icons", (".svg", ".png")),
]
# czego nigdy nie pakować, nawet gdyby trafiło do folderu z listy
FORBIDDEN_EXT = (".pyc", ".pyo", ".sqlite", ".db", ".exe", ".dll", ".so", ".bat", ".cmd", ".sh", ".zip")
# reguły aktywne na plugins.qgis.org (krytyczne + ostrzeżenia flake8)
FLAKE8_SELECT = ("E9,F821,F823,F831,C901,E101,E711,E712,E713,E714,E721,E722,E731,E741,E742,E743,"
                 "F402,F403,F404,F405,F811,F822,F901,W605")
# enumy QGIS, które w Qt6/QGIS 4 muszą mieć zakres (Qgis.MessageLevel.Warning)
UNSCOPED_QGIS_ENUMS = re.compile(r"\bQgis\.(Info|Warning|Critical|Success|NoLevel)\b")


class BuildError(Exception):
    pass


def read_metadata():
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(os.path.join(HERE, "metadata.txt"), encoding="utf-8")
    if "general" not in parser:
        raise BuildError("metadata.txt: brak sekcji [general]")
    general = parser["general"]
    required = ("name", "qgisMinimumVersion", "description", "about", "version", "author", "email", "repository")
    missing = [k for k in required if not general.get(k, "").strip()]
    if missing:
        raise BuildError(f"metadata.txt: brak wymaganych pól: {', '.join(missing)}")
    return general


def collect_files():
    """Lista (ścieżka względna w paczce, ścieżka na dysku)."""
    files, missing = [], []
    for name in ROOT_FILES:
        path = os.path.join(HERE, name)
        if os.path.isfile(path):
            files.append((name, path))
        else:
            missing.append(name)
    for folder, extensions in FOLDERS:
        base = os.path.join(HERE, folder)
        if not os.path.isdir(base):
            missing.append(folder + "/")
            continue
        for name in sorted(os.listdir(base)):
            path = os.path.join(base, name)
            if os.path.isfile(path) and name.lower().endswith(extensions) and not name.startswith("."):
                files.append((f"{folder}/{name}", path))
    if missing:
        raise BuildError("Brak plików z białej listy: " + ", ".join(missing))
    bad = [rel for rel, _ in files if rel.lower().endswith(FORBIDDEN_EXT)]
    if bad:
        raise BuildError("Niedozwolone pliki w paczce: " + ", ".join(bad))
    return files


def check_python(files):
    """Składnia każdego .py (bez __pycache__ w folderze wtyczki) i enumy QGIS bez zakresu."""
    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        for rel, path in files:
            if not rel.endswith(".py"):
                continue
            try:
                py_compile.compile(path, cfile=os.path.join(tmp, "x.pyc"), doraise=True)
            except py_compile.PyCompileError as e:
                raise BuildError(f"Błąd składni w {rel}:\n{e.msg}")
            with open(path, encoding="utf-8") as f:
                for number, line in enumerate(f, 1):
                    for m in UNSCOPED_QGIS_ENUMS.finditer(line):
                        problems.append(f"{rel}:{number}: Qgis.{m.group(1)} -> Qgis.MessageLevel.{m.group(1)}")
    if problems:
        raise BuildError("Enumy QGIS bez zakresu (błąd zgodności z Qt6 na plugins.qgis.org):\n  "
                         + "\n  ".join(problems))


def run_tests():
    """Testy logiki (test/test_core_*.py) - nie wymagają QGIS."""
    test_dir = os.path.join(HERE, "test")
    tests = sorted(n for n in os.listdir(test_dir) if n.startswith("test_core_") and n.endswith(".py")) \
        if os.path.isdir(test_dir) else []
    if not tests:
        print("[testy] brak plików test/test_core_*.py - pominięto")
        return
    failed = []
    for name in tests:
        result = subprocess.run([sys.executable, os.path.join(test_dir, name)],  # nosec B603 - stałe argumenty
                                capture_output=True, text=True, cwd=HERE)
        if result.returncode != 0:
            failed.append(f"{name}:\n{result.stderr[-1500:]}")
    if failed:
        raise BuildError("Nieudane testy:\n" + "\n".join(failed))
    print(f"[testy] OK ({len(tests)} plików)")


def refresh_backup(sqlite_path):
    sys.path.insert(0, HERE)
    from core import offline_db  # noqa: E402 - moduł wtyczki, bez zależności od QGIS
    if not os.path.isfile(sqlite_path):
        raise BuildError(f"Nie znaleziono bazy: {sqlite_path}")
    data_date = offline_db.get_meta(sqlite_path, "data_date") or date.today().isoformat()
    count = offline_db.export_json(sqlite_path, os.path.join(HERE, "backup.json"), data_date)
    print(f"backup.json odświeżony: {count} rekordów, dane z {data_date}")


def build_zip(files, out_dir, version):
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{PLUGIN_NAME}-{version}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel, path in files:
            info = zipfile.ZipInfo(f"{PLUGIN_NAME}/{rel}", time.localtime(os.path.getmtime(path))[:6])
            info.external_attr = 0o100644 << 16   # zwykły plik, bez bitu wykonywalnego
            info.compress_type = zipfile.ZIP_DEFLATED
            with open(path, "rb") as f:
                zf.writestr(info, f.read())
    return out


def _extract(zip_path, tmp):
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(tmp)  # nosec B202 - własna, przed chwilą zbudowana paczka
    return os.path.join(tmp, PLUGIN_NAME)


def run_scanners(zip_path):
    """Skanery jak na plugins.qgis.org - uruchamiane na rozpakowanej paczce."""
    tools = {name: shutil.which(name) for name in ("bandit", "flake8", "detect-secrets")}
    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        target = _extract(zip_path, tmp)
        commands = {
            "bandit": [tools["bandit"], "-q", "-r", target],
            "flake8": [tools["flake8"], "--select", FLAKE8_SELECT, "--max-complexity", "10", target],
            "detect-secrets": [tools["detect-secrets"], "scan", "--all-files",
                               "--exclude-files", r"\.(geojson|json|png)$", target],
        }
        for name, cmd in commands.items():
            if not tools[name]:
                print(f"[{name}] pominięto - nie zainstalowano (pip install {name})")
                continue
            result = subprocess.run(cmd, capture_output=True, text=True)  # nosec B603 - stała lista argumentów
            output = (result.stdout + result.stderr).strip()
            if name == "detect-secrets":
                found = output.count('"type":')
                print(f"[{name}] znalezisk: {found}")
                ok = ok and found == 0
            else:
                print(f"[{name}] {'OK' if result.returncode == 0 else 'ZNALEZISKA:'}")
                if result.returncode != 0:
                    print(output)
                    ok = False
    return ok


def run_qt6_check(zip_path, script):
    """Oficjalny pyqt5_to_pyqt6.py w trybie --dry_run (bez zmian w plikach) na rozpakowanej paczce."""
    if not os.path.isfile(script):
        raise BuildError(f"Nie znaleziono skryptu Qt6: {script}")
    with tempfile.TemporaryDirectory() as tmp:
        target = _extract(zip_path, tmp)
        result = subprocess.run([sys.executable, script, "--dry_run", target],  # nosec B603 - stałe argumenty
                                capture_output=True, text=True)
    output = (result.stdout + result.stderr)
    if "Traceback (most recent call last)" in output:
        # skrypt w ogóle nie zadziałał (np. brak PyQt6 / bibliotek Qt) - to NIE jest wynik "bez błędów"
        raise BuildError("Test Qt6 nie uruchomił się - potrzebny Python z PyQt6 i tokenize-rt, najlepiej "
                         "Python z QGIS 4 (OSGeo4W Shell):\n" + output.strip()[-500:])
    issues = [line.split(tmp, 1)[-1].lstrip("\\/") for line in output.splitlines()
              if ".py:" in line and (" - " in line or "Enum error" in line or "WARNING" in line)]
    if "QGIS classes not available" in output:
        print("[qt6] uwaga: brak modułu qgis - sprawdzono tylko enumy Qt (uruchom Pythonem z QGIS)")
    if issues:
        print("[qt6] ZNALEZISKA:\n  " + "\n  ".join(issues))
        return False
    print("[qt6] OK")
    return True


def main():
    parser = argparse.ArgumentParser(description="Paczka ZIP wtyczki Power EZiUDP do repozytorium QGIS")
    parser.add_argument("--out", default=os.path.join(HERE, "dist"), help="folder docelowy (domyślnie dist/)")
    parser.add_argument("--backup", metavar="SQLITE", help="odśwież backup.json z podanej bazy SQLite")
    parser.add_argument("--test", action="store_true", help="uruchom testy test/test_core_*.py")
    parser.add_argument("--scan", action="store_true", help="uruchom bandit / flake8 / detect-secrets")
    parser.add_argument("--qt6", metavar="PYQT5_TO_PYQT6", help="ścieżka do pyqt5_to_pyqt6.py z repozytorium QGIS")
    args = parser.parse_args()
    try:
        if args.backup:
            refresh_backup(args.backup)
        meta = read_metadata()
        files = collect_files()
        check_python(files)
        if args.test:
            run_tests()
        out = build_zip(files, args.out, meta["version"])
        size = os.path.getsize(out) / 1024 / 1024
        print(f"{meta['name']} {meta['version']} (QGIS {meta['qgisMinimumVersion']}–"
              f"{meta.get('qgisMaximumVersion', '?')}): {len(files)} plików, {size:.1f} MB")
        print(f"Paczka: {out}")
        ok = True
        if args.scan:
            ok = run_scanners(out) and ok
        if args.qt6:
            ok = run_qt6_check(out, args.qt6) and ok
    except BuildError as e:
        print(f"BŁĄD: {e}")
        return 1
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
