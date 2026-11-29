import importlib.util
import json
import unittest
from pathlib import Path
from xml.dom import minidom
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('check_template',ROOT/'tools/check_template.py')
checker=importlib.util.module_from_spec(spec);spec.loader.exec_module(checker)


class RetainedLayout(unittest.TestCase):
    def test_paragraph_table_and_page_geometry_are_preserved(self):
        checker.check()

    def test_logo_frame_and_cover_slots_stay_at_reference_positions(self):
        with ZipFile(ROOT/'template.docx') as archive:
            doc=minidom.parseString(archive.read('word/document.xml'))
        body=doc.getElementsByTagName('w:body')[0]
        blocks=[n for n in body.childNodes if n.nodeType==n.ELEMENT_NODE]
        self.assertEqual([i for i,n in enumerate(blocks) if n.tagName=='w:tbl'][:4],[5,21,23,27])
        extent=blocks[0].getElementsByTagName('wp:extent')[0]
        self.assertEqual((extent.getAttribute('cx'),extent.getAttribute('cy')),('1626243','324449'))
        title=''.join(n.firstChild.data for n in blocks[5].getElementsByTagName('w:t') if n.firstChild)
        self.assertEqual(title,'일일 뉴스 클리핑(Daily News Clipping)')


if __name__=='__main__':unittest.main()
