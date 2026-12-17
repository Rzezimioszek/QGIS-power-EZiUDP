# -*- coding: utf-8 -*-
"""Testy core.ows i core.safexml - bez QGIS:  python test/test_core_ows.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import ows, safexml  # noqa: E402

WMS_130 = b"""<?xml version="1.0" encoding="UTF-8"?>
<WMS_Capabilities version="1.3.0" xmlns="http://www.opengis.net/wms">
 <Service><Name>WMS</Name><Title>Usluga EGiB</Title></Service>
 <Capability>
  <Request><GetMap><Format>image/jpeg</Format><Format>image/png</Format></GetMap></Request>
  <Layer><Title>Grupa</Title><CRS>EPSG:2180</CRS><CRS>EPSG:2177</CRS>
   <Style><Name>default</Name><Title>Domyslny</Title></Style>
   <Layer queryable="1"><Name>dzialki</Name><Title>Dzia&#322;ki &amp; budynki</Title>
     <CRS>EPSG:3857</CRS></Layer>
   <Layer><Title>Podgrupa bez nazwy</Title>
     <Layer><Name>budynki</Name><Title>Budynki</Title></Layer></Layer>
  </Layer>
 </Capability>
</WMS_Capabilities>"""

WFS_200 = b"""<wfs:WFS_Capabilities version="2.0.0" xmlns:wfs="http://www.opengis.net/wfs/2.0"
 xmlns:ows="http://www.opengis.net/ows/1.1">
 <ows:ServiceIdentification><ows:Title>WFS EGiB</ows:Title></ows:ServiceIdentification>
 <wfs:FeatureTypeList>
  <wfs:FeatureType><wfs:Name>ms:dzialki</wfs:Name><wfs:Title>Dzialki</wfs:Title>
   <wfs:DefaultCRS>urn:ogc:def:crs:EPSG::2180</wfs:DefaultCRS>
   <wfs:OtherCRS>urn:ogc:def:crs:EPSG::4326</wfs:OtherCRS></wfs:FeatureType>
 </wfs:FeatureTypeList>
</wfs:WFS_Capabilities>"""

WMTS = b"""<Capabilities version="1.0.0" xmlns="http://www.opengis.net/wmts/1.0"
 xmlns:ows="http://www.opengis.net/ows/1.1">
 <Contents>
  <Layer><ows:Title>Ortofotomapa</ows:Title><ows:Identifier>ORTO</ows:Identifier>
   <Style><ows:Identifier>alt</ows:Identifier></Style>
   <Style isDefault="true"><ows:Identifier>default</ows:Identifier></Style>
   <Format>image/jpeg</Format>
   <TileMatrixSetLink><TileMatrixSet>EPSG:2180</TileMatrixSet></TileMatrixSetLink>
   <TileMatrixSetLink><TileMatrixSet>Google</TileMatrixSet></TileMatrixSetLink>
  </Layer>
  <TileMatrixSet><ows:Identifier>EPSG:2180</ows:Identifier>
   <ows:SupportedCRS>urn:ogc:def:crs:EPSG::2180</ows:SupportedCRS></TileMatrixSet>
  <TileMatrixSet><ows:Identifier>Google</ows:Identifier>
   <ows:SupportedCRS>urn:ogc:def:crs:EPSG:6.18:3:3857</ows:SupportedCRS></TileMatrixSet>
 </Contents>
