import base64
import io
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from xml.dom import minidom
from zipfile import ZipFile

PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT if (PROJECT/'word_report.py').is_file() else PROJECT/'뉴스 클리핑 대시보드'))
import word_report as report


class LightweightWordText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.article=dict(title='보안 점검 기사',press='언론사',published='2026-11-29 09:23',summary='요약 내용입니다.',body='첫 문단입니다.\n\n두 번째 문단입니다.')
        with patch.object(report,'measured_tails',return_value=[5000]):
            cls.document=report.build_docx([cls.article],date(2026,11,30))
        cls.text,_=report.notepad_word_text(cls.document)
        cls.flat=minidom.parseString(cls.text)
        cls.parts={n.getAttribute('pkg:name'):n for n in cls.flat.getElementsByTagName('pkg:part')}

    def test_copy_has_no_font_files_or_dangling_font_references(self):
        self.assertFalse(any('/fonts/' in name for name in self.parts))
        fonts=self.parts['/word/fontTable.xml']
        self.assertFalse(any(n.localName.startswith('embed') for n in fonts.getElementsByTagNameNS(report.W,'*')))
        relations=self.parts.get('/word/_rels/fontTable.xml.rels')
        if relations:
            self.assertFalse(any(n.getAttribute('Type').endswith('/font') for n in relations.getElementsByTagName('Relationship')))

    def test_content_font_names_and_logo_remain_identical(self):
        with ZipFile(io.BytesIO(self.document)) as source:
            original=minidom.parseString(source.read('word/document.xml')).documentElement.toxml()
            actual=self.parts['/word/document.xml'].getElementsByTagName('w:document')[0].toxml()
            self.assertEqual(original,actual)
            binary=self.parts['/word/media/report-logo.png'].getElementsByTagName('pkg:binaryData')[0].firstChild.data
            self.assertEqual(base64.b64decode(binary),source.read('word/media/report-logo.png'))
            self.assertEqual(len([n for n in source.namelist() if n.startswith('word/fonts/')]),0)
        self.assertIn('맑은 고딕',self.text)

    def test_small_text_does_not_invoke_word_or_restore_fonts_on_failure(self):
        with patch.object(report.subprocess,'run') as run:
            text,compact=report.notepad_word_text(self.document)
            run.assert_not_called()
        self.assertTrue(compact)
        self.assertEqual(text,self.text)
        self.assertLess(len(text),250000)

    def test_input_without_embedded_fonts_also_converts(self):
        with patch.object(report,'measured_tails',return_value=[5000]):
            source=report.build_docx([self.article],date(2026,11,30),fonts=False)
        text,_=report.notepad_word_text(source)
        self.assertIn(self.article['body'].splitlines()[0],text)
        self.assertNotIn('obfuscatedFont',text)


if __name__=='__main__':unittest.main()
