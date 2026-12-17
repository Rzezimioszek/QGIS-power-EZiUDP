# -*- coding: utf-8 -*-
"""Testy core.gugik_services i OGC API w core.ows - bez QGIS:  python test/test_core_gugik.py"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import gugik_services as G, ows  # noqa: E402

DATA = {
    "katalogATOM": {"path": "katalogATOM", "name": "Usługi pobierania ATOM", "type": "dir", "services": [
        {"path": "LC", "name": "Użytkowanie terenu", "serviceUrl": "https://mapy.geoportal.gov.pl/atom/LC",
         "abstract": "Użytkowanie terenu", "type": "ATOM", "version": "1.0.0"}]},
    "katalogOpenLS": {"path": "katalogOpenLS", "type": "dir", "services": [
        {"name": "OpenLS", "serviceUrl": "https://mapy.geoportal.gov.pl/openLSgp/", "type": "OpenLS"}]},
    "katalogWMS": {"path": "katalogWMS", "type": "dir", "folders": [
        {"path": "Usługi krajowe", "name": "Usługi krajowe", "folders": [
            {"path": "Ortofotomapa", "name": "Ortofotomapa", "services": [
                {"name": "Ortofotomapa standardowa", "serviceUrl": "https://mapy.geoportal.gov.pl/wss/service/ORTO",
                 "abstract": "Usługa WMS ortofotomapy", "type": "WMS", "version": "1.3.0"}]},
            {"path": "DaneInnychInstytucji", "name": "Dane innych instytucji", "folders": [
                {"path": "LP", "name": "Lasy Państwowe", "services": [
                    {"name": "Mapa drzewostanów", "serviceUrl": "https://mapserver.bdl.lasy.gov.pl/ows",
                     "type": "WMS"}]}]}]}]},
    "katalogWMTS": {"path": "katalogWMTS", "type": "dir", "folders": [
        {"name": "Usługi Krajowe", "folders": [{"name": "Ortofotomapa", "services": [
            {"name": "Ortofotomapa  standardowa", "serviceUrl": "https://mapy.geoportal.gov.pl/wss/service/WMTS/ORTO",
             "type": "WMTS"}]}]}]},
    "katalogOGCMaps": None,
    "katalogOGCFeatures": {"path": "katalogOGCFeatures", "type": "dir", "services": [
        {"name": "OGC API PRG", "serviceUrl": "https://ogcapi.geoportal.gov.pl/res/ims/maps/PRG/apiFeatures",
         "type": "service", "version": "1.0"}]},
}
DATA_JS = "﻿const GPSR_DATA = " + json.dumps(DATA, ensure_ascii=False) + ";\n"


class GugikTest(unittest.TestCase):
    def setUp(self):
        self.zbiory = {z.nazwa: z for z in G.load(DATA_JS.encode("utf-8"))}

    def test_kinds_and_grouping(self):
        self.assertNotIn("OpenLS", self.zbiory)
        orto = self.zbiory["Ortofotomapa standardowa"]   # WMS i WMTS w jednej karcie
        self.assertEqual(orto.service_counts(), {"WMS": 1, "WMTS": 1})
        self.assertEqual(orto.obszar, "Usługi krajowe › Ortofotomapa")
        self.assertEqual(orto.opis, "Usługa WMS ortofotomapy")
        self.assertEqual(self.zbiory["Użytkowanie terenu"].service_counts(), {"ATOM": 1})
        self.assertEqual(self.zbiory["Użytkowanie terenu"].opis, "")   # abstrakt = nazwa
        self.assertEqual(self.zbiory["OGC API PRG"].service_counts(), {"OAPIF": 1})
        self.assertEqual(self.zbiory["OGC API PRG"].obszar, "OGC API - Features")

    def test_organ(self):
        self.assertEqual(self.zbiory["Mapa drzewostanów"].organ, "Lasy Państwowe")
        self.assertEqual(self.zbiory["Ortofotomapa standardowa"].organ, G.GUGIK)
        self.assertEqual(self.zbiory["Mapa drzewostanów"].zrodlo, "gugik")

    def test_errors(self):
        with self.assertRaises(G.WykazError):
            G.load(b"<html>blad</html>")
        with self.assertRaises(G.WykazError):
            G.load(b"const GPSR_DATA = {};")


class OapiTest(unittest.TestCase):
    def test_collections_url(self):
        self.assertEqual(ows.oapi_collections_url("https://x/api/"), "https://x/api/collections?f=json")
        self.assertEqual(ows.oapi_collections_url("https://x/api/collections?f=html&key=1"),
                         "https://x/api/collections?key=1&f=json")
        ref = ows.classify_service("OAPIF=https://x/api", "pobierania")
        self.assertEqual(ref.kind, "OAPIF")
        self.assertEqual(ows.capabilities_url(ref), "https://x/api/collections?f=json")

    def test_parse_collections(self):
        doc = {"title": "PRG", "collections": [
            {"id": "A00_Granice", "title": "Granice", "crs": ["http://www.opengis.net/def/crs/EPSG/0/2180",
                                                               "http://www.opengis.net/def/crs/OGC/1.3/CRS84"]},
            {"id": "mapa", "itemType": "coverage"}, {"title": "bez id"}]}
        caps = ows.parse_capabilities(json.dumps(doc).encode(), "OAPIF")
        self.assertEqual(caps.error, "")
        self.assertEqual([(lyr.name, lyr.title) for lyr in caps.layers], [("A00_Granice", "Granice")])
        self.assertEqual(caps.layers[0].crs, ["EPSG:2180", "CRS:84"])
        self.assertTrue(ows.parse_capabilities(b"not json", "OAPIF").error)


if __name__ == "__main__":
    unittest.main()
