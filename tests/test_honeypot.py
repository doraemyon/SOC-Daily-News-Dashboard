import sys
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit
PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT if (PROJECT/'news.py').is_file() else PROJECT/'뉴스 클리핑 대시보드'))
import honeypot as hp
import news

def listing(extra='',title='보안 점검 &amp; 업데이트',stamp='2026-11-27T09:23:00+09:00'):
    return '<ul class="article-list"><li class="article-item"><div><span class="source">새 언론사</span><time datetime="'+stamp+'"></time></div><h2 class="article-title"><a href="/blog/article/12345?from=2026-11-27&amp;to=2026-11-29">'+title+'</a></h2><p>이 요약문은 보고서 본문으로 쓰면 안 됩니다.</p></li>'+extra+'</ul><a rel="next" href="/blog/?page=2">다음</a>'

class HoneypotIntegration(unittest.TestCase):
    def test_catalog_sources_are_publishers_and_topic_duplicates_collapse(self):
        native=listing(title='대학 보안 사고').replace('새 언론사','데일리시큐')
        topic=listing(title='대학 보안 사고 - 데일리시큐').replace('새 언론사','해킹').replace('/12345','/12346')
        with patch.object(hp,'public_page',return_value=(hp.ORIGIN+'/blog/',native+topic)):
            articles=hp.Catalog().list('2026-11-27','2026-11-29')['articles']
        self.assertEqual(len(articles),1)
        self.assertEqual(articles[0]['source'],'데일리시큐')
        self.assertEqual(hp.catalog_publisher('기사 - 지디넷코리아','해킹'),('기사','지디넷코리아'))
        self.assertEqual(hp.catalog_publisher('기사','취약점'),('기사','언론사 확인 필요'))
        self.assertEqual(hp.catalog_publisher('기사','보안뉴스'),('기사','보안뉴스'))
        self.assertEqual(hp.catalog_publisher('기사 - 보안뉴스','해킹'),('기사','보안뉴스'))

    def test_zdnet_uses_canonical_publisher_for_domain_and_saved_aliases(self):
        for name in ['ZD 넷 코리아','ZDNet Korea','지디넷 코리아','지디넷코리아']:
            self.assertEqual(news.publisher_name(name=name),'지디넷코리아')
            self.assertEqual(news.publisher_name('https://zdnet.co.kr/view/?no=123',name),'지디넷코리아')
        self.assertEqual(news.publisher_name('https://other.test','새 언론사'),'새 언론사')

    def test_public_list_keeps_titles_and_canonical_detail_links_not_aggregator_summary(self):
        with patch.object(hp,'public_page',return_value=(hp.ORIGIN+'/blog/',listing())) as fetch:
            result=hp.Catalog().list('2026-11-27','2026-11-29','보안')
        self.assertEqual(result['articles'],[{'title':'보안 점검 & 업데이트','source':'새 언론사','published':'2026-11-27 09:23','url':hp.ORIGIN+'/blog/article/12345'}])
        self.assertTrue(result['hasNext'])
        query=parse_qs(urlsplit(fetch.call_args.args[0]).query)
        self.assertEqual(query['include[]'],['보안'])
        self.assertNotIn('/api/',fetch.call_args.args[0])
        self.assertIn('NewsClippingDashboard',fetch.call_args.kwargs['headers']['User-Agent'])

    def test_cache_reuses_request_and_retains_page_and_query_separation(self):
        with patch.object(hp,'public_page',return_value=(hp.ORIGIN+'/blog/',listing())) as fetch:
            catalog=hp.Catalog()
            self.assertFalse(catalog.list('2026-11-27','2026-11-29')['cached'])
            self.assertTrue(catalog.list('2026-11-27','2026-11-29')['cached'])
            catalog.list('2026-11-27','2026-11-29',page=2)
            self.assertEqual(fetch.call_count,2)

    def test_results_outside_dispatch_dates_and_duplicates_are_excluded(self):
        old=listing(stamp='2026-11-26T23:59:00+09:00')
        with patch.object(hp,'public_page',return_value=(hp.ORIGIN+'/blog/',old)):
            self.assertEqual(hp.Catalog().list('2026-11-27','2026-11-29')['articles'],[])
        content=listing()+listing()
        with patch.object(hp,'public_page',return_value=(hp.ORIGIN+'/blog/',content)):
            self.assertEqual(len(hp.Catalog().list('2026-11-27','2026-11-29')['articles']),1)

    def test_empty_public_result_is_valid_but_login_or_changed_markup_is_not(self):
        with patch.object(hp,'public_page',return_value=(hp.ORIGIN+'/blog/','<ul class="article-list"></ul>')):
            self.assertEqual(hp.Catalog().list('2026-11-27','2026-11-29')['articles'],[])
        with patch.object(hp,'public_page',return_value=(hp.ORIGIN+'/login','<h1>로그인</h1>')):
            with self.assertRaises(ValueError):hp.Catalog().list('2026-11-27','2026-11-29')
        with patch.object(hp,'public_page',return_value=(hp.ORIGIN+'/blog/','<h1>사이트 점검</h1>')):
            with self.assertRaises(ValueError):hp.Catalog().list('2026-11-27','2026-11-29')

    def test_detail_uses_explicit_original_link_and_discards_bad_schemes(self):
        detail='<a href="javascript:alert(1)">원문 보기</a><a href="https://publisher.test/article/one">원문 보기</a><p>원문이 아닌 RSS 요약</p>'
        with patch.object(hp,'public_page',return_value=(hp.ORIGIN+'/blog/article/12345',detail)):
            self.assertEqual(hp.resolve_article(hp.ORIGIN+'/?article=12345'),'https://publisher.test/article/one')

    def test_invalid_honeypot_paths_cannot_trigger_private_api_or_arbitrary_requests(self):
        for value in [hp.ORIGIN+'/api/me/session',hp.ORIGIN+'/login',hp.ORIGIN+'/blog/article/no-id', 'https://honeypot.co.kr.evil.test/blog/article/123']:
            with self.subTest(value=value),patch.object(hp,'public_page') as fetch:
                with self.assertRaises(ValueError):hp.resolve_article(value)
                fetch.assert_not_called()

    def test_article_reader_extracts_publisher_body_instead_of_honeypot_summary(self):
        original='https://publisher.test/article/one'
        expected={'title':'언론사 원문 제목','body':'실제 기사 본문입니다.','press':'원 언론사'}
        with patch.object(hp,'resolve_article',return_value=original),patch.object(news,'public_page',return_value=(original,'<article>원문</article>')) as fetch,patch.object(news,'parse_article_page',return_value=expected):
            result=news.read_article(hp.ORIGIN+'/blog/article/12345')
        fetch.assert_called_once_with(original)
        self.assertEqual(result['body'],'실제 기사 본문입니다.')
        self.assertEqual(result['discoveredVia'],'honeypot')

    def test_transient_error_and_invalid_search_report_useful_errors(self):
        with patch.object(hp,'public_page',side_effect=OSError('offline')):
            with self.assertRaisesRegex(ValueError,'잠시 후'):hp.Catalog().list('2026-11-27','2026-11-29')
        for page in [0,201,'1']:
            with self.assertRaises(ValueError):hp.Catalog().list('2026-11-27','2026-11-29',page=page)

    def test_selection_resolves_publisher_urls_before_body_fetch_and_deduplicates(self):
        rows=[{'url':hp.ORIGIN+'/blog/article/1','title':'첫 번째'}, {'url':hp.ORIGIN+'/blog/article/2','title':'두 번째'}]
        with patch.object(hp,'resolve_article',return_value='https://publisher.test/story') as resolve:
            catalog=hp.Catalog();result=catalog.resolve_many(rows)
            self.assertEqual(result['articles'],[{'url':'https://publisher.test/story','title':'첫 번째'}])
            self.assertEqual(result['errors'],[])
            catalog.resolve_many(rows)
            self.assertEqual(resolve.call_count,2)

    def test_unresolved_provider_links_are_never_returned_as_articles(self):
        rows=[{'url':hp.ORIGIN+'/blog/article/1','title':'주소 확인 실패'}, {'url':'https://publisher.test/story','title':'직접 주소'}]
        with patch.object(hp,'resolve_article',side_effect=ValueError('원문 없음')):
            result=hp.Catalog().resolve_many(rows)
        self.assertEqual(result['articles'],[{'url':'https://publisher.test/story','title':'직접 주소'}])
        self.assertEqual(len(result['errors']),1)

    def test_google_news_intermediate_is_not_mistaken_for_publisher(self):
        detail='<a href="https://news.google.com/rss/articles/encoded">원문 보기</a>'
        with patch.object(hp,'read_public') as page, patch.object(hp,'public_page',return_value=('https://news.google.com/rss/articles/encoded','<html>중계</html>')):
            page.return_value.links=[{'text':'원문 보기','attrs':{'href':'https://news.google.com/rss/articles/encoded'}}]
            with self.assertRaisesRegex(ValueError,'중계 링크'):hp.resolve_article(hp.ORIGIN+'/blog/article/1')

    def test_english_candidates_are_excluded(self):
        with patch.object(hp,'public_page',return_value=(hp.ORIGIN+'/blog/',listing(title='English security headline'))):
            result=hp.Catalog().list('2026-11-27','2026-11-29')
        self.assertEqual(result['articles'],[])

    def test_google_redirect_response_yields_publisher_url_and_decodes_escapes(self):
        url='https://news.google.com/rss/articles/encoded'
        html='<div data-n-a-id="encoded" data-n-a-ts="1234567890" data-n-a-sg="public-signature"></div>'
        response=")]}'\n\n"+json.dumps([['wrb.fr','Fbv4je',json.dumps(['garturlres','https://publisher.test/story?a=1&b=2'])],['di',1]])
        with patch.object(hp,'public_resource',return_value=(url,response.encode(),None)) as request:
            self.assertEqual(hp.google_original(url,url,html),'https://publisher.test/story?a=1&b=2')
        payload=parse_qs(request.call_args.kwargs['post_data'].decode())
        inner=json.loads(json.loads(payload['f.req'][0])[0][0][1])
        self.assertEqual(inner[2:4],['encoded',1234567890])

    def test_google_consent_or_empty_response_never_becomes_article_url(self):
        url='https://news.google.com/rss/articles/encoded'
        with patch.object(hp,'public_resource') as request:
            with self.assertRaises(ValueError):hp.google_original(url,'https://consent.google.com/','<h1>consent</h1>')
            request.assert_not_called()
        html='<div data-n-a-id="encoded" data-n-a-ts="1" data-n-a-sg="public-signature"></div>'
        response=")]}'\n\n"+json.dumps([['wrb.fr','Fbv4je',None]])
        with patch.object(hp,'public_resource',return_value=(url,response.encode(),None)):
            with self.assertRaises(ValueError):hp.google_original(url,url,html)

if __name__=='__main__':unittest.main()
