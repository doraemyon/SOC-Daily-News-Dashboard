import io
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT if (PROJECT/'word_report.py').is_file() else PROJECT/'뉴스 클리핑 대시보드'))
import word_report as report


class ReportLayout(unittest.TestCase):
    def articles(self):
        return [dict(title='첫 기사', press='지디넷코리아', published='2026-11-28 15:45',
                     summary='기사 요약입니다.', body='첫 문단입니다.\n\n두 번째 문단입니다.'),
                dict(title='다음 기사', press='데일리시큐', published='2026-11-28 15:12',
                     summary='다음 기사 요약입니다.', body='다음 기사 본문입니다.')]

    def test_tail_fill_changes_only_document_xml_and_includes_last_article(self):
        with patch.object(report,'measured_tails',return_value=[4500,3000]):
            document=report.build_docx(self.articles(),date(2026,11,30),fonts=False)
        with ZipFile(io.BytesIO(document)) as archive:
            doc=report.minidom.parseString(archive.read('word/document.xml'))
            bookmarks=doc.getElementsByTagName('w:bookmarkStart')
            fills=[n for n in bookmarks if n.getAttribute('w:name').startswith('news_tail_')]
            self.assertEqual(len(fills),2)
            paragraph=fills[0].parentNode
            self.assertEqual(paragraph.getElementsByTagName('w:spacing')[0].getAttribute('w:line'),'4500')
            self.assertEqual(fills[-1].parentNode.getElementsByTagName('w:spacing')[0].getAttribute('w:line'),'3000')
            self.assertEqual(report.text_content(paragraph),'')
            breaks=[n for n in doc.getElementsByTagName('w:br') if n.getAttribute('w:type')=='page']
            self.assertTrue(breaks)
        with patch.object(report,'measured_tails',return_value=[800,900]):
            changed=report.fill_article_tails(document,2)
        with ZipFile(io.BytesIO(document)) as before, ZipFile(io.BytesIO(changed)) as after:
            self.assertEqual(before.namelist(),after.namelist())
            for name in before.namelist():
                if name!='word/document.xml':self.assertEqual(before.read(name),after.read(name),name)

    def test_fallback_uses_minimum_height_and_does_not_clip_long_body(self):
        articles=self.articles();articles[0]['body']='긴 기사 문단입니다.\n\n'*400
        with patch.object(report,'measured_tails',return_value=None):
            document=report.build_docx(articles,date(2026,11,30),fonts=False)
        with ZipFile(io.BytesIO(document)) as archive:
            doc=report.minidom.parseString(archive.read('word/document.xml'))
            heights=doc.getElementsByTagName('w:trHeight')
            self.assertTrue(heights)
            self.assertTrue(all(n.getAttribute('w:hRule')!='exact' for n in heights))
            self.assertEqual(report.text_content(doc).count('긴 기사 문단입니다.'),400)

    def test_single_article_also_fills_its_page_and_keeps_a_small_closing_paragraph(self):
        with patch.object(report,'measured_tails',return_value=[5000]) as measure:
            data=report.build_docx(self.articles()[:1],date(2026,11,30),fonts=False)
            self.assertEqual(measure.call_args.args[1],1)
        with ZipFile(io.BytesIO(data)) as archive:
            doc=report.minidom.parseString(archive.read('word/document.xml'))
            body=doc.getElementsByTagName('w:body')[0]
            closing=report.children(body,'p')[-1]
            self.assertEqual(closing.getElementsByTagName('w:spacing')[0].getAttribute('w:line'),'20')
            self.assertFalse(closing.getElementsByTagName('w:br'))


if __name__=='__main__':unittest.main()
