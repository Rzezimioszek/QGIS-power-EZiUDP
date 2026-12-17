# -*- coding: utf-8 -*-
"""Testy core.eziudp_api - bez QGIS:  python test/test_core_api.py"""
import os
import sys
import unittest
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import eziudp_api as api  # noqa: E402

ENTRIES = [{"idiip": f"PL.X.{i}", "zbior": f"Z{i}", "teryt": "1206"} for i in range(4500)]


def fake_fetch(url):
    q = parse_qs(urlsplit(url).query)
    i, c = int(q["index"][0]), int(q["count"][0])
    return [{"metadata": {"count": len(ENTRIES)}, "data": ENTRIES[i:i + c]}]


class ApiTest(unittest.TestCase):
    def test_download_all_pages(self):
        progress = []
        z = api.download_all(fake_fetch, progress.append)
        self.assertEqual(len(z), 4500)
        self.assertEqual(round(max(progress)), 95)

    def test_paging_ignored(self):
        z = api.download_all(lambda url: {"data": ENTRIES[:2000]})
        self.assertEqual(len(z), 2000)   # druga identyczna strona nie zapętla

    def test_bad_response(self):
        with self.assertRaises(ValueError):
            api.zbiory_from_response("<html>")
        with self.assertRaises(ValueError):
            api.download_all(lambda url: [])
        with self.assertRaises(InterruptedError):
            api.download_all(fake_fetch, cancelled=lambda: True)

    def test_search_url(self):
        q = parse_qs(urlsplit(api.search_url("1206", "powiaty", fraza="Ewidencja Gruntów")).query)
        self.assertEqual((q["teryt"], q["zbior"]), (["1206"], ["Ewidencja Gruntów"]))


if __name__ == "__main__":
    unittest.main()
