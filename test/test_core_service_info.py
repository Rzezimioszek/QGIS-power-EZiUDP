# -*- coding: utf-8 -*-
"""Testy core.service_info i core.cors - bez QGIS:  python test/test_core_service_info.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import cors, service_info as SI  # noqa: E402

WMS_130 = b"""<?xml version="1.0" encoding="UTF-8"?>
<WMS_Capabilities version="1.3.0" xmlns="http://www.opengis.net/wms" xmlns:xlink="http://www.w3.org/1999/xlink">
 <Service><Name>WMS</Name><Title>Usluga EGiB</Title><Abstract>Opis uslugi</Abstract>
  <MaxWidth>4096</MaxWidth><MaxHeight>4096</MaxHeight>
  <ContactInformation><ContactPersonPrimary><ContactOrganization>Starostwo</ContactOrganization>
  </ContactPersonPrimary></ContactInformation></Service>
 <Capability>
  <Request><GetCapabilities><Format>text/xml</Format></GetCapabilities>
   <GetMap><Format>image/jpeg</Format><Format>image/png</Format>
    <DCPType><HTTP><Get><OnlineResource xlink:href="http://x"/></Get></HTTP></DCPType></GetMap>
   <GetFeatureInfo><Format>text/html</Format></GetFeatureInfo></Request>
  <Layer><Title>Grupa</Title><CRS>EPSG:2180</CRS><CRS>EPSG:2177</CRS>
   <Layer queryable="1"><Name>dzialki</Name><Title>Dzialki</Title><CRS>EPSG:3857</CRS></Layer>
   <Layer><Name>budynki</Name><Title>Budynki</Title><MaxScaleDenominator>5000</MaxScaleDenominator></Layer>
  </Layer>
 </Capability>
</WMS_Capabilities>"""

WFS_200 = b"""<wfs:WFS_Capabilities version="2.0.0" xmlns:wfs="http://www.opengis.net/wfs/2.0"
 xmlns:ows="http://www.opengis.net/ows/1.1" xmlns:fes="http://www.opengis.net/fes/2.0">
 <ows:ServiceIdentification><ows:Title>WFS EGiB</ows:Title></ows:ServiceIdentification>
 <ows:OperationsMetadata>
  <ows:Operation name="GetFeature"><ows:Parameter name="outputFormat">
   <ows:AllowedValues><ows:Value>application/gml+xml; version=3.2</ows:Value></ows:AllowedValues>
  </ows:Parameter></ows:Operation>
  <ows:Constraint name="ImplementsResultPaging"><ows:NoValues/><ows:DefaultValue>TRUE</ows:DefaultValue></ows:Constraint>
  <ows:Constraint name="CountDefault"><ows:NoValues/><ows:DefaultValue>1000</ows:DefaultValue></ows:Constraint>
 </ows:OperationsMetadata>
 <wfs:FeatureTypeList>
  <wfs:FeatureType><wfs:Name>ms:dzialki</wfs:Name><wfs:Title>Dzialki</wfs:Title>
   <wfs:DefaultCRS>urn:ogc:def:crs:EPSG::2180</wfs:DefaultCRS></wfs:FeatureType>
 </wfs:FeatureTypeList>
 <fes:Filter_Capabilities><fes:Scalar_Capabilities><fes:ComparisonOperators>
  <fes:ComparisonOperator name="PropertyIsEqualTo"/></fes:ComparisonOperators></fes:Scalar_Capabilities>
  <fes:Spatial_Capabilities><fes:SpatialOperators><fes:SpatialOperator name="BBOX"/></fes:SpatialOperators>
  </fes:Spatial_Capabilities></fes:Filter_Capabilities>
</wfs:WFS_Capabilities>"""

CSW = b"""<csw:Capabilities version="2.0.2" xmlns:csw="http://www.opengis.net/cat/csw/2.0.2"
 xmlns:ows="http://www.opengis.net/ows">
 <ows:ServiceIdentification><ows:Title>CSW GUGiK</ows:Title></ows:ServiceIdentification>
 <ows:OperationsMetadata>
  <ows:Operation name="GetRecords"><ows:Parameter name="outputSchema">
   <ows:Value>http://www.isotc211.org/2005/gmd</ows:Value></ows:Parameter></ows:Operation>
  <ows:Operation name="GetRecordById"/>
 </ows:OperationsMetadata>
