"""Ensure public release audits reject private settings and embedded font data."""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
import package_release
import check_release


class PublicRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.archive = Path(cls.folder.name)/'public.zip'
        with contextlib.redirect_stdout(io.StringIO()):
            package_release.build(cls.archive)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def altered(self, replacements):
        target = io.BytesIO()
        with ZipFile(self.archive) as original, ZipFile(target, 'w') as edited:
            for name in original.namelist():
                edited.writestr(name, replacements.get(name, original.read(name)))
            for name, data in replacements.items():
                if name not in original.namelist():
                    edited.writestr(name, data)
        target.seek(0)
        return target

    def test_clean_public_runtime_is_accepted(self):
        self.assertEqual(check_release.inspect_archive(self.archive)['public_release'], 'verified')

    def test_real_calendar_settings_cannot_be_shipped(self):
        with self.assertRaises(ValueError):
            check_release.inspect_archive(self.altered({'data/calendar_api.json': b'{"serviceKey":"synthetic-test-key"}'}))

    def test_a_key_cannot_be_hidden_in_the_example_settings(self):
        value = json.dumps({'serviceKey':'synthetic-test-key','issuedOn':'','expiresOn':''}).encode()
        with self.assertRaises(ValueError):
            check_release.inspect_archive(self.altered({'data/calendar_api.example.json':value}))

    def test_a_personal_logo_cannot_be_shipped(self):
        with self.assertRaises(ValueError):
            check_release.inspect_archive(self.altered({'assets/user-logo.png': b'synthetic-user-image'}))

    def test_embedded_font_binary_cannot_be_shipped(self):
        data = io.BytesIO()
        with ZipFile(ROOT/'template.docx') as original, ZipFile(data, 'w') as edited:
            for name in original.namelist():
                edited.writestr(name, original.read(name))
            edited.writestr('word/fonts/custom.odttf', b'synthetic-font-data')
        with self.assertRaises(ValueError):
            check_release.inspect_archive(self.altered({'template.docx':data.getvalue()}))


if __name__ == '__main__':
    unittest.main()
