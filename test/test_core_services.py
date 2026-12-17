# -*- coding: utf-8 -*-
"""Testy parserów ATOM, CSW, SOS - bez QGIS:  python test/test_core_services.py"""
import os
import sys
import unittest
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import atom, csw, sos  # noqa: E402

SERVICE_FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:inspire_dls="http://inspire.ec.europa.eu/schemas/inspire_dls/1.0">
 <title>Usluga pobierania BDOT10k</title><subtitle>Marszalek</subtitle><updated>2026-01-01T00:00:00Z</updated>
 <link rel="describedby" href="https://x/csw?id=1" type="application/xml"/>
 <entry>
  <title>BDOT10k powiat krakowski</title><id>https://x/atom/BDOT10k/1206</id>
  <inspire_dls:spatial_dataset_identifier_code>PL.PZGiK.994.1206</inspire_dls:spatial_dataset_identifier_code>
  <inspire_dls:spatial_dataset_identifier_namespace>PL.PZGiK.994</inspire_dls:spatial_dataset_identifier_namespace>
  <link rel="alternate" type="application/atom+xml" href="1206.xml" title="Kanal zbioru"/>
  <category term="http://www.opengis.net/def/crs/EPSG/0/2180" label="PL-1992"/>
 </entry>
</feed>"""

DATASET_FEED = b"""<feed xmlns="http://www.w3.org/2005/Atom">
 <title>BDOT10k 1206</title>
 <entry><title>GML</title>
  <link rel="alternate" type="application/gml+xml" href="https://x/files/PL.PZGiK.994.1206__OT_BUBD_A.zip" length="10485760"/>
  <link rel="section" type="application/geopackage+sqlite3" href="/files/1206%20bdot.gpkg" length="2048"/>
 </entry>
</feed>"""

ISO = """<csw:GetRecordsResponse xmlns:csw="http://www.opengis.net/cat/csw/2.0.2" xmlns:gmd="http://www.isotc211.org/2005/gmd" xmlns:gco="http://www.isotc211.org/2005/gco">
 <csw:SearchResults>
  <gmd:MD_Metadata>
   <gmd:fileIdentifier><gco:CharacterString>uuid-1</gco:CharacterString></gmd:fileIdentifier>
   <gmd:hierarchyLevel><gmd:MD_ScopeCode codeListValue="dataset"/></gmd:hierarchyLevel>
   <gmd:identificationInfo><gmd:MD_DataIdentification>
    <gmd:citation><gmd:CI_Citation>
     <gmd:title><gco:CharacterString>Ewidencja Gruntow i Budynkow powiatu</gco:CharacterString></gmd:title>
     <gmd:date><gmd:CI_Date><gmd:date><gco:Date>2025-05-01</gco:Date></gmd:date></gmd:CI_Date></gmd:date>
     <gmd:identifier><gmd:RS_Identifier>
      <gmd:code><gco:CharacterString>2</gco:CharacterString></gmd:code>
      <gmd:codeSpace><gco:CharacterString>PL.PZGiK.</gco:CharacterString></gmd:codeSpace>
     </gmd:RS_Identifier></gmd:identifier>
    </gmd:CI_Citation></gmd:citation>
    <gmd:abstract><gco:CharacterString>Opis zbioru</gco:CharacterString></gmd:abstract>
    <gmd:pointOfContact><gmd:CI_ResponsibleParty>
     <gmd:organisationName><gco:CharacterString>Starostwo</gco:CharacterString></gmd:organisationName>
     <gmd:contactInfo><gmd:CI_Contact><gmd:address><gmd:CI_Address><gmd:electronicMailAddress>
      <gco:CharacterString>geo@starostwo.pl</gco:CharacterString></gmd:electronicMailAddress></gmd:CI_Address></gmd:address></gmd:CI_Contact></gmd:contactInfo>
    </gmd:CI_ResponsibleParty></gmd:pointOfContact>
    <gmd:descriptiveKeywords><gmd:MD_Keywords><gmd:keyword><gco:CharacterString>Działki katastralne</gco:CharacterString></gmd:keyword></gmd:MD_Keywords></gmd:descriptiveKeywords>
    <gmd:extent><gmd:EX_Extent><gmd:geographicElement><gmd:EX_GeographicBoundingBox>
     <gmd:westBoundLongitude><gco:Decimal>19.1</gco:Decimal></gmd:westBoundLongitude>
     <gmd:eastBoundLongitude><gco:Decimal>20.2</gco:Decimal></gmd:eastBoundLongitude>
     <gmd:southBoundLatitude><gco:Decimal>49.8</gco:Decimal></gmd:southBoundLatitude>
     <gmd:northBoundLatitude><gco:Decimal>50.3</gco:Decimal></gmd:northBoundLatitude>
    </gmd:EX_GeographicBoundingBox></gmd:geographicElement></gmd:EX_Extent></gmd:extent>
   </gmd:MD_DataIdentification></gmd:identificationInfo>
   <gmd:distributionInfo><gmd:MD_Distribution><gmd:transferOptions><gmd:MD_DigitalTransferOptions><gmd:onLine>
    <gmd:CI_OnlineResource><gmd:linkage><gmd:URL>https://x/wms</gmd:URL></gmd:linkage>
     <gmd:protocol><gco:CharacterString>OGC:WMS</gco:CharacterString></gmd:protocol></gmd:CI_OnlineResource>
   </gmd:onLine></gmd:MD_DigitalTransferOptions></gmd:transferOptions></gmd:MD_Distribution></gmd:distributionInfo>
  </gmd:MD_Metadata>
  <gmd:MD_Metadata><gmd:fileIdentifier><gco:CharacterString>uuid-20</gco:CharacterString></gmd:fileIdentifier>
   <gmd:identificationInfo><gmd:MD_DataIdentification><gmd:citation><gmd:CI_Citation>
    <gmd:title><gco:CharacterString>Inny</gco:CharacterString></gmd:title>
    <gmd:identifier><gmd:MD_Identifier><gmd:code><gco:CharacterString>PL.PZGiK.20</gco:CharacterString></gmd:code></gmd:MD_Identifier></gmd:identifier>
   </gmd:CI_Citation></gmd:citation></gmd:MD_DataIdentification></gmd:identificationInfo>
  </gmd:MD_Metadata>
 </csw:SearchResults>
