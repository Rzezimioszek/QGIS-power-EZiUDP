# -*- coding: utf-8 -*-
"""Testy core.offline_db - bez QGIS:  python test/test_core_offline.py"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import offline_db  # noqa: E402
from core.models import Zbior  # noqa: E402

BUNDLED = os.path.join(os.path.dirname(__file__), "..", "backup.json")


class OfflineTest(unittest.TestCase):
    def test_roundtrip(self):
        z = Zbior(idiip="PL.X.1", nazwa="EGiB (EGiB)", teryt="1206", organ="Starosta",
                  kody=["1.4"], uslugi={"przegladania": ["WMS=http://a/ows", "http://b/ows"],
                                        "pobierania": ["http://c/atom/x"], "wyszukiwania": []},
                  inspect="index.php?idiip=PL.X.1")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.sqlite")
            self.assertEqual(offline_db.write_backup(path, [z, z]), 1)
            got = offline_db.search(path, "12", rodzaj="powiaty")
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0].service_counts(), {"WMS": 2, "ATOM": 1})
            self.assertEqual(offline_db.search(path, adres="atom", rodzaj="powiaty")[0].idiip, "PL.X.1")
            self.assertEqual(offline_db.search(path, rodzaj="gminy"), [])

    def test_bundled_json(self):
        z = Zbior(idiip="PL.X.1", nazwa="EGiB (EGiB)", teryt="1206",
                  uslugi={"przegladania": ["http://a/ows"], "pobierania": [], "wyszukiwania": []})
        with tempfile.TemporaryDirectory() as d:
            src, js, profile = (os.path.join(d, n) for n in ("src.sqlite", "b.json", "profil/b.sqlite"))
            offline_db.write_backup(src, [z])
            self.assertEqual(offline_db.export_json(src, js, "2026-01-01"), 1)
            self.assertEqual(offline_db.bundled_date(js), "2026-01-01")
            self.assertTrue(offline_db.ensure_db(profile, js))        # pusta baza -> wczytana kopia
            self.assertFalse(offline_db.ensure_db(profile, js))       # ta sama data -> bez zmian
            offline_db.write_backup(profile, [z, Zbior(idiip="PL.X.2", nazwa="B", teryt="12")])
            self.assertFalse(offline_db.ensure_db(profile, js))       # własna aktualizacja jest nowsza
            self.assertEqual(offline_db.count(profile), 2)
            self.assertEqual(offline_db.get_meta(profile, "source"), "api")

    @unittest.skipUnless(os.path.exists(BUNDLED), "brak backup.json")
    def test_bundled_copy_levels(self):
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "b.sqlite")
            self.assertTrue(offline_db.ensure_db(db, BUNDLED))
            egib = offline_db.search(db, fraza="egib", rodzaj="powiaty")
            self.assertTrue(egib)
            self.assertEqual({len(z.teryt) for z in egib}, {4})
            self.assertTrue(all(z.teryt == "PL" for z in offline_db.search(db, "PL", rodzaj="centralne")))


if __name__ == "__main__":
    unittest.main()
