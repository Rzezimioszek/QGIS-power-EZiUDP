# -*- coding: utf-8 -*-
"""Testy core.models i core.uldk - bez QGIS:  python test/test_core_models.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import models, uldk  # noqa: E402

API_ENTRY = {
    "numer": "200", "idiip": "PL.PZGiK.200", "teryt": "PL",
    "zbior": "Państwowy rejestr granic (PRG)", "organ": "Główny Geodeta Kraju",
    "kody": ["1.4", "1.5"], "tematy": ["Jednostki administracyjne", "Adresy"],
    "uslugi": {
        "wyszukiwania": ["http://mapy.geoportal.gov.pl/wss/service/CSW/guest/CSWStartup"],
        "przegladania": ["WMS=http://mapy.geoportal.gov.pl/wss/service/PZGIK/PRG/WMS/AdministrativeBoundaries",
                         "WMS=https://mapy.geoportal.gov.pl/wss/ext/KrajowaIntegracjaNumeracjiAdresowej"],
        "pobierania": ["https://mapy.geoportal.gov.pl/wss/service/PZGIK/PRG/WFS/AdministrativeBoundaries"],
        "przeksztalcania": [], "uruchamiania": [],
    },
}


class ModelTest(unittest.TestCase):
    def test_from_api(self):
        z = models.Zbior.from_api(API_ENTRY, "centralne")
        self.assertEqual(z.baza, "PRG")
        self.assertEqual(z.service_counts(), {"WMS": 2, "WFS": 1, "CSW": 1})
        self.assertEqual(z.inspect_url, "https://integracja.gugik.gov.pl/eziudp/index.php?idiip=PL.PZGiK.200")
        self.assertEqual(z.kody, ["1.4", "1.5"])

    def test_from_db(self):
        row = {"idiip": "PL.PZGiK.1", "nazwa": "Ewidencja Gruntów i Budynków (EGiB)", "teryt": "1206",
               "wms_url": "https://a/iip/ows\nWMS=https://b/iip/ows", "wfs_url": "https://sipww.pl/atom-web/atom/X",
               "csw_url": "", "kody": "1.4,1.5", "inspect_url": "index.php?idiip=PL.PZGiK.1"}
        z = models.Zbior.from_db(row, "powiaty")
        self.assertEqual(z.baza, "EGIB")
        self.assertEqual(z.service_counts(), {"WMS": 2, "ATOM": 1})
        self.assertTrue(z.has_map_services())


class UldkTest(unittest.TestCase):
    def test_urls(self):
        self.assertEqual(uldk.url_by_xy(566000.123, 245000, "powiaty"),
                         "https://uldk.gugik.gov.pl/?request=GetCountyByXY&xy=566000.12,245000.00,2180"
                         "&result=teryt,county,geom_wkt&srid=2180")
        self.assertIn("request=GetCommuneById&id=121304_3", uldk.url_by_id("121304_3", "gminy"))

    def test_level(self):
        self.assertEqual(uldk.level_from_teryt("121304_3"), "gminy")
        self.assertEqual(uldk.level_from_teryt("1206"), "powiaty")
        self.assertEqual(uldk.level_from_teryt("12"), "wojewodztwa")
        self.assertIsNone(uldk.level_from_teryt("PL"))
        self.assertIsNone(uldk.level_from_teryt("121304"))

    def test_parse(self):
        r = uldk.parse_response("0\n1206|powiat krakowski|SRID=2180;POLYGON((0 0,1 0,1 1,0 0))\n", "powiaty")
        self.assertEqual(r[0]["teryt"], "1206")
        self.assertEqual(r[0]["wkt"], "POLYGON((0 0,1 0,1 1,0 0))")
        with self.assertRaises(uldk.UldkError):
            uldk.parse_response("-1 brak wyników", "powiaty")
        with self.assertRaises(uldk.UldkError):
            uldk.parse_response("0\n", "powiaty")


if __name__ == "__main__":
    unittest.main()
