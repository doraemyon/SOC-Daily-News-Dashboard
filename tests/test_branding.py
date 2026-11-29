import io
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from xml.dom import minidom
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import branding
import word_report as report


class Appearance(unittest.TestCase):
    article = dict(title='예시 기사', press='예시 뉴스', published='2026-11-29 09:00', summary='예시 요약', body='첫 문단입니다.\n\n두 번째 문단입니다.')

    def document(self, settings):
        with patch.object(report, 'report_settings', return_value=settings), patch.object(report, 'measured_tails', return_value=[5000]):
            return report.build_docx([self.article], date(2026, 11, 30))

    def test_configured_font_author_and_logo_are_applied(self):
        settings = {**branding.DEFAULTS, 'font': '돋움', 'author': '보고서 작성자', 'organization': 'TEST TEAM'}
        with ZipFile(io.BytesIO(self.document(settings))) as archive:
            self.assertEqual(archive.read('word/media/report-logo.png'), (branding.ROOT/'assets/logo.png').read_bytes())
            doc = minidom.parseString(archive.read('word/document.xml'))
            self.assertTrue(all(n.getAttribute('w:eastAsia')=='돋움' for n in doc.getElementsByTagName('w:rFonts')))
            self.assertIn('TEST TEAM', doc.toxml())
            self.assertIn('보고서 작성자', doc.toxml())
            self.assertFalse(any('/fonts/' in n for n in archive.namelist()))

    def test_logo_can_be_omitted_without_dangling_reference(self):
        with ZipFile(io.BytesIO(self.document({**branding.DEFAULTS, 'logo': ''}))) as archive:
            self.assertFalse(any(n.startswith('word/media/') for n in archive.namelist()))
            self.assertNotIn(b'rIdLogo', archive.read('word/document.xml'))
            self.assertNotIn(b'rIdLogo', archive.read('word/_rels/document.xml.rels'))

    def test_logo_must_be_in_assets(self):
        with self.assertRaises(ValueError):
            branding.report_logo({**branding.DEFAULTS, 'logo': '../template.docx'})

    def test_replacing_logo_file_is_read_on_next_generation(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'assets').mkdir()
            logo=root/'assets/logo.png'
            logo.write_bytes((branding.ROOT/'assets/logo.png').read_bytes())
            with patch.object(branding, 'ROOT', root):
                before=branding.report_logo(branding.DEFAULTS)['data']
                logo.write_bytes(before+b'changed')
                after=branding.report_logo(branding.DEFAULTS)['data']
            self.assertEqual(after, before+b'changed')


if __name__ == '__main__':
    unittest.main()
