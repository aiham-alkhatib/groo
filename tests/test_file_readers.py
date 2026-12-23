"""Every format we can read (): each reader on the
smallest file its own specification allows, written here by hand -- no library, nothing from the machine.

What each test holds to: the file's own numbers come out unchanged, what was not read is said first,
and a closed format is answered with what to export instead of a guess.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import extract  # noqa: E402
import file_readers  # noqa: E402

LANDXML = """<?xml version="1.0"?>
<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2">
 <Units><Metric linearUnit="meter" areaUnit="squareMeter" volumeUnit="cubicMeter"/></Units>
 <Application name="Autodesk Civil 3D" version="2024"/>
 <CgPoints>
  <CgPoint name="1" code="EG">1000.000 2000.000 50.125</CgPoint>
  <CgPoint name="2" code="EG">1010.000 2005.000 51.500</CgPoint>
  <CgPoint name="3" code="TREE">1003.000 2001.000 50.900</CgPoint>
 </CgPoints>
 <Surfaces><Surface name="EG"><Definition surfType="TIN">
  <Pnts><P id="1">1000 2000 50.125</P><P id="2">1010 2005 51.5</P><P id="3">1003 2001 50.9</P></Pnts>
  <Faces><F>1 2 3</F></Faces></Definition></Surface></Surfaces>
 <Alignments><Alignment name="Road A" length="250.5" staStart="0">
  <CoordGeom><Line/><Curve/><Line/></CoordGeom>
  <Profile><ProfAlign name="FG"><PVI>0 50</PVI><ParaCurve length="40">120 53.2</ParaCurve><PVI>250.5 51</PVI></ProfAlign></Profile>
  <CrossSects><CrossSect sta="0"/><CrossSect sta="20"/></CrossSects>
 </Alignment></Alignments>