</Capabilities>"""

EXC = b"""<ServiceExceptionReport version="1.3.0"><ServiceException code="X">Layer not defined</ServiceException></ServiceExceptionReport>"""


class ClassifyTest(unittest.TestCase):
    def test_prefix_optional(self):
        r = ows.classify_service("WMS=http://a/wms/x", "przegladania")
        self.assertEqual((r.kind, r.url), ("WMS", "http://a/wms/x"))
        r = ows.classify_service("  http://a/iip/ows ", "przegladania")
        self.assertEqual((r.kind, r.url), ("WMS", "http://a/iip/ows"))

    def test_other_prefixes(self):
        self.assertEqual(ows.classify_service("WMTS=https://g/WMTS/x", "przegladania").kind, "WMTS")
        self.assertEqual(ows.classify_service("WCS=https://g/WCS/x", "pobierania").kind, "WCS")

    def test_atom_and_host_not_used(self):
        self.assertEqual(ows.classify_service("https://sipww.pl/atom-web/atom/BDOT10k", "pobierania").kind, "ATOM")
        self.assertEqual(ows.classify_service("https://sosnowiec.webewid.pl:9443/iip/ows", "pobierania").kind, "WFS")
        self.assertEqual(ows.classify_service("https://wms.powiat.krakow.pl:1518/iip/ows", "pobierania").kind, "WFS")

    def test_csw_default_and_service_param(self):
        self.assertEqual(ows.classify_service("http://x/CSWStartup", "wyszukiwania").kind, "CSW")
        self.assertEqual(ows.classify_service("http://x/ows?service=SOS", "pobierania").kind, "SOS")

    def test_empty(self):
        self.assertIsNone(ows.classify_service("", "przegladania"))
        self.assertIsNone(ows.classify_service(None, "przegladania"))
        self.assertEqual(ows.classify_many(["", None, "http://a/x", "WMS=http://a/x"], "przegladania"),
                         [ows.ServiceRef("WMS", "http://a/x", "http://a/x", "przegladania")])


class UrlTest(unittest.TestCase):
    def test_capabilities_url_keeps_params(self):
        ref = ows.classify_service("http://a/cgi?map=/m.map&SERVICE=WMS&request=GetMap", "przegladania")
        self.assertEqual(ows.capabilities_url(ref),
                         "http://a/cgi?map=%2Fm.map&SERVICE=WMS&REQUEST=GetCapabilities")

    def test_trailing_question_mark(self):
        ref = ows.classify_service("https://g/arcgis/services/x/MapServer/WMSServer?", "przegladania")
        self.assertEqual(ows.capabilities_url(ref),
                         "https://g/arcgis/services/x/MapServer/WMSServer?SERVICE=WMS&REQUEST=GetCapabilities")

    def test_atom_unchanged(self):
        ref = ows.classify_service("https://a/atom-web/atom/X", "pobierania")
        self.assertEqual(ows.capabilities_url(ref), "https://a/atom-web/atom/X")

    def test_csw_browser(self):
        self.assertEqual(
            ows.csw_browser_url("http://metadane.podgik.pl/geonetwork/srv/pol/csw", "PL.PZGiK.2"),
            "https://integracja.gugik.gov.pl/eziudp/csw/wyszukiwarka.php?start_position=1&export_target="
            "&submitted=1&url_mode=manual&csw_url=http%3A%2F%2Fmetadane.podgik.pl%2Fgeonetwork%2Fsrv%2Fpol%2Fcsw"
            "&pzgik_codespace=&keyword=&search_property=AnyText&search_mode=standard&max_records=10"
            "&record_id=PL.PZGiK.2&property_name=Subject&operation=GetRecords"
            "&schema=http%3A%2F%2Fwww.isotc211.org%2F2005%2Fgmd")

    def test_crs(self):
        self.assertEqual(ows.normalize_crs("urn:ogc:def:crs:EPSG::2180"), "EPSG:2180")
        self.assertEqual(ows.normalize_crs("http://www.opengis.net/def/crs/EPSG/0/2177"), "EPSG:2177")
        self.assertEqual(ows.normalize_crs("urn:ogc:def:crs:EPSG:6.18:3:3857"), "EPSG:3857")
        self.assertEqual(ows.choose_crs(["EPSG:4326", "EPSG:2180"], ["EPSG:2177", "EPSG:2180"]), "EPSG:2180")


class SafeXmlTest(unittest.TestCase):
    def test_entities_rejected(self):
        bomb = b'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><l>&b;</l>'
        with self.assertRaises(safexml.ParseError):
            safexml.fromstring(bomb)
        self.assertTrue(ows.parse_capabilities(bomb, "WMS").error)

    def test_plain_doctype_allowed(self):
        wms111 = (b'<?xml version="1.0"?><!DOCTYPE WMT_MS_Capabilities SYSTEM '
                  b'"http://schemas.opengis.net/wms/1.1.1/WMS_MS_Capabilities.dtd">'
                  b'<WMT_MS_Capabilities version="1.1.1"><Capability><Layer><Name>a</Name>'
                  b'<SRS>EPSG:2180</SRS></Layer></Capability></WMT_MS_Capabilities>')
        c = ows.parse_capabilities(wms111, "WMS")
        self.assertEqual((c.error, c.layers[0].name, c.version), ("", "a", "1.1.1"))


class CapsTest(unittest.TestCase):
    def test_wms(self):
        c = ows.parse_capabilities(WMS_130, "WMS")
        self.assertEqual(c.error, "")
        self.assertEqual([(item.name, item.title) for item in c.layers],
                         [("dzialki", "Działki & budynki"), ("budynki", "Budynki")])
        self.assertIn("EPSG:2180", c.layers[1].crs)   # dziedziczony CRS
        self.assertIn("EPSG:3857", c.layers[0].crs)
        self.assertEqual(ows.pick_format(c.formats), "image/png")

    def test_wfs(self):
        c = ows.parse_capabilities(WFS_200, "WFS")
        self.assertEqual((c.version, c.layers[0].name, c.layers[0].title), ("2.0.0", "ms:dzialki", "Dzialki"))
        self.assertEqual(ows.choose_crs(c.layers[0].crs, ["EPSG:2180"]), "EPSG:2180")

    def test_wmts(self):
        c = ows.parse_capabilities(WMTS, "WMTS")
        layer = c.layers[0]
        self.assertEqual((layer.name, layer.styles[0]), ("ORTO", "default"))
        self.assertEqual(layer.crs, ["EPSG:2180", "EPSG:3857"])
        self.assertEqual(ows.choose_tile_matrix_set(layer.tile_matrix_sets, ["EPSG:3857"]), ("Google", "EPSG:3857"))
        self.assertEqual(ows.choose_tile_matrix_set(layer.tile_matrix_sets, ["EPSG:2177"]), ("EPSG:2180", "EPSG:2180"))
        self.assertIsNone(ows.choose_tile_matrix_set([], ["EPSG:2180"]))

    def test_exception_and_garbage(self):
        self.assertIn("Layer not defined", ows.parse_capabilities(EXC, "WMS").error)
        self.assertTrue(ows.parse_capabilities(b"<html>", "WMS").error)
        self.assertTrue(ows.parse_capabilities(WMS_130, "SOS").error)


if __name__ == "__main__":
    unittest.main()