</csw:GetRecordsResponse>""".encode("utf-8")

SOS_CAPS = b"""<sos:Capabilities version="2.0.0" xmlns:sos="http://www.opengis.net/sos/2.0" xmlns:swes="http://www.opengis.net/swes/2.0"
 xmlns:ows="http://www.opengis.net/ows/1.1" xmlns:gml="http://www.opengis.net/gml/3.2">
 <ows:ServiceIdentification><ows:Title>IMGW Hydro SOS</ows:Title></ows:ServiceIdentification>
 <ows:ServiceProvider><ows:ProviderName>IMGW-PIB</ows:ProviderName></ows:ServiceProvider>
 <sos:contents><sos:Contents>
  <swes:offering><sos:ObservationOffering>
   <swes:identifier>offering_hydro</swes:identifier>
   <swes:procedure>proc_1</swes:procedure>
   <swes:observableProperty>WaterLevel</swes:observableProperty>
   <swes:observableProperty>Discharge</swes:observableProperty>
   <sos:phenomenonTime><gml:TimePeriod gml:id="t1"><gml:beginPosition>2020-01-01</gml:beginPosition><gml:endPosition>2026-11-09</gml:endPosition></gml:TimePeriod></sos:phenomenonTime>
  </sos:ObservationOffering></swes:offering>
 </sos:Contents></sos:contents>
</sos:Capabilities>"""

SOS_FOI = b"""<sos:GetFeatureOfInterestResponse xmlns:sos="http://www.opengis.net/sos/2.0" xmlns:sams="http://www.opengis.net/samplingSpatial/2.0" xmlns:gml="http://www.opengis.net/gml/3.2">
 <sos:featureMember><sams:SF_SpatialSamplingFeature gml:id="f1">
  <gml:identifier codeSpace="x">150190340</gml:identifier><gml:name>KRAKOW-BIELANY</gml:name>
  <sams:shape><gml:Point gml:id="p1" srsName="http://www.opengis.net/def/crs/EPSG/0/4326"><gml:pos>50.04 19.84</gml:pos></gml:Point></sams:shape>
 </sams:SF_SpatialSamplingFeature></sos:featureMember>