</LandXML>"""

MSP = """<?xml version="1.0"?>
<Project xmlns="http://schemas.microsoft.com/project"><Name>Villa</Name><StartDate>2026-10-01T08:00:00</StartDate>
 <Tasks>
  <Task><UID>1</UID><ID>1</ID><Name>Excavation</Name><OutlineLevel>1</OutlineLevel><Start>2026-10-01T08:00:00</Start>
   <Finish>2026-10-03T17:00:00</Finish><Duration>PT24H0M0S</Duration><Critical>1</Critical></Task>
  <Task><UID>2</UID><ID>2</ID><Name>Footings</Name><OutlineLevel>1</OutlineLevel><Duration>PT16H0M0S</Duration>
   <PredecessorLink><PredecessorUID>1</PredecessorUID><Type>1</Type></PredecessorLink></Task>
 </Tasks></Project>"""

IFC = r"""ISO-10303-21;
HEADER;
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPROJECT('0YvctVUKr0kugbFTf53O9L',$,'Tower \X2\0628\X0\',$,$,$,$,$,$);
#10=IFCBUILDINGSTOREY('1YvctVUKr0kugbFTf53O9L',$,'Level 1',$,$,$,$,$,.ELEMENT.,3.5);
#11=IFCBUILDINGSTOREY('2YvctVUKr0kugbFTf53O9L',$,'Ground',$,$,$,$,$,.ELEMENT.,0.);
#20=IFCWALL('3YvctVUKr0kugbFTf53O9L',$,'W1; outer',$,$,$,$,$,$);
#21=IFCWALL('4YvctVUKr0kugbFTf53O9L',$,'W2',$,$,$,$,$,$);
#22=IFCSLAB('5YvctVUKr0kugbFTf53O9L',$,'S1',$,$,$,$,$,$);
#30=IFCQUANTITYVOLUME('NetVolume',$,$,2.5,$);
#31=IFCQUANTITYVOLUME('NetVolume',$,$,1.25,$);
#40=IFCPROPERTYSINGLEVALUE('FireRating',$,IFCLABEL('2h'),$);
#50=IFCCARTESIANPOINT((0.,0.,0.));
ENDSEC;
END-ISO-10303-21;
"""

XER = "\n".join([
    "ERMHDR\t22.12",
    "%T\tPROJECT", "%F\tproj_id\tproj_short_name\tlast_recalc_date", "%R\t1\tVILLA-01\t2026-10-01 08:00",
    "%T\tPROJWBS", "%F\twbs_id\twbs_name", "%R\t7\tSubstructure",
    "%T\tTASK", "%F\ttask_id\ttask_code\ttask_name\twbs_id\tstatus_code\ttarget_drtn_hr_cnt\ttotal_float_hr_cnt"
    "\tearly_start_date\tearly_end_date",
    "%R\t100\tA1000\tExcavation\t7\tTK_NotStart\t24\t0\t2026-10-01 08:00\t2026-10-03 17:00",
    "%R\t101\tA1010\tFootings\t7\tTK_NotStart\t16\t8\t2026-10-06 08:00\t2026-10-07 17:00",
    "%T\tTASKPRED", "%F\ttask_id\tpred_task_id\tpred_type\tlag_hr_cnt", "%R\t101\t100\tPR_FS\t0",
    "%E",
])

RTF = r"{\rtf1\ansi{\fonttbl{\f0 Arial;}}{\*\generator X;}Slab \b C30\b0  concrete\par Qty: 12.5 m\'b3\par \u1605?\u1578?}"

EML = """From: site@example.com
To: office@example.com
Subject: Rebar delivery
Date: Wed, 30 Sep 2026 10:00:00 +0000
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="b"

--b
Content-Type: text/plain; charset=utf-8

Delivery moved to Friday.
--b
Content-Type: application/pdf
Content-Disposition: attachment; filename="note.pdf"

JVBERi0=
--b--
"""


class Readers(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="readers-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def put(self, name: str, text: str | bytes) -> Path:
        p = self.tmp / name
        (p.write_bytes if isinstance(text, bytes) else lambda t: p.write_text(t, encoding="utf-8"))(text)
        return p

    def test_landxml_keeps_every_number(self):
        text, _ = extract.read(self.put("site.xml", LANDXML))
        self.assertIn("Units (Metric): linearUnit=meter", text)
        self.assertIn("Survey points: 3", text)
        self.assertIn("1: 1000.000 2000.000 50.125   [EG]", text)
        self.assertIn("EG ×2", text)
        self.assertIn("Elevation 50.125 .. 51.5", text)
        self.assertIn("Surface: EG (TIN)", text)
        self.assertIn("3 points · 1 triangles", text)
        self.assertIn("Length 250.5", text)
        self.assertIn("Line ×2, Curve ×1", text)
        self.assertIn("ParaCurve: 120 53.2 · curve 40", text)
        self.assertIn("Cross sections: 2 · stations 0 .. 20", text)

    def test_landxml_without_units_says_ask(self):
        text, _ = extract.read(self.put("p.xml", LANDXML.replace(
            '<Units><Metric linearUnit="meter" areaUnit="squareMeter" volumeUnit="cubicMeter"/></Units>', "")))
        self.assertIn("does not name them", text)

    def test_ms_project(self):
        text, _ = extract.read(self.put("plan.xml", MSP))
        self.assertIn("Project: Villa", text)
        self.assertIn("Tasks: 2", text)
        self.assertIn("Excavation | 2026-10-01T08:00:00 → 2026-10-03T17:00:00 | 24h", text)
        self.assertIn("critical", text)
        self.assertIn("after: Excavation(FS)", text)

    def test_any_xml_is_outlined_and_says_partly(self):
        text, _ = extract.read(self.put("x.xml", "<a><b>one</b><b>two</b></a>"))
        self.assertIn("PARTLY READ", text)
        self.assertIn("b ×2", text)
        self.assertIn("two", text)

    def test_xml_entity_blowup_refused(self):
        bomb = ('<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa">'
                + "".join(f'<!ENTITY {c} "{("&" + p + ";") * 10}">' for p, c in zip("abcdefgh", "bcdefghi"))
                + ']><l>&i;</l>')
        with self.assertRaises(extract.Cannot):
            extract.read(self.put("bomb.xml", bomb))

    def test_ifc(self):
        text, _ = extract.read(self.put("m.ifc", IFC))
        self.assertTrue(text.splitlines()[1].startswith("NOT READ: the geometry"))
        self.assertIn("Schema: IFC4 · project: Tower ب", text)
        self.assertIn("Storeys: 2", text)
        self.assertLess(text.index("Ground"), text.index("Level 1"))
        self.assertIn("IFCWALL ×2", text)
        self.assertIn("IFCSLAB ×1", text)
        self.assertIn("NetVolume (volume): 2 · sum 3.75", text)
        self.assertIn("FireRating ×1", text)

    def test_ifc_string_forms(self):
        self.assertEqual(file_readers.ifc_text(r"\X2\0645062A0631\X0\ it''s"), "متر it's")

    def test_xer(self):
        text, _ = extract.read(self.put("s.xer", XER))
        self.assertIn("Project: VILLA-01", text)
        self.assertIn("A1010 | Footings | Substructure | NotStart | 16 | 2026-10-06 08:00 → 2026-10-07 17:00 | 8 | A1000(FS)",
                      text)

    def test_pptx_in_slide_order_with_notes(self):
        p = self.tmp / "d.pptx"
        a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
        with zipfile.ZipFile(p, "w") as z:
            for n, words in ((10, "Tenth"), (2, "Second")):
                z.writestr(f"ppt/slides/slide{n}.xml", f"<sld {a}><a:p><a:r><a:t>{words}</a:t></a:r></a:p></sld>")
            z.writestr("ppt/notesSlides/notesSlide2.xml", f"<n {a}><a:p><a:r><a:t>Say this</a:t></a:r></a:p></n>")
        text, pages = extract.read(p)
        self.assertEqual(pages, 2)
        self.assertLess(text.index("Second"), text.index("Tenth"))
        self.assertIn("Notes: Say this", text)

    def test_ods_values_and_formulas(self):
        p = self.tmp / "q.ods"
        t = ('xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
             'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
             'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"')
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("content.xml", f'<office:document-content {t}><office:body><office:spreadsheet>'
                       '<table:table table:name="BOQ"><table:table-row>'
                       '<table:table-cell><text:p>Concrete</text:p></table:table-cell>'
                       '<table:table-cell table:number-columns-repeated="2"/>'
                       '<table:table-cell office:value="12.5" table:formula="of:=[.B1]*2"><text:p>12.5</text:p></table:table-cell>'
                       '</table:table-row></table:table></office:spreadsheet></office:body></office:document-content>')
        text, _ = extract.read(p)
        self.assertIn("A1: Concrete", text)
        self.assertIn("D1: 12.5   [of:=[.B1]*2]", text)

    def test_rtf(self):
        text, _ = extract.read(self.put("n.rtf", RTF))
        self.assertIn("Slab C30 concrete", text)
        self.assertIn("12.5 m³", text)
        self.assertIn("مت", text)
        self.assertNotIn("Arial", text)

    def test_eml_names_attachments_as_not_read(self):
        text, _ = extract.read(self.put("m.eml", EML))
        self.assertIn("Subject: Rebar delivery", text)
        self.assertIn("Delivery moved to Friday.", text)
        self.assertIn("NOT READ: the attachments", text)
        self.assertIn("note.pdf", text)

    def test_geojson(self):
        text, _ = extract.read(self.put("p.geojson", '{"type":"FeatureCollection","features":['
                                        '{"type":"Feature","geometry":{"type":"Point","coordinates":[51.5,25.3]},'
                                        '"properties":{"plot":"A-12"}}]}'))
        self.assertIn("Features: 1 · Point ×1", text)
        self.assertIn('"plot": "A-12"', text)

    def test_kmz(self):
        p = self.tmp / "m.kmz"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("doc.kml", '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>Gate</name>'
                                  '<Point><coordinates>51.5,25.3,0</coordinates></Point></Placemark></Document></kml>')
        text, _ = extract.read(p)
        self.assertIn("Gate · Point · 1 vertices · first 51.5,25.3,0", text)

    def test_zip_reads_inside_and_names_the_rest(self):
        p = self.tmp / "a.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("docs/notes.txt", "Pour on Monday")
            z.writestr("run.exe", b"MZ")
            z.writestr("../../escape.txt", "outside")
        text, _ = extract.read(p)
        self.assertIn("Pour on Monday", text)
        self.assertIn("NOT READ: 1 files inside -- run.exe", text)
        self.assertIn("outside", text)                       # read, but under a made-up name
        self.assertFalse((self.tmp.parent / "escape.txt").exists())

    def test_zip_bomb_refused_before_unpacking(self):
        p = self.tmp / "big.zip"
        with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("zeros.txt", b"\0" * (file_readers.ZIP_BYTES + 1))
        with self.assertRaises(extract.Cannot):
            extract.read(p)

    def test_staad_sections_named(self):
        text, _ = extract.read(self.put("frame.std", "STAAD SPACE\nUNIT METER KN\nJOINT COORDINATES\n1 0 0 0;\n"
                                                     "MEMBER INCIDENCES\n1 1 2;\nFINISH\n"))
        self.assertIn("STAAD.Pro input", text)
        self.assertIn("JOINT COORDINATES · MEMBER INCIDENCES", text)

    def test_closed_formats_say_what_to_export(self):
        for name, word in (("model.rvt", "IFC"), ("plan.mpp", "XML"), ("old.xls", ".xlsx")):
            with self.subTest(name):
                with self.assertRaises(extract.Cannot) as got:
                    extract.read(self.put(name, b"\xd0\xcf\x11\xe0"))
                self.assertIn(word, str(got.exception))

    def test_readable_knows_the_new_formats(self):
        for s in (".ifc", ".xer", ".xml", ".pptx", ".ods", ".zip", ".eml", ".std", ".xlsm"):
            self.assertTrue(extract.readable(Path("f" + s)), s)
        self.assertFalse(extract.readable(Path("f.rvt")))


if __name__ == "__main__":
    unittest.main()
