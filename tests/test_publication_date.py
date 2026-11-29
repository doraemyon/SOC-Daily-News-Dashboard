"""Publication-time regression cases, using synthetic markup from unrelated layouts."""
import json
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import news
import report_app

URL = 'https://unseen-publication.test/story/date-check'
TITLE = '서비스 계정 보안 점검 절차 안내'
PARAGRAPHS = [
    '담당 부서는 운영 중인 서비스의 계정과 권한을 점검하고 사용하지 않는 접근 권한을 정리했다. 점검 결과는 부서별 담당자에게 공유했으며 후속 조치가 필요한 항목을 확인했다.',
    '업데이트를 적용하기 전에는 검증 환경에서 서비스 영향을 확인하고 복구 절차를 점검한다. 관련 부서는 정기적인 검토를 통해 변경된 운영 환경을 반영할 계획이다.',
]


def page(meta='', header='', before='', after='', schema=None, heading=True, body_extra=''):
    structured = ''
    if schema is not None:
        data = {'@type':'NewsArticle', 'headline':TITLE, 'mainEntityOfPage':URL, **schema}
        structured = '<script type="application/ld+json">'+json.dumps(data,ensure_ascii=False)+'</script>'
    return ('<html><head><meta property="og:title" content="'+TITLE+'">'+meta+structured+'</head><body>'+before+
            '<article>'+('<h1>'+TITLE+'</h1>' if heading else '')+header+
            '<div class="opaque-prose">'+''.join('<p>'+p+'</p>' for p in PARAGRAPHS)+body_extra+'</div></article>'+after+'</body></html>')


def extract(content):
    return news.parse_article_page(URL, content)


