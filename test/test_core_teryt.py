# -*- coding: utf-8 -*-
"""Testy core.teryt - bez QGIS:  python test/test_core_teryt.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import teryt  # noqa: E402


class TerytTest(unittest.TestCase):
    def test_normalize(self):
        n = teryt.normalize_search_teryt
        self.assertEqual(n("206", "powiaty"), ("0206", "powiaty"))
        self.assertEqual(n("1206011", "powiaty"), ("1206", "powiaty"))
        self.assertEqual(n("2401011", "gminy"), ("240101", "gminy"))
        self.assertEqual(n("121304_3", "gminy"), ("121304", "gminy"))
        self.assertEqual(n("", "wojewodztwa"), ("", "wojewodztwa"))
        self.assertEqual(n("cokolwiek", "jednostki centralne"), ("PL", "centralne"))

    def test_prefix(self):
        self.assertEqual(teryt.teryt_prefix("121304_3"), "121304")
        self.assertEqual(teryt.teryt_prefix("1206"), "1206")
        self.assertEqual(teryt.teryt_prefix("206"), "0206")
        self.assertEqual(teryt.teryt_prefix("12"), "12")


if __name__ == "__main__":
    unittest.main()
