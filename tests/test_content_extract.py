"""Run: py -B -m unittest discover -s tests -v (no third-party packages)."""
import copy
import html
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT if (PROJECT/'news.py').is_file() else PROJECT/'뉴스 클리핑 대시보드'))
import news
import report_app as app
import calendar_kr as calendar

PARAS = [
    '기업들은 보안 점검 절차를 개선하고 서비스 접근 기록을 지속해서 분석하고 있다. 담당 부서는 발견한 문제를 확인한 뒤 필요한 조치를 진행했다.',
    '연구진은 이용자가 업데이트를 적용하고 계정 설정을 확인할 것을 권고했다. 분석 결과와 관련 자료는 공식 보고서에서 확인할 수 있다.',
    '추가 조사는 계속 진행되고 있으며 확인되지 않은 내용은 결과에서 구분해 표시한다. 관련 부서는 변경 사항을 검토한 뒤 후속 안내를 제공할 예정이다.',
]
SOURCE='https://unseen-publication.test/story/one'
PHOTO='https://media.unseen.test/content/illustration.jpg'
PORTRAIT='https://media.unseen.test/opaque/938475.jpg'

def page(seed=0, photos=True, extra='', structured=None):
    rng=random.Random(seed)
    opaque='x'+str(rng.randrange(10**8))
    body=''.join('<p>'+p+'</p>' for p in PARAS)
    if photos:
        body='<figure><img src="'+PHOTO+'"><figcaption>보안 점검 절차</figcaption></figure>'+body
    schema={'@context':'https://schema.org','@type':'NewsArticle','headline':'보안 점검 절차 개선',
            'mainEntityOfPage':SOURCE,'publisher':{'name':'새로운 언론사'},
            'datePublished':'2026-11-19T09:23:00+09:00','author':{'@type':'Person','name':'박가람','image':PORTRAIT}}
    if structured: schema.update(structured)
    return '<html><head><meta property="og:title" content="보안 점검 절차 개선"><script type="application/ld+json">'+json.dumps(schema,ensure_ascii=False)+'</script></head><body>'+\
        '<div role="navigation">'+''.join('<a href="/nav">탐색 메뉴 '+str(i)+'</a>' for i in range(30))+'</div>'+\
        '<main><article id="'+opaque+'"><div itemprop="author"><figure><img src="'+PORTRAIT+'"></figure>박가람 기자</div>'+\
        '<div id="'+opaque+'b">'+body+extra+'</div>'+\
        '<div role="complementary"><p>이 문장은 광고 영역의 설명이므로 기사에 포함되면 안 됩니다. 내용이 길어도 본문으로 선택하지 않아야 합니다.</p></div>'+\
        '<div role="toolbar"><span>URL 복사</span><span>공유하기</span></div>'+\
        '</article></main><div role="contentinfo">footer@example.test</div></body></html>'

def parsed(seed=0,photos=True,extra='',structured=None):
    return news.parse_article_page(SOURCE,page(seed,photos,extra,structured))

def item(article=None):
    return {**(article or parsed(photos=False)), 'id':str(uuid4()), 'language':'ko', 'url':SOURCE}

