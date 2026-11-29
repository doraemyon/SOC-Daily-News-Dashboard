import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT if (PROJECT/'news.py').is_file() else PROJECT/'뉴스 클리핑 대시보드'))
import news
import publishers
import report_app

URL='https://never-listed.example/story/123'
BODY='공격자는 시스템의 취약점을 악용해 내부 자료에 접근했다. 운영자는 접근 경로를 차단하고 추가 피해 여부를 점검하고 있다. 조사팀은 분석 결과에 따라 보안 대책을 보완할 계획이라고 설명했다.'


def article(schema=None,meta='',extra=''):
    content='<meta property="og:title" content="보안 점검 결과">'+meta
    if schema is not None:
        content+='<script type="application/ld+json">'+json.dumps(schema,ensure_ascii=False)+'</script>'
    content+=extra+'<article><p>'+BODY+'</p></article>'
    return news.parse_article_page(URL,content)


class PublisherExtraction(unittest.TestCase):
    def test_unknown_domains_use_article_publisher_without_a_domain_exception(self):
        for name in ['미래신문','도시경제','Security Ledger','AI 매체','지역방송']:
            with self.subTest(name=name):
                a=article({'@type':'NewsArticle','headline':'보안 점검 결과','publisher':{'@type':'Organization','name':name}})
                self.assertEqual(a['press'],name)
                self.assertEqual(a['body'],BODY)

    def test_referenced_organization_is_resolved_even_when_after_the_article(self):
        data={'@graph':[{'@type':'NewsArticle','headline':'보안 점검 결과','publisher':{'@id':URL+'#press'}},
                        {'@type':['Organization','NewsMediaOrganization'],'@id':URL+'#press','name':'새빛신문'}]}
        self.assertEqual(article(data)['press'],'새빛신문')

    def test_cyclic_references_do_not_recurse_forever(self):
        data={'@graph':[{'@type':'NewsArticle','headline':'보안 점검 결과','publisher':{'@id':'#publisher'}},
                        {'@id':'#publisher','publisher':{'@id':'#publisher'}}]}
        self.assertEqual(article(data)['press'],'')

    def test_organization_name_wins_over_a_phonetic_alternate_name(self):
        data={'@type':'NewsArticle','headline':'보안 점검 결과','publisher':{'@type':'Organization','name':'AI 매체','alternateName':['AI Media','에이아이매체']}}
        self.assertEqual(article(data)['press'],'AI 매체')

    def test_korean_label_from_publisher_metadata_needs_no_brand_dictionary(self):
        data={'@type':'NewsArticle','headline':'보안 점검 결과','publisher':{'@type':'Organization','name':'XZ넷 코리아'}}
        with patch.dict(publishers.PUBLISHERS,{},clear=True):
            self.assertEqual(article(data,'<meta name="dd:publisher" content="엑스지넷코리아">')['press'],'엑스지넷코리아')

    def test_primary_publisher_beats_a_different_korean_platform_label(self):
        data={'@type':'NewsArticle','headline':'보안 점검 결과','publisher':{'@type':'Organization','name':'새빛일보'}}
        self.assertEqual(article(data,'<meta name="dd:publisher" content="새빛닷컴">')['press'],'새빛일보')

    def test_site_metadata_slogan_is_removed_without_changing_word_spacing(self):
        for value in ['AI 매체 - AI 전문 정보 플랫폼','AI 매체 – 새로운 시선','AI 매체 | 새로운 시선']:
            with self.subTest(value=value):
                self.assertEqual(article(meta='<meta property="og:site_name" content="'+value+'">')['press'],'AI 매체')

    def test_logo_path_is_not_a_publisher_name_and_site_name_is_used_instead(self):
        meta='<meta name="publisher-logo" content="https://cdn.example/logo.png"><meta property="og:site_name" content="미래뉴스">'
        self.assertEqual(article(meta=meta)['press'],'미래뉴스')
        self.assertEqual(article(meta='<meta name="publisher-logo" content="/image/logo.png">')['press'],'')

    def test_author_person_cannot_be_selected_as_publisher(self):
        data={'@type':'NewsArticle','headline':'보안 점검 결과','publisher':{'@type':'Person','name':'박가람'},'author':{'@type':'Person','name':'박가람'}}
        self.assertEqual(article(data,'<meta property="og:site_name" content="미래뉴스">')['press'],'미래뉴스')

    def test_person_name_copied_into_publisher_metadata_is_excluded(self):
        data={'@type':'NewsArticle','headline':'보안 점검 결과','publisher':{'name':'박가람'},'author':{'name':'박가람'}}
        self.assertEqual(article(data)['press'],'')

    def test_body_company_and_related_story_organizations_are_not_publishers(self):
        data={'@graph':[{'@type':'Organization','name':'보도 대상 기업','url':'https://company.example/'},
                        {'@type':'NewsArticle','headline':'다른 기사','url':'https://other.example/story','publisher':{'name':'다른 언론사'}},
                        {'@type':'NewsArticle','headline':'보안 점검 결과','url':URL}]}
        self.assertEqual(article(data)['press'],'')

    def test_home_linked_logo_can_supply_brand_but_sponsor_and_author_images_cannot(self):
        header='<header><a href="/"><img class="logo" src="/brand.png" alt="새벽신문 로고"></a></header>'
        sponsor='<aside><a href="https://sponsor.example/"><img src="/logo-ad.png" alt="후원 회사"></a></aside>'
        self.assertEqual(article(extra=header+sponsor)['press'],'새벽신문')
        self.assertEqual(article(extra=sponsor)['press'],'')

    def test_standard_publisher_microdata_is_used(self):
        micro='<div itemprop="publisher" itemscope itemtype="https://schema.org/Organization"><meta itemprop="name" content="우리동네신문"></div>'
        self.assertEqual(article(extra=micro)['press'],'우리동네신문')

    def test_missing_publisher_is_not_invented_from_domain_or_headline(self):
        self.assertEqual(article()['press'],'')
        self.assertEqual(article(meta='<meta property="og:site_name" content="보안 점검 결과">')['press'],'')

    def test_saved_and_manual_names_use_the_same_cleanup_without_network(self):
        data={'articles':[{'id':'a'*36,'language':'ko','url':URL,'press':'새빛일보 | 더 빠른 소식','body':BODY,'summary':BODY,'title':'보안 점검 결과','published':'2026-11-28 09:23'}]}
        with patch.object(news,'public_page') as fetch:
            self.assertEqual(report_app.clean_draft(data)['articles'][0]['press'],'새빛일보')
            fetch.assert_not_called()

    def test_topics_and_ui_labels_are_not_brands(self):
        for value in ['해킹','Zero-day','랜섬웨어 뉴스','취약점 알림','URL 복사','민영규 기자','https://cdn.example/logo.png']:
            with self.subTest(value=value):
                self.assertEqual(article(meta='<meta property="og:site_name" content="'+value+'">')['press'],'')

    def test_person_publisher_and_sidebar_microdata_are_not_publications(self):
        data={'@type':'NewsArticle','headline':'보안 점검 결과','publisher':{'@type':'Person','name':'박가람'}}
        self.assertEqual(article(data)['press'],'')
        widget='<aside role="complementary"><span itemprop="publisher"><meta itemprop="name" content="다른 기사 언론사"></span></aside>'
        self.assertEqual(article(extra=widget,meta='<meta property="og:site_name" content="새빛일보">')['press'],'새빛일보')

    def test_malformed_publisher_link_does_not_break_article_extraction(self):
        data={'@type':'NewsArticle','headline':'보안 점검 결과','publisher':{'@type':'Organization','url':'https://[','name':'새빛일보'}}
        self.assertEqual(article(data)['press'],'새빛일보')

    def test_publication_as_an_organization_author_is_allowed(self):
        data={'@type':'NewsArticle','headline':'보안 점검 결과','author':{'@type':'Organization','name':'새빛일보'},'publisher':{'@type':'Organization','name':'새빛일보'}}
        self.assertEqual(article(data)['press'],'새빛일보')


if __name__=='__main__':unittest.main()
