"""Publisher-independent article extraction. Python standard library only."""
import json
import re
from collections import defaultdict
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

VERSION = 5
VOID = set('area base br col embed hr img input link meta param source track wbr'.split())
BLOCK = set('p div section article main li blockquote pre td h1 h2 h3 h4 figure figcaption center'.split())
RECORD = set('p li blockquote pre td h1 h2 h3 h4'.split())
SKIP = set('script style nav aside header footer noscript form button select input svg canvas template iframe object'.split())
ROLES = set('navigation complementary contentinfo banner menu menubar toolbar button dialog search'.split())
NOISE = set('related recommended recommend ranking advertisement advert advertising ads '
            'byline author reporter writer newsletter subscribe subscription copyright tooltip toolbar '
            'comments comment sponsored promotion promo navigation menu'.split())
SHARE_MARKERS = {'share', 'social', 'sns'}
UI = re.compile(r'^(?:URL\s*(?:복사|이\s*복사되었습니다[.!]?)|링크\s*복사|공유하기|'
                r'기사\s*공유|본문\s*글자\s*크기\s*조정|글자\s*크기\s*조정|'
                r'구독|구독중|닫기|제보|인쇄|프린트|Share|Copy (?:URL|link)|Subscribe|'
                r'Related (?:articles|stories)|Recommended|Read more|Advertisement)$', re.I)
BYLINE = re.compile(r'^(?:By\s+(?:[A-Z][\w’\'-]+\s*){1,5}|[가-힣]{2,6}\s*(?:선임\s*)?(?:기자|특파원))$', re.UNICODE)
EMAIL = re.compile(r'[\w.+-]+@[\w.-]+\.[a-z]{2,}', re.I)
UNRELATED_PHOTO = re.compile(r'기사\s*(?:내용)?\s*(?:와|과)\s*(?:(?:직접|아무런)\s*)?(?:관련(?:이)?\s*없|무관)|'
                             r'기사와\s*관련이\s*없는|unrelated\s+(?:image|photo|to)|not\s+related\s+to|'
                             r'기자\s*(?:프로필|사진)|author\s*(?:photo|profile)|advertisement|광고\s*(?:사진|이미지)',re.I)
PHOTO_WORDS = set('image photo photograph picture illustration figure source credit copyright file stock '
                  'news press reporter logo icon banner thumbnail jpg jpeg png webp gif http https www '
                  'the this that these those with from for and are was were has have not its into about '
                  '사진 이미지 자료 자료사진 출처 제공 기자 기사 관련 내용 설명 그림 확대 전경 모습 공고문 홈페이지 캡처 '
                  '기업 회사 오늘 지난 이번 당시 화면 장면 가운데 해당 것으로 것으로는 모습이다 관계자 현장'.split())


def topical_photo(caption, article_text, url='', publisher='', claimed=False):
    """Keep only photographs with text relevance or explicit article-image evidence."""
    if UNRELATED_PHOTO.search(caption):
        return False
    caption = re.sub(r'\[(?:[^\]]*(?:출처|제공|사진|캡처|Source|Credit)[^\]]*)\]', ' ', caption, flags=re.I)
    if publisher:
        caption = caption.replace(publisher,' ')
        article_text = article_text.replace(publisher,' ')
    def words(value):
        for stop in sorted((word for word in PHOTO_WORDS if re.search('[가-힣]',word)),key=len,reverse=True):
            value=value.replace(stop,' ')
        found=re.findall(r'[가-힣]{2,}|[A-Za-z]{3,}',value.lower())
        return [word for word in found if word not in PHOTO_WORDS and not re.fullmatch(r'[a-f0-9]{6,}',word)]
    def related(values):
        body=article_text.lower()
        for word in values:
            if re.search('[가-힣]',word):
                stem=re.sub(r'(?:에서는|으로부터|이라는|에서|으로|이다|에는|와의|과의|을|를|은|는|이|가|의|에|와|과)$','',word)
                if len(stem)>=2 and stem in body:
                    return True
            elif re.search(r'\b'+re.escape(word[:7])+r'[a-z]*\b',body):
                return True
        return False
    descriptive=words(caption)
    if descriptive:
        return related(descriptive)
    filename=words(urlsplit(url).path.rsplit('/',1)[-1])
    if filename:
        return related(filename)
    if caption.strip():
        return False
    return bool(claimed)


def normalized(value):
    return re.sub(r'\s+', ' ', value).strip()