</sos:GetFeatureOfInterestResponse>"""


class AtomTest(unittest.TestCase):
    def test_service_and_dataset_feed(self):
        f = atom.parse_feed(SERVICE_FEED, "https://x/atom/BDOT10k")
        e = f.entries[0]
        self.assertEqual(e.feed_links[0].href, "https://x/atom/1206.xml")
        self.assertEqual(e.crs, ["EPSG:2180"])
        self.assertEqual(e.dataset_code, "PL.PZGiK.994.1206")
        self.assertEqual(e.downloads, [])
        d = atom.parse_feed(DATASET_FEED, "https://x/atom/1206.xml").entries[0].downloads
        self.assertEqual([(l.file_name, l.format_label) for l in d],
                         [("PL.PZGiK.994.1206__OT_BUBD_A.zip", "GML"), ("1206_bdot.gpkg", "GPKG")])
        self.assertEqual(d[1].href, "https://x/files/1206%20bdot.gpkg")
        self.assertEqual(atom.human_size(d[0].length), "10.0 MB")

    def test_not_atom(self):
        with self.assertRaises(Exception):
            atom.parse_feed(b"<html/>")


class CswTest(unittest.TestCase):
    def test_parse_and_match(self):
        recs = csw.parse_records(ISO)
        r = recs[0]
        self.assertEqual((r.file_id, r.type, r.date, r.organisation, r.email),
                         ("uuid-1", "dataset", "2025-05-01", "Starostwo", "geo@starostwo.pl"))
        self.assertEqual(r.bbox, (19.1, 49.8, 20.2, 50.3))
        self.assertEqual(r.links, [("OGC:WMS", "https://x/wms")])
        self.assertIn("Działki katastralne", r.keywords)
        exact, rest = csw.best_records(recs, "PL.PZGiK.2")
        self.assertEqual([x.file_id for x in exact], ["uuid-1"])   # PL.PZGiK.20 nie pasuje
        self.assertEqual(csw.best_records(recs, "PL.PZGiK.20")[0][0].file_id, "uuid-20")
        page = csw.records_html(exact, rest, "http://m/csw", "PL.PZGiK.2", "http://gugik/szukaj")
        for fragment in ("<b>Ewidencja Gruntow i Budynkow powiatu</b>", "mailto:geo@starostwo.pl",
                         "19.100, 49.800, 20.200, 50.300", "REQUEST=GetRecordById", "http://gugik/szukaj"):
            self.assertIn(fragment, page)
        self.assertIn("Nie znaleziono rekordu", csw.records_html([], rest, "http://m/csw", "PL.PZGiK.2", "u"))

    def test_url(self):
        q = parse_qs(urlsplit(csw.getrecords_url("http://m/csw?service=CSW&request=GetCapabilities",
                                                 "PL.PZGiK.2")).query)
        self.assertEqual(q["REQUEST"], ["GetRecords"])
        self.assertIn("<Literal>%PL.PZGiK.2%</Literal>", q["CONSTRAINT"][0])
        self.assertNotIn("GetCapabilities", csw.getrecords_url("http://m/csw?request=GetCapabilities", "x"))


class SosTest(unittest.TestCase):
    def test_caps(self):
        c = sos.parse_capabilities(SOS_CAPS)
        self.assertEqual((c.title, c.provider, c.version), ("IMGW Hydro SOS", "IMGW-PIB", "2.0.0"))
        o = c.offerings[0]
        self.assertEqual((o.identifier, o.properties, o.time_end), ("offering_hydro", ["WaterLevel", "Discharge"], "2026-11-09"))

    def test_foi(self):
        f = sos.parse_features(SOS_FOI)[0]
        self.assertEqual((f.identifier, f.name, f.coords), ("150190340", "KRAKOW-BIELANY", (50.04, 19.84)))
        self.assertTrue(sos.axis_is_authority_order(f.srs))
        self.assertIn("request=GetFeatureOfInterest", sos.foi_url("https://imgw/kvp"))


if __name__ == "__main__":
    unittest.main()
