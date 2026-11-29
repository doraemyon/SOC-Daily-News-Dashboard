import base64
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import branding
import calendar_kr
import report_app


class ReportSettingsAPI(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.root=Path(self.folder.name)
        (self.root/'assets').mkdir()
        self.logo=(ROOT/'assets/logo.png').read_bytes()
        (self.root/'assets/logo.png').write_bytes(self.logo)
        self.patches=[patch.object(branding,'ROOT',self.root),patch.object(calendar_kr,'DATA',self.root/'data')]
        for p in self.patches:p.start()
        self.server=report_app.Server(0)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()

    def tearDown(self):
        self.server.shutdown();self.server.server_close()
        for p in reversed(self.patches):p.stop()
        self.folder.cleanup()

    def call(self,path,payload=None):
        headers={'X-Report-Client':'dashboard'}
        data=None
        if payload is not None:
            data=json.dumps(payload,ensure_ascii=False).encode()
            headers['Content-Type']='application/json'
        with urlopen(Request(self.server.origin+'/api/'+path,data=data,headers=headers),timeout=10) as response:
            value=response.read()
            return json.loads(value) if response.headers.get_content_type()=='application/json' else value

    def test_author_and_font_persist_without_changing_shipped_defaults(self):
        self.call('report-settings',{'author':'예시 작성자','font':'돋움','useLogo':True})
        self.assertEqual(self.call('report-settings')['author'],'예시 작성자')
        self.assertEqual(branding.report_settings()['font'],'돋움')
        self.assertTrue((self.root/'data/report_settings.json').is_file())
        self.assertFalse((self.root/'report_settings.json').exists())

    def test_browser_image_request_can_read_logo_only_from_same_origin(self):
        request=Request(self.server.origin+'/api/report-logo',headers={'Sec-Fetch-Site':'same-origin'})
        with urlopen(request,timeout=10) as response:
            self.assertEqual(response.read(),self.logo)
        with self.assertRaises(Exception):
            urlopen(Request(self.server.origin+'/api/report-logo',headers={'Sec-Fetch-Site':'cross-site'}),timeout=10)

    def test_uploaded_logo_is_served_and_can_be_disabled(self):
        self.call('report-settings',{'author':'작성자','font':'맑은 고딕','useLogo':True,'logoData':base64.b64encode(self.logo).decode()})
        self.assertEqual(self.call('report-logo'),self.logo)
        self.assertTrue(self.call('report-settings')['logo'].startswith('assets/user-logo.'))
        self.call('report-settings',{'author':'작성자','font':'맑은 고딕','useLogo':False})
        self.assertEqual(self.call('report-settings')['logo'],'')

    def test_bad_image_does_not_save_partial_settings(self):
        with self.assertRaises(HTTPError) as result:
            self.call('report-settings',{'author':'변경되면 안 됨','font':'맑은 고딕','useLogo':True,'logoData':'not an image'})
        self.assertEqual(result.exception.code,400)
        self.assertEqual(self.call('report-settings')['author'],branding.DEFAULTS['author'])


if __name__=='__main__':unittest.main()