class TimestampFormats(unittest.TestCase):
    def test_korean_iso_rfc_and_javascript_date_formats(self):
        cases = {
            '2026-11-30 06:16':'2026-11-30 06:16',
            '(2026-11-30 06:16:33)':'2026-11-30 06:16',
            '2026-11-29T21:16:33.123Z':'2026-11-30 06:16',
            '2026-11-30T06:16:33+09:00':'2026-11-30 06:16',
            '2026. 11. 30. (월) 오전 6:16':'2026-11-30 06:16',
            '2026년 11월 30일 오후 6시 16분':'2026-11-30 18:16',
            '2026.11.30 오후 12:16':'2026-11-30 12:16',
            '2026.11.30 오전 12:16':'2026-11-30 00:16',
            '2026-11-30 6:16 PM':'2026-11-30 18:16',
            'Mon Nov 30 06:16:33 KST 2026':'2026-11-30 06:16',
            'Mon, 30 Nov 2026 06:16:33 +0900':'2026-11-30 06:16',
            'Sun, 29 Nov 2026 21:16:33 GMT':'2026-11-30 06:16',
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(news.display_published(value), expected)

    def test_invalid_or_date_only_values_do_not_invent_a_time(self):
        for value in ['', None, {}, 20261130, '2026-11-30', '2026년 11월 30일', '오늘',
                      '2026-02-30 06:16', '2026-11-30 25:16', '2026-11-30 06:65',
                      '2026-11-30 06:16:75', '2026-11-30 06:16 +0965']:
            with self.subTest(value=value):
                self.assertEqual(news.display_published(value), '')


class PublicationSources(unittest.TestCase):
    def test_dynamic_schema_and_duplicate_metadata_preserve_publication_not_modification(self):
        content=page(meta='<meta name="same-date-field" id="ld-published" content="Mon Nov 30 06:16:33 KST 2026">'
                     '<meta name="same-date-field" id="ld-modified" content="Mon Nov 30 06:41:43 KST 2026">'
                     '<script id="schema-ld-json" type="application/ld+json"></script>')
        self.assertEqual(extract(content)['published'], '2026-11-30 06:16')

    def test_metadata_aliases_use_one_common_rule(self):
        for key in ['article:published_time','datePublished','pubdate','publish_date',
                    'parsely-pub-date','sailthru.date','DC.date.issued','dcterms.issued']:
            with self.subTest(key=key):
                self.assertEqual(extract(page(meta=f'<meta name="{key}" content="2026-11-30T06:16:33+09:00">'))['published'],'2026-11-30 06:16')

    def test_invalid_structured_time_falls_back_to_valid_metadata(self):
        result=extract(page(schema={'datePublished':'not a timestamp'},meta='<meta property="article:published_time" content="2026-11-30 06:16">'))
        self.assertEqual(result['published'],'2026-11-30 06:16')

    def test_date_only_metadata_falls_back_to_visible_approval_time(self):
        result=extract(page(schema={'datePublished':'2026-11-30'},header='<div class="article_date"><span>승인</span><span>2026-11-30 06:16</span></div>'))
        self.assertEqual(result['published'],'2026-11-30 06:16')

    def test_visible_korean_labels_do_not_require_a_publisher_selector(self):
        for label in ['승인','입력','등록','게시','발행']:
            with self.subTest(label=label):
                result=extract(page(header=f'<div class="opaque-17"><span>{label}</span><span>2026-11-30 06:16</span></div>'))
                self.assertEqual(result['published'],'2026-11-30 06:16')

    def test_header_text_can_supply_dates_without_entering_article_body(self):
        header='<header><h1>'+TITLE+'</h1><div class="byline">기자 소개 · 입력 2026.11.30 오전 6:16</div></header>'
        result=extract(page(header=header,heading=False))
        self.assertEqual(result['published'],'2026-11-30 06:16')
        self.assertEqual(result['body'],'\n\n'.join(PARAGRAPHS))

    def test_time_datetime_and_microdata_are_supported(self):
        for markup in ['<time datetime="2026-11-29T21:16:33Z"></time>',
                       '<span itemprop="datePublished" content="2026-11-30T06:16:33+09:00"></span>',
                       '<input type="hidden" id="published-date" value="2026-11-30 06:16">',
                       '<div data-published-at="2026-11-30 06:16"></div>']:
            with self.subTest(markup=markup):
                self.assertEqual(extract(page(header=markup))['published'],'2026-11-30 06:16')

    def test_visible_input_and_modified_times_use_the_input_time(self):
        header='<div class="date-line">수정 2026-11-30 06:41 | 입력 2026-11-30 06:16</div>'
        self.assertEqual(extract(page(header=header))['published'],'2026-11-30 06:16')

    def test_modified_only_time_is_not_used_as_publication(self):
        for header in ['<div class="article-date">수정 2026-11-30 06:41</div>',
                       '<div class="article-date">수정 <time datetime="2026-11-30T06:41:00+09:00">2026-11-30 06:41</time></div>',
                       '<div class="updated"><time datetime="2026-11-30T06:41:00+09:00"></time></div>']:
            with self.subTest(header=header):
                self.assertEqual(extract(page(header=header,meta='<meta property="article:modified_time" content="2026-11-30 06:41">'))['published'],'')

    def test_related_story_metadata_cannot_replace_main_article_date(self):
        other='<section><h3>다른 기사 제목</h3><meta itemprop="datePublished" content="2026-11-29 23:50"><time datetime="2026-11-29T23:50:00+09:00"></time></section>'
        header=other+'<div class="article-date">승인 2026-11-30 06:16</div>'
        self.assertEqual(extract(page(header=header))['published'],'2026-11-30 06:16')

    def test_site_clock_footer_registration_and_body_event_are_not_dates(self):
        before='<header><h1>사이트 이름</h1><time datetime="2026-11-30T12:45:00+09:00"></time></header>'
        after='<footer><div class="date">등록 2019-06-07 09:00</div></footer>'
        body='<p class="date">지난 행사는 등록 2025-12-01 08:00 이후 시작됐다고 설명했다.</p>'
        self.assertEqual(extract(page(before=before,after=after,body_extra=body))['published'],'')

    def test_date_in_quoted_article_is_not_a_publication_date(self):
        header='<blockquote><span itemprop="datePublished" content="2025-12-01 08:00"></span></blockquote>'
        self.assertEqual(extract(page(header=header))['published'],'')

    def test_main_article_schema_keeps_priority_over_modified_and_other_story(self):
        result=extract(page(schema={'datePublished':'2026-11-30T06:16:33+09:00','dateModified':'2026-11-30T06:41:00+09:00'},
                            meta='<meta property="article:modified_time" content="2026-11-30 06:41">'))
        self.assertEqual(result['published'],'2026-11-30 06:16')

    def test_article_api_returns_the_recovered_date(self):
        content=page(meta='<meta name="opaque-date" id="ld-published" content="Mon Nov 30 06:16:33 KST 2026">')
        with patch.object(news,'public_page',return_value=(URL,content)):
            server=report_app.Server(0)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                request=Request(server.origin+'/api/article',data=json.dumps({'url':URL}).encode(),
                                headers={'Content-Type':'application/json','X-Report-Client':'dashboard'})
                with urlopen(request,timeout=10) as response:
                    self.assertEqual(json.load(response)['published'],'2026-11-30 06:16')
            finally:
                server.shutdown();server.server_close();thread.join(timeout=5)


if __name__=='__main__':unittest.main()