def tokens(value):
    value = re.sub(r'([a-z])([A-Z])', r'\1 \2', value)
    return set(re.findall(r'[a-z]+', value.lower()))


def image_key(value, base=''):
    p = urlsplit(urljoin(base, value))
    return urlunsplit((p.scheme, p.netloc, p.path, p.query, ''))


def person_image(value):
    path = urlsplit(value).path.lower()
    return bool(re.search(r'/(?:avatars?|profiles?|reporters?|authors?|writers?|staff)/|'
                          r'(?:^|[/_-])(?:avatar|default-user|profile-pic)(?:[._/-]|$)', path))


class Node:
    __slots__ = ('tag', 'attrs', 'parent', 'children', 'order', 'blocked', 'text', 'links')

    def __init__(self, tag, attrs, parent, order, blocked=False):
        self.tag, self.attrs, self.parent, self.order = tag, attrs, parent, order
        self.children = []
        self.blocked = blocked
        self.text = ''
        self.links = 0


class Text(str):
    def __new__(cls, value, order):
        instance = super().__new__(cls,value)
        instance.order = order
        return instance


def ancestors(node):
    while node is not None:
        yield node
        node = node.parent


def within(node, root):
    return any(parent is root for parent in ancestors(node))


def sentences(text, links=0):
    density = links / max(1, len(text))
    if len(text) < 30 or density > .8 or (density > .45 and len(text)-links < 25) or UI.fullmatch(text) or BYLINE.fullmatch(text) or EMAIL.fullmatch(text):
        return 0
    stops = len(re.findall(r'[。.!?](?:\s|$)|[다요]\.(?:\s|$)', text))
    return (1 + min(4, len(text) / 90) + min(3, stops)) if stops or len(text) >= 100 else 0


