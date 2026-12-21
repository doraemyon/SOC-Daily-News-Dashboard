"""Regression checks for shared article templates without publisher-specific rules."""
import unittest
from unittest.mock import patch

import news

URL = "https://example.test/news/articleView.html?idxno=52"
AMP = "https://example.test/news/articleViewAmp.html?idxno=52"
TITLE = "공급망 보안 점검"
PRESS = "가상의언론사"
TIME = "2026-12-21 17:51"
LEAD = "보안팀은 정기 점검을 마치고 계정 관리 절차를 개선했다. 변경 내용은 협력사와 공유할 예정이다."
TAIL = "담당자는 점검 결과를 바탕으로 후속 조치를 진행한다고 밝혔다. 조치 내용은 다음 회의에서 검토한다."
WIDGET = "공유 기능 설명입니다. 이 문단은 기사 본문에 포함되지 않아야 합니다."


def page(body, *, amp=False, stamp=TIME, title=TITLE, canonical=URL):
    root = "<html amp>" if amp else "<html>"
    return (
        f'{root}<head><meta property="og:title" content="{title}">'
        f'<meta property="og:site_name" content="{PRESS}">'
        f'<meta property="article:published_time" content="{stamp}">'
        f'<link rel="canonical" href="{canonical}"></head><body>{body}</body></html>'
    )


class ArticleLayout(unittest.TestCase):
    def test_sharing_anchor_keeps_article_but_not_sharing_controls(self):
        markup = (
            f'<div id="snsAnchor"><div class="share-panel"><p>{WIDGET}</p></div>'
            f'<article itemprop="articleBody"><p>[{PRESS}] {LEAD}</p>'
            f'<div class="social-share"><p>{WIDGET}</p></div><p>{TAIL}</p></article></div>'
        )
        result = news.parse_article_page(URL, page(markup))
        self.assertEqual(result["body"], f"{LEAD}\n\n{TAIL}")
        self.assertEqual(result["press"], PRESS)
        self.assertEqual(result["published"], TIME)
        self.assertEqual(result["summary"], news.article_summary(LEAD))

    def test_hidden_article_markup_cannot_enable_a_share_widget(self):
        markup = (
            f'<div class="share-panel"><article hidden itemprop="articleBody"><p>{LEAD}</p>'
            f'<p>{TAIL}</p></article><p>{WIDGET}</p></div>'
        )
        with self.assertRaises(ValueError):
            news.parse_article_page(URL, page(markup))

    def test_date_only_amp_uses_canonical_article_time(self):
        markup = f'<article itemprop="articleBody"><p>{LEAD}</p><p>{TAIL}</p></article>'
        with patch.object(news, "public_page", side_effect=[
            (AMP, page(markup, amp=True, stamp="2026-12-21")), (URL, page(markup)),
        ]) as fetch:
            result = news.read_article(AMP)
        self.assertEqual(result["published"], TIME)
        self.assertEqual(result["body"], f"{LEAD}\n\n{TAIL}")
        self.assertEqual(fetch.call_count, 2)

    def test_amp_does_not_borrow_date_from_another_article(self):
        markup = f'<article><p>{LEAD}</p><p>{TAIL}</p></article>'
        with patch.object(news, "public_page", side_effect=[
            (AMP, page(markup, amp=True, stamp="")), (URL, page(markup, title="다른 기사")),
        ]):
            self.assertEqual(news.read_article(AMP)["published"], "")

    def test_amp_does_not_fetch_external_canonical(self):
        markup = f'<article><p>{LEAD}</p><p>{TAIL}</p></article>'
        content = page(markup, amp=True, stamp="", canonical="https://other.test/story")
        with patch.object(news, "public_page", return_value=(AMP, content)) as fetch:
            self.assertEqual(news.read_article(AMP)["published"], "")
        fetch.assert_called_once_with(AMP)
