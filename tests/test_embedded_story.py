import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from news import parse_article_page, embedded_story

URL='https://example.org/security/story/'
FIRST='보안 담당자는 서비스의 계정 관리 현황을 점검하고 접근 권한을 검토했다. 정기적인 권한 확인을 통해 사용하지 않는 계정을 정리하고 관리 절차를 개선했다.'

class EmbeddedStory(unittest.TestCase):
    def page(self, **changes):
        story={'type':'story','canonical_url':'/security/story/','content_restrictions':{'content_code':'0'},
               'content_elements':[{'type':'text','content':FIRST},{'type':'text','content':'관리자는 운영 기록을 확인하고 부서별 점검 항목을 공유했다. 다음 점검에서도 같은 절차를 적용할 계획이라고 설명했다.'}],
               'related_content':{'content_elements':[{'type':'text','content':'추천 기사 본문'}]}}
        story.update(changes)
        return '<meta property="og:title" content="보안 점검 안내"><meta property="og:site_name" content="예시 뉴스"><meta property="article:published_time" content="2026-11-29T09:30:00+09:00"><script>Fusion.globalContent='+json.dumps(story,ensure_ascii=False)+';Fusion.contentCache={};</script>'

    def test_public_story_without_rendered_paragraphs_is_extracted(self):
        article=parse_article_page(URL,self.page())
        self.assertIn(FIRST,article['body'])
        self.assertIn('\n\n',article['body'])
        self.assertNotIn('추천 기사',article['body'])
        self.assertEqual(article['extraction']['method'],'embedded')
        self.assertEqual(article['published'],'2026-11-29 09:30')

    def test_other_article_and_restricted_content_are_not_used(self):
        for changes in [{'canonical_url':'/other/'},{'type':'feed'},{'content_restrictions':{'content_code':'1'}},{'subscriber_only':True}]:
            with self.subTest(changes=changes):
                self.assertEqual(embedded_story(self.page(**changes),URL),'')

    def test_javascript_expression_is_never_executed(self):
        self.assertEqual(embedded_story('<script>Fusion.globalContent=runSomething()</script>',URL),'')


if __name__=='__main__':unittest.main()