class ContentDocument(HTMLParser):
    def __init__(self, source_url=''):
        super().__init__(convert_charrefs=True)
        self.url = source_url
        self.root = Node('document', {}, None, 0)
        self.stack = [self.root]
        self.nodes = [self.root]
        self.meta, self.schema = {}, []
        self.date_text = {}
        self.script = None
        self.limited = False
        self.sequence = 0

    def handle_starttag(self, tag, attrs):
        if len(self.nodes) >= 60_000 or len(self.stack) > 160:
            self.limited = True
            return
        attrs = dict(attrs)
        if tag == 'meta':
            key = attrs.get('property') or attrs.get('name') or attrs.get('itemprop')
            if key and attrs.get('content'):
                self.meta[key.lower()] = attrs['content']
        for field in ('data-date-time', 'data-published-time'):
            if attrs.get(field):
                self.meta.setdefault('data-date-time', attrs[field])
        if tag == 'script' and attrs.get('type', '').lower() == 'application/ld+json':
            self.script = []
        # Close common optional end tags without needing a browser or HTML library.
        if tag in ('p', 'li'):
            for old in reversed(self.stack):
                if old.tag == tag:
                    self.handle_endtag(tag)
                    break
                if old.tag in ('article', 'section', 'main', 'ul', 'ol', 'body', 'document'):
                    break
        names = tokens(attrs.get('class', '') + ' ' + attrs.get('id', ''))
        hidden = ('hidden' in attrs or attrs.get('aria-hidden') == 'true' or
                  bool(re.search(r'display\s*:\s*none|visibility\s*:\s*hidden', attrs.get('style', ''), re.I)) or
                  bool({'hidden', 'blind'} & names) or 'display-none' in attrs.get('class', '').split())
        semantic_noise = (attrs.get('role', '') in ROLES or
                          bool({'author', 'copyrightHolder', 'copyrightNotice'} & set(attrs.get('itemprop', '').split())) or
                          'Person' in attrs.get('itemtype', '') or 'author' in attrs.get('rel', '').split())
        blocked = self.stack[-1].blocked or tag in SKIP or hidden or semantic_noise or bool(names & NOISE)
        self.sequence += 1
        node = Node(tag, attrs, self.stack[-1], self.sequence, blocked)
        node.parent.children.append(node)
        self.nodes.append(node)
        date_names = tokens(attrs.get('id', '') + ' ' + attrs.get('class', '') + ' ' + attrs.get('itemprop', ''))
        if tag in ('time', 'header', 'h1', 'h2', 'h3') or date_names & {'date', 'time', 'datetime', 'dateline', 'timestamp', 'published', 'publish', 'pubdate', 'regdate', 'byline', 'info'}:
            self.date_text[node] = ''
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        if tag == 'script' and self.script is not None:
            try:
                self.schema.append(json.loads(''.join(self.script)))
            except (ValueError, RecursionError):
                pass
            self.script = None
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)
        # Publication headers may be excluded from article prose; retain only a small
        # separate text sample for dates, without adding any header to the body.
        if not self.limited and not any(n.tag in ('script', 'style', 'noscript', 'svg', 'template') for n in self.stack):
            for node in self.stack[-8:]:
                if node in self.date_text and len(self.date_text[node]) < 512:
                    self.date_text[node] = (self.date_text[node] + data)[:512]
        if not self.limited and not self.stack[-1].blocked:
            self.sequence += 1
            self.stack[-1].children.append(Text(data,self.sequence))

    def prepare(self):
        for node in reversed(self.nodes):
            node.links = 0
            node.text = ''
            if node.blocked:
                continue
            pieces = []
            for child in node.children:
                if isinstance(child, str):
                    pieces.append(child)
                elif not child.blocked:
                    pieces.extend((' ' if child.tag in BLOCK or child.tag == 'br' else '', child.text))
                    node.links += child.links
            node.text = normalized(''.join(pieces))
            if node.tag == 'a':
                node.links = len(node.text)

    def exclude_share_widgets(self):
        # Sharing controls sometimes anchor to a layout wrapper around the entire
        # story. Keep that wrapper and filter its standalone sharing controls.
        article_wrappers = {
            parent
            for node in self.nodes
            if not node.blocked and 'articleBody' in node.attrs.get('itemprop', '').split()
            for parent in ancestors(node)
        }
        for node in self.nodes[1:]:
            if node.parent.blocked:
                node.blocked = True
            elif not node.blocked and node not in article_wrappers:
                names = tokens(node.attrs.get('class', '') + ' ' + node.attrs.get('id', ''))
                if names & SHARE_MARKERS:
                    node.blocked = True

    def exclude_promotions(self):
        """Use paid/sponsored link evidence, not a publisher's widget class name."""
        targets = {}
        paid = []
        for node in reversed(self.nodes):
            values = set()
            if not node.blocked:
                for child in node.children:
                    if isinstance(child, Node):
                        values.update(targets.get(child, ()))
                if node.tag == 'a' and node.attrs.get('href'):
                    url = urljoin(self.url, node.attrs['href'])
                    values.add(url)
                    medium = parse_qs(urlsplit(url).query).get('utm_medium', [''])[0]
                    sponsored = 'sponsored' in node.attrs.get('rel', '').split() or re.search(r'paid|display|sponsor|affiliate', medium, re.I)
                    paragraph = next((p for p in ancestors(node.parent) if p.tag == 'p'), None)
                    citation = paragraph and len(paragraph.text)-paragraph.links >= 30
                    if sponsored and not citation:
                        paid.append((node,url))
            targets[node] = values
        for link, url in paid:
            wrapper = None
            for parent in list(ancestors(link.parent))[:5]:
                if parent.tag in ('article','main','body','html','document') or len(parent.text) > 2500:
                    break
                if parent.tag not in ('div','section') or targets.get(parent) != {url}:
                    continue
                matches = sum(1 for other, target in paid if target == url and within(other,parent))
                if matches >= 2:
                    wrapper = parent
                    break
            (wrapper or link).blocked = True
        for node in self.nodes[1:]:
            if node.parent.blocked:
                node.blocked = True

    def records(self, root):
        result = []
        def walk(node):
            if node.blocked or node.tag in ('figure', 'figcaption'):
                return
            nested = [c for c in node.children if isinstance(c, Node) and not c.blocked and c.tag in BLOCK]
            if node.tag in RECORD and not nested and not any(isinstance(c,Node) and c.tag=='br' for c in node.children):
                if node.text:
                    result.append(node)
                return
            buffer, link_size, order = [], 0, node.order
            def flush():
                nonlocal buffer,link_size,order
                text=normalized(''.join(buffer))
                if text:
                    record=Node('p',{},node,order)
                    record.text,record.links=text,link_size
                    result.append(record)
                buffer,link_size=[],0
            def inline(child):
                nonlocal link_size,order
                if isinstance(child,str):
                    if not buffer: order=getattr(child,'order',node.order)
                    buffer.append(child)
                elif child.blocked:
                    return
                elif child.tag in BLOCK:
                    flush();walk(child)
                elif child.tag in ('br','img'):
                    flush()
                elif child.tag=='a':
                    if not buffer: order=child.order
                    buffer.append(child.text);link_size+=len(child.text)
                else:
                    for part in child.children: inline(part)
            for child in node.children: inline(child)
            flush()
        walk(root)
        return result

    def extract(self, structured='', schema_images=(), author_images=(), author_names=(), headline='', publisher=''):
        structured = structured if isinstance(structured,str) else ''
        if self.limited:
            raise ValueError('페이지 구조가 너무 복잡합니다. 본문을 직접 확인해 입력하세요.')
        self.exclude_share_widgets()
        self.prepare()
        self.exclude_promotions()
        self.prepare()
        records = self.records(self.root)
        headings = {'h1', 'h2', 'h3', 'h4'}
        meaningful = [(node, sentences(node.text, node.links)) for node in records if node.tag not in headings]
        meaningful = [(node, score) for node, score in meaningful if score]
        scores = defaultdict(float)
        for node, score in meaningful:
            for level, parent in enumerate(list(ancestors(node.parent))[:5]):
                if parent.tag in ('document', 'html', 'body') or parent.blocked:
                    break
                scores[parent] += score * (1, .7, .4, .2, .1)[level]
        for node in scores:
            props = tokens(node.attrs.get('id', '') + ' ' + node.attrs.get('class', ''))
            if node.tag == 'article' or 'articleBody' in node.attrs.get('itemprop', '').split():
                scores[node] *= 1.35
            elif props & {'article', 'story', 'post', 'entry'} and props & {'body', 'content', 'text'}:
                scores[node] *= 1.15
            scores[node] *= max(.1, 1 - node.links / max(1, len(node.text)))
        # A feed container must not win by summing several separate articles.
        article_roots = {}
        for node in reversed(self.nodes):
            count = sum(article_roots.get(child, 0) for child in node.children if isinstance(child, Node))
            if count >= 2:
                scores.pop(node, None)
            semantic = node.tag == 'article' or node.attrs.get('role') == 'article'
            article_roots[node] = 1 if semantic and node in scores and count < 2 else count
        ranked = sorted(scores, key=scores.get, reverse=True)
        chosen = ranked[0] if ranked else None
        self.selected = chosen
        warnings = []
        if chosen:
            selected = self.records(chosen)
            narrative = [n for n in selected if n.tag not in headings and sentences(n.text, n.links)]
            paragraphs = []
            for node in selected:
                text = node.text
                if UI.fullmatch(text) or BYLINE.fullmatch(text) or EMAIL.fullmatch(text):
                    continue
                density = node.links / max(1, len(text))
                if density > .8 or (density > .45 and len(text)-node.links < 25):
                    continue
                # Short headings, lists and quotes survive only next to real article prose.
                inside_prose = narrative and narrative[0].order < node.order < narrative[-1].order
                short_prose = node.tag == 'p' and len(text) >= 8 and bool(re.search(r'[.!?。]$', text))
                if (node.tag not in headings and sentences(text, node.links)) or short_prose or (inside_prose and len(text) >= 5 and density < .2 and node.tag in ('h2', 'h3', 'h4', 'li', 'pre', 'blockquote')):
                    paragraphs.append(text)
            body = '\n\n'.join(paragraphs)
            if len(narrative) < 2 or len(body) < 180:
                warnings.append('본문 문단이 짧거나 적습니다. 원문과 대조해 확인하세요.')
            independent = [n for n in ranked[1:] if not within(n, chosen) and not within(chosen, n)]
            if independent and scores[independent[0]] >= scores[chosen] * .8:
                warnings.append('본문 후보가 여러 개입니다. 다른 기사 내용이 섞이지 않았는지 확인하세요.')
        else:
            body = ''
        # Structured articleBody is a body field, never a description/search snippet.
        if len(body) < 80 and isinstance(structured, str) and len(structured.strip()) >= 80:
            body = structured.strip()
            warnings = ['표준 기사 본문 정보를 사용했습니다. 원문과 대조해 문단과 누락을 확인하세요.']
            method = 'structured'
        elif len(body) >= 80:
            method = 'paragraphs'
        else:
            raise ValueError('신뢰할 수 있는 기사 본문을 구분하지 못했습니다. 본문을 직접 확인해 입력하세요.')
        if structured and len(structured) > max(500, len(body) * 1.8):
            warnings.append('화면 본문과 표준 본문 정보의 길이가 다릅니다. 본문 누락 여부를 확인하세요.')
        if structured and len(structured) >= max(180,len(body)*.65) and method=='paragraphs':
            normalize_compare=lambda value:re.sub(r'\W+','',value).lower()
            canonical=normalize_compare(structured)
            paragraphs=[normalize_compare(p) for p in body.split('\n\n') if len(p)>=40]
            matched=sum(1 for p in paragraphs if p in canonical)
            if matched>=2 and matched<len(paragraphs):
                warnings.append('화면 본문과 표준 기사 본문에 서로 다른 문단이 있습니다. 원문과 대조하세요.')
        images, uncertain = self.article_images(chosen, schema_images, author_images, author_names,
                                                headline+'\n'+body, publisher)
        if uncertain:
            warnings.append(f'본문 사진인지 확인되지 않은 이미지 {uncertain}장은 제외했습니다. 사진을 확인하세요.')
        return {'body':body, 'images':images, 'warnings':list(dict.fromkeys(warnings)), 'method':method}

    def article_images(self, chosen, schema_images, author_images, author_names=(), article_text='', publisher=''):
        if chosen is None:
            return [], 0
        claimed = {image_key(u, self.url) for u in schema_images if isinstance(u, str)}
        explicit_claims = set(claimed)
        authors = {image_key(u, self.url) for u in author_images if isinstance(u, str)}
        names={normalized(name).casefold() for name in author_names if isinstance(name,str) and name.strip()}
        og = self.meta.get('og:image', '')
        if og:
            claimed.add(image_key(og, self.url))
        scope = chosen
        for parent in list(ancestors(chosen.parent))[:3]:
            if parent.tag == 'article' or parent.attrs.get('role') == 'article':
                scope = parent
                break
            if parent.tag in ('body', 'html', 'document'):
                break
        output, seen, uncertain = [], set(), 0
        prose = [record for record in self.records(chosen) if sentences(record.text,record.links)]
        for node in self.nodes:
            if node.tag != 'img' or node.blocked or not within(node, scope):
                continue
            raw = node.attrs.get('data-src') or node.attrs.get('data-original') or node.attrs.get('src') or ''
            if not raw or raw.startswith('data:'):
                continue
            url = image_key(raw, self.url)
            if url in seen or url in authors or person_image(url):
                continue
            alt=normalized(node.attrs.get('alt','')).casefold()
            if alt in names:
                continue
            if not within(node,chosen) and url not in claimed:
                continue
            seen.add(url)
            chain = list(ancestors(node.parent))
            if any(p.tag == 'a' and re.search(r'/(?:authors?|reporters?|writers?|profiles?|staff)/', p.attrs.get('href',''), re.I) for p in chain):
                continue
            width = re.match(r'\d+', node.attrs.get('width', ''))
            height = re.match(r'\d+', node.attrs.get('height', ''))
            if width and height and min(int(width[0]),int(height[0])) < 100:
                continue
            figure = next((p for p in chain if p.tag == 'figure'), None)
            paragraph = next((p for p in chain if p.tag in ('p','li') and sentences(p.text,p.links)), None)
            # A picture's position/figure or matching article-image metadata must justify it.
            caption_parent = next((p for p in chain if p.tag == 'p' and len(p.text) >= 10
                                   and not BYLINE.fullmatch(p.text) and any(isinstance(c,Node) and c.tag in ('em','small') for c in p.children)), None)
            if not (figure or paragraph or caption_parent or url in claimed):
                parent = node.parent
                while parent.tag in ('p','a','span','picture') and parent.parent is not None and not parent.text:
                    parent = parent.parent
                siblings = [c for c in parent.children if isinstance(c,Node) and sentences(c.text,c.links)]
                before = any(p.order < node.order for p in prose)
                after = any(p.order > node.order for p in prose)
                if not (within(node,chosen) and before and after):
                    uncertain += 1
                    continue
            caption = normalized(node.attrs.get('alt',''))
            if figure:
                caps = [p.text for p in self.nodes if p.tag == 'figcaption' and within(p,figure) and not p.blocked]
                caption = ' '.join(caps) or caption
            if not topical_photo(caption,article_text,url,publisher,url in explicit_claims):
                continue
            output.append({'url':url,'caption':caption[:1000]})
        if not output and claimed-authors:
            uncertain += 1
        return output[:30], uncertain