class StructuralExtraction(unittest.TestCase):
    def test_jsonld_headline_entities_are_decoded(self):
        result=parsed(structured={'headline':'보안 &#039;점검&#039; &amp; 업데이트'})
        self.assertEqual(result['title'],"보안 '점검' & 업데이트")
    def test_long_main_headline_is_not_repeated_as_body_prose(self):
        content=page(photos=False).replace('<p>'+PARAS[0],'<h1>'+PARAS[2]+'</h1><p>'+PARAS[0])
        result=news.parse_article_page(SOURCE,content)
        self.assertEqual(result['body'],'\n\n'.join(PARAS))

    def test_structured_body_disagreement_is_not_silently_accepted(self):
        extra='<p>이 문단은 표준 기사 본문에는 없는 별도 내용이며 원문 대조를 요구해야 합니다. 서로 다른 정보가 추가된 경우입니다.</p>'
        result=parsed(extra=extra,structured={'articleBody':'\n\n'.join(PARAS)})
        self.assertTrue(any('서로 다른' in warning for warning in news.content_issues(result)))

    def test_invalid_metadata_types_do_not_crash_or_invent_values(self):
        result=parsed(structured={'datePublished':{'bad':'value'},'publisher':{'name':['bad']},'articleBody':17})
        self.assertEqual(result['published'],'')
        self.assertEqual(result['press'],'')
        self.assertEqual(result['body'],'\n\n'.join(PARAS))

    def test_text_and_br_layout_preserves_all_paragraphs(self):
        content='<meta property="og:title" content="낯선 구조"><div>'+('<br><br>'.join(PARAS))+'</div>'
        self.assertEqual(news.parse_article_page(SOURCE,content)['body'],'\n\n'.join(PARAS))

    def test_br_text_mixed_with_picture_does_not_drop_prose(self):
        content='<meta property="og:title" content="낯선 구조"><article>'+PARAS[0]+'<br><center><img src="'+PHOTO+'" alt="보안 점검" width="600" height="400"></center>'+PARAS[1]+'<br>'+PARAS[2]+'</article>'
        result=news.parse_article_page(SOURCE,content)
        self.assertEqual(result['body'],'\n\n'.join(PARAS))
        self.assertEqual([i['url'] for i in result['images']],[PHOTO])

    def test_author_name_metadata_excludes_opaque_headshot(self):
        content=page(photos=False,structured={'author':{'@type':'Person','name':'박가람'}})
        content=content.replace('<p>'+PARAS[0],'<figure><img src="'+PORTRAIT+'" alt="박가람"></figure><p>'+PARAS[0])
        self.assertEqual(news.parse_article_page(SOURCE,content)['images'],[])

    def test_structured_body_disagreement_requires_review(self):
        result=parsed(extra='<p>다른 문단이 이 기사에 추가되어 있습니다. 표준 본문에는 없는 문장이므로 원문 확인이 필요합니다.</p>',structured={'articleBody':'\n\n'.join(PARAS)})
        self.assertTrue(any('서로 다른' in warning for warning in result['extraction']['warnings']))

    def test_invalid_structured_field_types_use_visible_metadata(self):
        result=parsed(structured={'headline':None,'articleBody':123,'publisher':{'name':[]}})
        self.assertEqual(result['title'],'보안 점검 절차 개선')
        self.assertEqual(result['body'],'\n\n'.join(PARAS))

    def test_unknown_paid_widget_is_removed_with_its_unlinked_text(self):
        target='https://commercial.test/offer?utm_medium=paid_display'
        ad='<div id="random-promotion-structure"><a href="'+target+'">Headline</a><p>이 문장은 광고 상품의 상세 설명이며 기사 본문과 구분해야 하는 긴 문장입니다. 이 문장도 제외합니다.</p><a href="'+target+'">Start free trial</a></div>'
        self.assertEqual(parsed(extra=ad)['body'],'\n\n'.join(PARAS))

    def test_link_rich_citation_paragraph_is_not_a_related_list(self):
        prose='The <a href="/one">research findings and detailed technical analysis</a> describe an attack, while <a href="/two">another independent research team</a> confirms the evidence and explains how administrators should protect affected systems.'
        result=parsed(extra='<p>'+prose+'</p>')
        self.assertIn('confirms the evidence',result['body'])

    def test_picture_only_paragraph_between_prose_is_kept(self):
        image='https://media.unseen.test/content/second.jpg'
        content=page(photos=False).replace('<p>'+PARAS[1],'<p><img src="'+image+'" alt="보안 점검" width="750" height="600"></p><p>'+PARAS[1])
        self.assertIn(image,[p['url'] for p in news.parse_article_page(SOURCE,content)['images']])

    def test_unseen_opaque_ids_do_not_change_extraction(self):
        for seed in range(40):
            with self.subTest(seed=seed):
                result=parsed(seed)
                self.assertEqual(result['body'],'\n\n'.join(PARAS))
                self.assertEqual([p['url'] for p in result['images']],[PHOTO])
                self.assertFalse(result['extraction']['warnings'])
                self.assertFalse(news.content_issues(result))

    def test_classless_paragraph_density(self):
        content='<meta property="og:title" content="제목"><div>'+''.join('<p>'+p+'</p>' for p in PARAS)+'</div>'
        self.assertEqual(news.parse_article_page(SOURCE,content)['body'],'\n\n'.join(PARAS))

    def test_roles_hidden_and_link_lists_are_not_prose(self):
        extra='<div style="display:none"><p>'+('숨겨진 문장입니다. '*30)+'</p></div>'
        extra+='<div role="dialog"><p>'+PARAS[0]+'DIALOG</p></div>'
        extra+='<div><p>'+''.join('<a href="/other">다른 기사 제목 '+str(i)+'</a>' for i in range(20))+'</p></div>'
        self.assertEqual(parsed(extra=extra)['body'],'\n\n'.join(PARAS))

    def test_meaningful_ui_words_are_preserved_in_prose(self):
        text='연구진은 URL 복사 기능과 구독 화면에서 발생한 문제를 설명했다. 공유하기 기능은 이번 점검의 대상이었다.'
        result=parsed(extra='<p>'+text+'</p>')
        self.assertIn(text,result['body'])

    def test_related_box_does_not_truncate_following_body(self):
        content=page(photos=False).replace('<p>'+PARAS[1],'<div role="complementary">관련 기사<a href="/other">다른 기사</a></div><p>'+PARAS[1])
        self.assertEqual(news.parse_article_page(SOURCE,content)['body'],'\n\n'.join(PARAS))
        self.assertIn(PARAS[2],news.clean_article_body(PARAS[0]+'\n관련 기사\n'+PARAS[2]))

    def test_headings_and_short_paragraphs_within_body(self):
        content=page(photos=False).replace('<p>'+PARAS[1],'<h2>추가 점검</h2><p>조사가 끝났다.</p><p>'+PARAS[1])
        body=news.parse_article_page(SOURCE,content)['body']
        self.assertIn('추가 점검',body)
        self.assertIn('조사가 끝났다.',body)

    def test_no_subtitle_in_summary(self):
        content=page(photos=False).replace('<p>'+PARAS[0],'<h2>본문 앞에 배치한 기사 부제입니다. '+PARAS[0]+'</h2><p>'+PARAS[0])
        result=news.parse_article_page(SOURCE,content)
        self.assertEqual(result['summary'],news.article_summary(PARAS[0]))

    def test_author_image_metadata_beats_opaque_filename_and_figure(self):
        result=parsed(extra='<figure><img src="'+PORTRAIT+'"><figcaption>작성자</figcaption></figure>')
        self.assertNotIn(PORTRAIT,[p['url'] for p in result['images']])

    def test_figure_logo_or_person_subject_is_still_article_photo(self):
        url='https://media.unseen.test/news/new-logo-security-profile.jpg'
        result=parsed(extra='<figure><img src="'+url+'"><figcaption>보안 점검 서비스의 새 로고</figcaption></figure>')
        self.assertIn(url,[p['url'] for p in result['images']])

    def test_unjustified_picture_is_omitted_with_warning(self):
        content=page(photos=False).replace('<p>'+PARAS[0],'<img src="https://media.unseen.test/unknown.jpg"><p>'+PARAS[0])
        result=news.parse_article_page(SOURCE,content)
        self.assertFalse(result['images'])
        self.assertTrue(result['extraction']['warnings'])

    def test_og_image_does_not_pull_picture_from_outside_article(self):
        content=page(photos=False).replace('<head>','<head><meta property="og:image" content="'+PORTRAIT+'">')
        result=news.parse_article_page(SOURCE,content)
        self.assertEqual(result['images'],[])

    def test_description_and_navigation_never_become_full_article(self):
        content='<meta property="og:title" content="뉴스"><meta property="og:description" content="'+PARAS[0]+'"><nav>'+PARAS[1]+'</nav>'
        with self.assertRaises(ValueError): news.parse_article_page(SOURCE,content)

    def test_structured_only_body_requires_review(self):
        content='<meta property="og:title" content="뉴스"><script type="application/ld+json">'+json.dumps({'@type':'NewsArticle','headline':'뉴스','articleBody':'\n\n'.join(PARAS)})+'</script>'
        result=news.parse_article_page(SOURCE,content)
        self.assertEqual(result['body'],'\n\n'.join(PARAS))
        self.assertTrue(news.content_issues(result))

    def test_matching_main_schema_wins_over_first_related_schema(self):
        wrong={'@type':'NewsArticle','headline':'전혀 다른 기사','url':'https://other.test/unrelated'}
        content=page().replace('<head>','<head><script type="application/ld+json">'+json.dumps(wrong)+'</script>')
        self.assertEqual(news.parse_article_page(SOURCE,content)['title'],'보안 점검 절차 개선')

    def test_different_articles_with_equal_candidates_require_review(self):
        content='<meta property="og:title" content="기사"><main><article>'+''.join('<p>'+p+'</p>' for p in PARAS)+'</article><article>'+''.join('<p>'+p.replace('부서','기관')+'</p>' for p in PARAS)+'</article></main>'
        result=news.parse_article_page(SOURCE,content)
        self.assertTrue(any('후보' in p for p in result['extraction']['warnings']))

    def test_byline_rule_is_not_tied_to_publisher(self):
        for publisher in ['처음보는언론','미래산업신문','낯선일보']:
            self.assertEqual(news.clean_article_body('(서울='+publisher+') 박가람 기자 = '+PARAS[0]),PARAS[0])

    def test_contact_email_matches_source_without_publisher_list(self):
        body=PARAS[0]+'\nwriter@unseen-publication.test'
        self.assertEqual(news.clean_article_body(body,SOURCE),PARAS[0])
        self.assertIn('attacker@evil.test',news.clean_article_body(PARAS[0]+'\nattacker@evil.test',SOURCE))

    def test_generic_leading_and_trailing_reporter_credits(self):
        for publisher in ['낯선일보','새로운 언론사','미래산업뉴스']:
            for prefix in [f'{publisher}의 박가람 기자 = ',f'[{publisher} 박가람 기자] ',f'(서울={publisher}) 박가람 기자 = ']:
                for footer in [f'{publisher} 박가람 기자',f'{publisher}의 박가람 기자입니다.',
                               f'지금까지 부산에서 {publisher} 박가람이었습니다.',
                               '박가람 기자 (writer@unseen-publication.test)','기자명: 박가람 기자']:
                    with self.subTest(prefix=prefix,footer=footer):
                        body=prefix+'\n\n'.join(PARAS)+'\n\n'+footer
                        self.assertEqual(news.clean_article_body(body,SOURCE,publisher),'\n\n'.join(PARAS))
                        self.assertEqual(news.article_summary(news.clean_article_body(body,SOURCE,publisher)),news.article_summary(PARAS[0]))

    def test_actual_journalist_mentions_and_quoted_speech_are_kept(self):
        quotes=['낯선일보 박가람 기자가 분석 결과를 공개했다.',
                '박가람 기자는 “보안 점검이 필요하다”고 밝혔다.',
                '새로운뉴스의 기자가 현장에서 피해 사실을 확인했다고 전했다.']
        self.assertEqual(news.clean_article_body('\n\n'.join(quotes),SOURCE,'낯선일보'),'\n\n'.join(quotes))

    def test_explicitly_unrelated_photo_is_removed_even_when_declared_main_image(self):
        content=page(structured={'image':PHOTO}).replace('보안 점검 절차</figcaption>',
                 '보안 점검 현장. 기사 내용과 직접 관련이 없는 자료사진.</figcaption>')
        self.assertEqual(news.parse_article_page(SOURCE,content)['images'],[])

    def test_unrelated_caption_and_generic_company_photo_are_not_topic_evidence(self):
        for caption in ['봄꽃 축제 풍경','해변에서 열린 음악 공연','회사 전경 자료사진']:
            content=page(structured={'image':PHOTO}).replace('보안 점검 절차</figcaption>',caption+'</figcaption>')
            self.assertEqual(news.parse_article_page(SOURCE,content)['images'],[],caption)

    def test_picture_location_alone_is_not_enough(self):
        content=page(photos=False).replace('<p>'+PARAS[1],'<p><img src="'+PHOTO+'"></p><p>'+PARAS[1])
        self.assertEqual(news.parse_article_page(SOURCE,content)['images'],[])

    def test_explicit_article_image_without_descriptive_caption_is_allowed(self):
        content=page(structured={'image':PHOTO}).replace('<figcaption>보안 점검 절차</figcaption>','')
        self.assertEqual([i['url'] for i in news.parse_article_page(SOURCE,content)['images']],[PHOTO])

    def test_modified_body_or_picture_invalidates_extraction_check(self):
        result=parsed()
        self.assertFalse(news.content_issues(result))
        edited_summary=copy.deepcopy(result)
        edited_summary['summary']='수정한 요약입니다.'
        self.assertTrue(news.content_issues(edited_summary))
        result['body']+='\n\n수정한 문장입니다.'
        self.assertTrue(news.content_issues(result))
        result=parsed()
        result['images'][0]['url']='https://media.unseen.test/changed.jpg'
        self.assertTrue(news.content_issues(result))


class OutputValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder=tempfile.TemporaryDirectory()
        cls.data_patch=patch.object(calendar,'DATA',Path(cls.folder.name))
        cls.data_patch.start()
        cls.server=app.Server(0)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close()
        cls.data_patch.stop(); cls.folder.cleanup()

    def call(self,path,data,status=200):
        request=Request(self.server.origin+'/api/'+path,data=json.dumps(data,ensure_ascii=False).encode(),
                        headers={'X-Report-Client':'dashboard','Content-Type':'application/json'})
        try:
            with urlopen(request,timeout=15) as response:
                self.assertEqual(response.status,status)
                return json.load(response)
        except HTTPError as exc:
            self.assertEqual(exc.code,status,exc.read().decode() if exc.code!=status else '')
            return json.load(exc)

    def payload(self,article=None):
        return {'anchor':'2026-11-19','dispatch':'2026-11-20','scope':'ko','selected':None,'articles':[item(article)]}

    def test_clean_current_extraction_needs_no_extra_content_override(self):
        data=self.payload()
        check=self.call('review',data)
        self.assertNotIn('contentIssues',check)
        with patch.object(app,'build_docx',return_value=b'document'):
            result=self.call('export',{**data,'receipt':check['receipt'],'confirmed':True})
        self.assertEqual(result['files'],['ko'])

    def test_legacy_and_edited_articles_generate_without_extra_confirmation(self):
        for change in ['legacy','edited']:
            data=self.payload()
            if change=='legacy': data['articles'][0].pop('extraction')
            else: data['articles'][0]['body']+='\n\n사용자가 추가한 문장입니다.'
            check=self.call('review',data)
            self.assertNotIn('contentIssues',check)
            approved={**data,'receipt':check['receipt'],'confirmed':True}
            for route in ['export','word-text']:
                with patch.object(app,'build_docx',return_value=b'document'),patch.object(app,'notepad_word_text',return_value=('<xml/>',True)):
                    self.call(route,approved)

    def test_stale_receipt_cannot_be_approved(self):
        data=self.payload(); check=self.call('review',data)
        data['articles'][0]['body']+='\n\n다시 수정한 내용입니다.'
        self.call('export',{**data,'receipt':check['receipt'],'confirmed':True},400)

    def test_ioc_warning_can_be_acknowledged_without_content_confirmation(self):
        data=self.payload(); data['articles'][0]['body']+='\n\n의심 지표 192.0.2.44가 있습니다.'
        check=self.call('review',data)
        self.assertTrue(check['indicators']); self.assertNotIn('contentIssues',check)
        approved={**data,'receipt':check['receipt'],'confirmed':True}
        self.call('export',approved,400)
        with patch.object(app,'build_docx',return_value=b'document'):
            self.call('export',{**approved,'indicatorsConfirmed':True})

    def test_cve_in_body_does_not_require_an_ioc_override_and_remains_in_both_outputs(self):
        data=self.payload()
        data['articles'][0]['body']+='\n\n보안 취약점 CVE-2026-46300에 대한 설명입니다.'
        check=self.call('review',data)
        self.assertEqual(check['indicators'],[])
        approved={**data,'receipt':check['receipt'],'confirmed':True}
        for route in ['export','word-text']:
            with patch.object(app,'build_docx',return_value=b'document') as build,patch.object(app,'notepad_word_text',return_value=('<xml/>',True)):
                self.call(route,approved)
                self.assertIn('CVE-2026-46300',build.call_args.args[0][0]['body'])

    def test_input_checks_remain_in_place(self):
        data=self.payload(); data['articles'][0]['title']=''
        check=self.call('review',data)
        self.call('export',{**data,'receipt':check['receipt'],'confirmed':True},400)

    def test_old_photos_are_automatically_rechecked_and_only_related_ones_export(self):
        data=self.payload(parsed()); data['articles'][0].pop('extraction')
        data['includeImages']=True
        data['articles'][0]['images'].append({'url':PORTRAIT,'caption':'작성자'})
        self.server.photo_checks.clear()
        check=self.call('review',data)
        with patch.object(app,'read_article',return_value={'images':[{'url':PHOTO,'caption':'보안 점검 절차'}]}) as fetch, \
             patch.object(app,'cached_article_image',return_value={'data':b'image'}) as picture, \
             patch.object(app,'build_docx',return_value=b'document') as build:
            self.call('export',{**data,'receipt':check['receipt'],'confirmed':True})
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(picture.call_count,1)
            self.assertEqual([i['url'] for i in build.call_args.args[0][0]['images']],[PHOTO])

    def test_old_photo_recheck_failure_omits_photo_and_still_generates(self):
        data=self.payload(parsed()); data['articles'][0].pop('extraction')
        data['includeImages']=True
        self.server.photo_checks.clear()
        check=self.call('review',data)
        with patch.object(app,'read_article',return_value={'error':'접속 실패'}), \
             patch.object(app,'cached_article_image') as picture, \
             patch.object(app,'build_docx',return_value=b'document') as build:
            self.call('export',{**data,'receipt':check['receipt'],'confirmed':True})
            picture.assert_not_called()
            self.assertEqual(build.call_args.args[0][0]['images'],[])

    def test_default_photo_exclusion_skips_network_and_preserves_draft_for_both_outputs(self):
        for route in ['export','word-text']:
            data=self.payload(parsed())
            data['articles'][0]['images'][0]['caption']='의심 지표 192.0.2.44'
            check=self.call('review',data)
            self.assertEqual(check['indicators'],[])
            with patch.object(app,'read_article') as fetch, patch.object(app,'cached_article_image') as picture, \
                 patch.object(app,'build_docx',return_value=b'document') as build, \
                 patch.object(app,'notepad_word_text',return_value=('<xml/>',True)):
                self.call(route,{**data,'receipt':check['receipt'],'confirmed':True})
                fetch.assert_not_called(); picture.assert_not_called()
                self.assertEqual(build.call_args.args[0][0]['_pictures'] if route=='word-text' else build.call_args.args[0][0].get('_pictures',[]),[])
            if route=='export':
                saved=calendar.read_data('draft-2026-11-20.json',{})
                self.assertEqual(saved['articles'][0]['images'],data['articles'][0]['images'])

    def test_photo_option_is_bound_to_review_and_caption_ioc_only_when_included(self):
        data=self.payload(parsed()); data['articles'][0]['images'][0]['caption']='의심 지표 192.0.2.44'
        without=self.call('review',data)
        data['includeImages']=True
        with_photos=self.call('review',data)
        self.assertTrue(with_photos['indicators'])
        self.call('export',{**data,'receipt':without['receipt'],'confirmed':True,'indicatorsConfirmed':True},400)

    def test_legacy_english_is_excluded_and_backed_up_before_save(self):
        data=self.payload();english=item()
        english['language']='en';english['title']='Old English article'
        data['articles'].append(english)
        calendar.save_data('draft-2026-11-20.json',{'articles':data['articles'],'selected':english['id']})
        review=self.call('review',data)
        self.assertEqual(review['count'],1)
        saved=self.call('draft',data)['draft']
        self.assertEqual(len(saved['articles']),1)
        backups=list((calendar.DATA/'backups').glob('before-korean-only-2026-11-20-*.json'))
        self.assertTrue(any(english['id'] in path.read_text(encoding='utf-8') for path in backups))
        data['scope']='en'
        self.call('review',data,400)

    def test_legacy_honeypot_url_uses_known_original(self):
        data=self.payload()
        data['articles'][0]['url']='https://honeypot.co.kr/blog/article/12345'
        data['articles'][0]['resolved']=SOURCE
        cleaned=app.clean_draft(data)
        self.assertEqual(cleaned['articles'][0]['url'],SOURCE)

    def test_unresolved_legacy_honeypot_is_not_a_report_article_url(self):
        data=self.payload();a=data['articles'][0]
        a['url']=a['resolved']='https://honeypot.co.kr/blog/article/12345'
        cleaned=app.clean_draft(data)['articles'][0]
        self.assertEqual(cleaned['url'],'')
        self.assertEqual(cleaned['discoveryUrl'],a['url'])

    def test_resolution_keeps_original_address_even_when_body_fetch_fails(self):
        with patch.object(app.Catalog,'resolve',return_value=SOURCE),patch.object(app,'read_article',return_value={'error':'본문 수집 실패'}):
            resolved=self.call('honeypot/resolve',{'articles':[{'url':'https://honeypot.co.kr/blog/article/12345','title':'기사'}]})
            self.assertEqual(resolved['articles'][0]['url'],SOURCE)
            result=self.call('article',{'url':resolved['articles'][0]['url']})
            self.assertIn('error',result)
        data=self.payload();data['articles'][0]['url']=SOURCE
        data['articles'][0]['body']=''
        saved=self.call('draft',data)['draft']['articles'][0]
        self.assertEqual(saved['url'],SOURCE)


if __name__=='__main__': unittest.main()