</csw:Capabilities>"""


def _items(info):
    return {p.label: p for s in info.sections for p in s.items}


class ServiceInfoTest(unittest.TestCase):
    def test_wms(self):
        info = SI.from_capabilities(WMS_130, "WMS")
        self.assertEqual(info.error, "")
        self.assertEqual(info.title, "Usluga EGiB")
        items = _items(info)
        self.assertEqual(items["Informacja o obiekcie (GetFeatureInfo)"].state, SI.YES)
        self.assertEqual(items["Informacja o obiekcie (GetFeatureInfo)"].value, "1 z 2 warstw")
        self.assertEqual(items["Przezroczyste tło"].state, SI.YES)
        self.assertEqual(items["Zakresy skal"].state, SI.WARN)
        self.assertIn("4096 × 4096", items["Maksymalny rozmiar obrazu"].value)
        self.assertEqual(items["Dostawca"].value, "Starostwo")
        self.assertTrue(items["Układy współrzędnych (3)"].value.startswith("EPSG:2180"))

    def test_wfs(self):
        items = _items(SI.from_capabilities(WFS_200, "WFS"))
        self.assertEqual(items["Stronicowanie"].state, SI.YES)
        self.assertIn("1 000", items["Stronicowanie"].value)
        self.assertEqual(items["Filtry atrybutowe"].value, "=")
        self.assertEqual(items["Filtry przestrzenne"].value, "BBOX")
        self.assertIn("gml", items["Formaty wyjściowe"].value)

    def test_csw(self):
        info = SI.from_capabilities(CSW, "CSW")
        items = _items(info)
        self.assertEqual(info.version, "2.0.2")
        self.assertEqual(items["Rekordy ISO 19139"].state, SI.YES)
        self.assertEqual(items["Rekord po identyfikatorze (GetRecordById)"].state, SI.YES)

    def test_errors(self):
        self.assertTrue(SI.from_capabilities(b"<html", "WMS").error)
        exc = b"<ServiceExceptionReport><ServiceException>Zly parametr</ServiceException></ServiceExceptionReport>"
        self.assertIn("Zly parametr", SI.from_capabilities(exc, "WMS").error)
        self.assertTrue(SI.from_capabilities(WMS_130, "SOS").error)


class CorsTest(unittest.TestCase):
    URL = "https://example.gov.pl/wms?SERVICE=WMS&REQUEST=GetCapabilities"

    def test_pending(self):
        sec = cors.section(self.URL, None, None)
        self.assertEqual(sec.items[0].label, "Sprawdzanie…")

    def test_open(self):
        get = ({"access-control-allow-origin": "*"}, 200, "")
        options = ({"access-control-allow-origin": "*", "access-control-allow-headers": "*"}, 204, "")
        items = {p.label: p for p in cors.section(self.URL, get, options).items}
        self.assertEqual(items[cors.LABEL_DOMAINS].state, SI.YES)
        self.assertEqual(items[cors.LABEL_PREFLIGHT].state, SI.YES)
        self.assertEqual(items["HTTPS"].state, SI.YES)

    def test_blocked_http(self):
        get = ({"content-type": "text/xml"}, 200, "")
        options = ({}, 405, "")
        items = {p.label: p for p in cors.section("http://x/wms", get, options).items}
        self.assertEqual(items[cors.LABEL_DOMAINS].state, SI.NO)
        self.assertEqual(items[cors.LABEL_PREFLIGHT].state, SI.NO)
        self.assertEqual(items["HTTPS"].state, SI.WARN)

    def test_echo_origin_without_vary(self):
        get = ({"access-control-allow-origin": cors.ORIGIN}, 200, "")
        items = {p.label: p for p in cors.section(self.URL, get, ({}, 0, "timeout")).items}
        self.assertEqual(items["Vary: Origin"].state, SI.WARN)
        self.assertIn("nie sprawdzono", items[cors.LABEL_PREFLIGHT].value)


if __name__ == "__main__":
    unittest.main()
