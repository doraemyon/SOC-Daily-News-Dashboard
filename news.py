"""Read public article pages and flag indicators in report text."""
import html
import http.client
import ipaddress
import json
import re
import socket
import struct
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from content_extract import ContentDocument, VERSION, person_image, UI as CONTENT_UI, BYLINE as CONTENT_BYLINE
from content_extract import ancestors, within, tokens, sentences
from publishers import PUBLISHERS, publisher_name, page_publisher

URL = re.compile(r"https?://[^\s<>]+", re.I)
NEWS = {"naver.com", "news.google.com", "daum.net", "yna.co.kr", "etnews.com", "jtbc.co.kr",
        "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "thehackernews.com", "bleepingcomputer.com",
        "therecord.media", "koreaherald.com", "koreatimes.co.kr", "boannews.com", "dailysecu.com",
        "censor.net", "hunt.io"}
REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,ko;q=0.8",
}


TLDS = set("com net org io gov edu mil biz info me co kr uk jp cn ru de fr nz ca au us in br ch nl sg "
           "top xyz site online cloud app dev tech cc pw tw hk pro live shop store vip club click link "
           "work fun ai support digital space news website world today onl asia ly su tk onion zip mov".split())
DOMAIN = re.compile(r"(?<![\w.-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
                    r"(?:xn--[a-z0-9-]+|[a-z][a-z0-9-]{1,24})(?![\w-])", re.I | re.ASCII)
IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w]|\.\d)", re.ASCII)
IPV6 = re.compile(r"(?<![\w:])[a-f0-9:]*:[a-f0-9:]+(?![\w:])", re.I | re.ASCII)
HASH = re.compile(r"(?<!\w)(?:[a-f0-9]{128}|[a-f0-9]{64}|[a-f0-9]{40}|[a-f0-9]{32})(?!\w)", re.I | re.ASCII)
INDICATOR = re.compile(r"\b(?:ioc|indicators? of compromise|c2|c&c|command.and.control|malicious|phishing)\b"
                       r"|침해\s*지표|악성|피싱|공격자", re.I)
VERSION_PREFIX = re.compile(
    r"(?:버전|version|플러스|Plus|build)\s*\)?\s*(?:v?\d+(?:\.\d+)+(?:\s*[·,/~-]\s*))?\s*$", re.I
)
BOILERPLATE_START = re.compile(
    r"^(?:[※▶▷☞＊*·\s]*['‘“]?당신의\s*제보|"
    r"[※▶▷☞＊*·\s]*보안\s*관련\s*어떤\s*내용이든\s*제보|"
    r"[<〈\[]?저작권자\s*(?:[©ⓒ]|\(c\))|[©ⓒ]\s*|Copyright\s*(?:©|\(c\))|"
    r"제보는\s*카카오톡|"
    r"\[(?:카카오톡|메일|전화|제보)\]\s*|"
    r"(?:관련\s*기사|추천\s*기사|많이\s*본\s*(?:기사|뉴스)|함께\s*본\s*(?:기사|뉴스))\s*[:：]?$|"
    r"Found this article interesting\?|Follow us on (?:Google News|Twitter|LinkedIn))",
    re.I,
)
BYLINE_PREFIX = re.compile(
    r"^(?:(?:\([^()\n]{1,120}[=＝][^()\n]{1,60}\)|"
    r"\[[^\[\]\n]{1,120}[=＝][^\[\]\n]{1,60}\])\s*)?"
    r"[가-힣]{2,6}(?:\s*[·,]\s*[가-힣]{2,6})*\s*"
    r"(?:(?:선임|수석|전문|객원|인턴)\s*)?(?:기자|특파원)\s*[=＝:：]\s*"
)
BYLINE_ONLY = re.compile(r"^[가-힣]{2,6}\s*(?:(?:선임|수석|전문|객원|인턴)\s*)?(?:기자|특파원)$")
CONTACT_EMAIL = re.compile(r"[\w.+-]+@([\w.-]+\.[A-Za-z]{2,})", re.ASCII)
REPORTER_INTRO = re.compile(r"^[가-힣]{2,6}\s*(?:선임\s*)?기자가\s*(?:보도|취재|전해)\s*(?:합니다|드립니다)[.!]?$" )
CREDIT_LINE = re.compile(r"^(?:영상(?:편집|취재|촬영)|편집|디자인|자막(?:뉴스)?)\s*[:：|ㅣ]\s*[^.。]{1,80}$")
REPORTER = r"[가-힣]{2,6}\s*(?:(?:선임|수석|전문|객원|인턴)\s*)?(?:기자|특파원|리포터)"
PUBLICATION = r"[A-Za-z가-힣0-9·.]{0,30}(?:뉴스|신문|일보|방송|통신|타임스|투데이|데일리|경제|미디어|TV|News|Times|Daily|Post)"
BRACKET_BYLINE = re.compile(r"^[\[(][^\[\]()\n]{0,80}?"+REPORTER+r"\s*[\])]\s*",re.I)
ENGLISH_BYLINE = re.compile(r"^By\s+(?:[A-Z][A-Za-z’'\-]+\s*){1,5}(?:,\s*(?:(?:Senior|Staff|Contributing|Security)\s+)?(?:Reporter|Correspondent|Editor))?$" )
INTERFACE_LINE = re.compile(
    r"^(?:URL\s*(?:복사|이\s*복사되었습니다[.!]?)|링크\s*복사|"
    r"공유하기|기사\s*공유|본문\s*글자\s*크기\s*조정|글자\s*크기\s*조정|"
    r"인쇄|프린트|제보|구독|구독중|닫기|스크랩|#[^\s#]+(?:\s+#[^\s#]+)*)$", re.I
)


def is_article_image(url):
    """Exclude publication branding and author portraits, including saved images."""
    return not person_image(url)
BOILERPLATE_LINE = re.compile(
    r"^(?:기사의\s*본문\s*내용은\s*이\s*글자크기로|"
    r"(?:입력|등록|수정|발행일|업데이트|Updated)\s*[.:·]?\s*\d{4}[.\-/]|"
    r"(?:사진|이미지|자료)\s*(?:출처|제공)\s*[:：]|"
    r"무단\s*전재.*(?:재배포|금지)|"
    r"(?:광고\s*문의|이메일|메일)\s*[:：]?\s*[\w.+-]+@[\w.-]+\.[a-z]+)",
    re.I,
)


def clean_article_body(value, source_url="", publisher=""):
    """Remove publisher footer text from extracted or previously saved bodies."""
    paragraphs = []
    lines=[re.sub(r"\s+", " ",html.unescape(line)).strip() for line in value.splitlines() if line.strip()]
    brand=r"(?:"+(re.escape(publisher)+"|" if publisher else "")+PUBLICATION+r")"
    brand_prefix=re.compile(r"^"+brand+r"\s*(?:의\s*|[|ㅣ·]\s*)?"+REPORTER+r"\s*[=＝:：]\s*",re.I)
    brand_credit=re.compile(r"^(?:(?:지금까지|여기까지)\s*)?(?:.{1,35}?에서\s*)?"+brand+
                            r"\s*(?:의\s*|[|ㅣ·]\s*)?[가-힣]{2,6}\s*"
                            r"(?:(?:기자|특파원|리포터)(?:였습니다|입니다)?|이?었습니다|였습니다|입니다)"
                            r"(?:\s*\(?[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\)?)?[.!]?$",re.I)
    name_credit=re.compile(r"^(?:기자명|취재(?:기자)?|작성(?:자)?|글)\s*[:：|]?\s*[가-힣]{2,6}(?:\s*(?:기자|특파원))?(?:\s*\([^()]+@[^()]+\))?[.!]?$",re.I)
    for index,line in enumerate(lines):
        text = re.sub(r"\s+", " ", html.unescape(line)).strip()
        if index == 0 and publisher:
            text = re.sub(r"^\[\s*" + re.escape(publisher) + r"\s*\]\s*", "", text, flags=re.I)
        text = BYLINE_PREFIX.sub("", text)
        text = BRACKET_BYLINE.sub("",text)
        text = brand_prefix.sub("",text)
        if not text:
            continue
        edge=index<3 or index>=len(lines)-4
        if edge and len(text)<200:
            if brand_credit.fullmatch(text) or name_credit.fullmatch(text) or ENGLISH_BYLINE.fullmatch(text):
                continue
            if re.fullmatch(REPORTER+r"\s*(?:\(?[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\)?|(?:였습니|입니)다)[.!]?",text):
                continue
            if re.fullmatch(REPORTER+r"(?:의\s*보도|가\s*전해)입니다[.!]?",text):
                continue
        if BOILERPLATE_START.search(text):
            continue
        if REPORTER_INTRO.fullmatch(text) or CREDIT_LINE.fullmatch(text):
            continue
        if publisher and re.fullmatch(re.escape(publisher) + r"\s+[가-힣]{2,6}(?:\s*기자)?입니다[.!]?", text, re.I):
            continue
        email = CONTACT_EMAIL.fullmatch(text)
        if email and source_url:
            source = (urlsplit(source_url).hostname or "").removeprefix("www.")
            if source and (email[1].lower() == source or email[1].lower().endswith("." + source)):
                continue
        if not (BOILERPLATE_LINE.search(text) or BYLINE_ONLY.fullmatch(text) or INTERFACE_LINE.fullmatch(text)
                or CONTENT_UI.fullmatch(text) or CONTENT_BYLINE.fullmatch(text)):
            paragraphs.append(text)
    return "\n\n".join(paragraphs)


def article_summary(body):
    body = clean_article_body(body)
    lead = next((p for p in body.splitlines() if len(p.strip()) >= 40), body.splitlines()[0] if body else "")
    sentence = re.split(r"(?<=[.!?])\s+", lead, maxsplit=1)[0]
    return sentence if len(sentence) <= 220 else sentence[:219].rstrip() + "…"


def article_url(value):
    try:
        p = urlsplit(value.strip())
        port = {"http": 80, "https": 443}.get(p.scheme)
        host = (p.hostname or "").rstrip(".").encode("idna").decode("ascii")
        if (not port or p.port not in (None, port) or p.username is not None
                or "." not in host or len(value) > 4000 or not re.fullmatch(r"[a-z0-9.-]+", host, re.I)):
            raise ValueError
        return urlunsplit((p.scheme, host, p.path or "/", p.query, ""))
    except (ValueError, AttributeError, UnicodeError) as exc:
        raise ValueError("공개 뉴스 기사 주소(http 또는 https)를 입력하세요.") from exc


def parse_input(value):
    items = {}
    title = ""
    for line in value.splitlines():
        line = re.sub(r"^\s*\d+[.)]\s*", "", line.strip())
        if not line:
            continue
        matches = list(URL.finditer(line))
        if not matches:
            title = line
            continue
        for index, match in enumerate(matches):
            url = article_url(match.group().rstrip("),.];"))
            name = (line[:match.start()].strip(" \t[(|-") or title) if index == 0 else ""
            if url not in items or name:
                items[url] = {"url": url, "title": name[:500]}
            title = ""
    if not items:
        raise ValueError("기사 링크 또는 제목과 링크가 포함된 목록을 붙여넣으세요.")
    if len(items) > 50:
        raise ValueError("한 번에 기사 링크 50건까지 입력할 수 있습니다.")
    return list(items.values())


def public_resource(url, limit=3_000_000, headers=None, post_data=None):
    deadline = time.monotonic() + 15
    for _ in range(5):
        url = article_url(url)
        p = urlsplit(url)
        port = 443 if p.scheme == "https" else 80
        addresses = socket.getaddrinfo(p.hostname, port, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError("공개 기사 주소만 읽을 수 있습니다.")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        connection_type = http.client.HTTPSConnection if port == 443 else http.client.HTTPConnection
        connection = connection_type(p.hostname, port, timeout=min(4, remaining))

        def connect(_address, timeout, _source_address):
            for family, kind, protocol, _, address in addresses:
                sock = socket.socket(family, kind, protocol)
                try:
                    sock.settimeout(min(timeout, max(.1, deadline - time.monotonic())))
                    sock.connect(address)
                    return sock
                except OSError:
                    sock.close()
            raise OSError("기사 서버에 접근할 수 없습니다.")

        connection._create_connection = connect
        target = quote(p.path, safe="/:%@!$&'()*+,;=-._~")
        if p.query:
            target += "?" + quote(p.query, safe="/?:%@!$&'()*+,;=-._~[]")
        try:
            connection.request("POST" if post_data is not None else "GET", target, body=post_data, headers=headers or REQUEST_HEADERS)
            with connection.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308) and response.getheader("Location"):
                    if post_data is not None:
                        raise OSError("원문 주소 확인 서버의 응답 주소가 변경됐습니다.")
                    url = urljoin(url, response.getheader("Location"))
                    continue
                if response.status != 200:
                    raise OSError(f"기사 사이트가 요청을 거절했습니다(HTTP {response.status}).")
                data = bytearray()
                while chunk := response.read1(65536):
                    data.extend(chunk)
                    if len(data) > limit or time.monotonic() > deadline:
                        raise OSError("기사 응답이 너무 크거나 느립니다.")
                charset = response.headers.get_content_charset()
                return url, bytes(data), charset
        finally:
            connection.close()
    raise OSError("기사 주소를 확인하세요.")


def public_page(url, headers=None):
    final, data, charset = public_resource(url, headers=headers)
    match = re.search(rb"charset\s*=\s*['\"]?([\w-]+)", data[:5000], re.I)
    charset = charset or (match[1].decode() if match else "utf-8")
    try:
        return final, data.decode(charset, errors="replace")
    except LookupError:
        return final, data.decode("utf-8", errors="replace")


PUBLISHED_STAMP = re.compile(
    r'(?<!\d)(?P<year>\d{4})\s*(?:년|[-./])\s*(?P<month>\d{1,2})\s*(?:월|[-./])\s*'
    r'(?P<day>\d{1,2})(?:\s*일|\.)?(?:\s*\([^()\d]{1,10}\))?[T\s]+'
    r'(?:(?P<period>오전|오후|am|pm)\s*)?(?P<hour>\d{1,2})\s*(?::|시)\s*(?P<minute>\d{1,2})(?!\d)'
    r'(?:\s*분)?(?::(?P<second>\d{2})(?:\.\d+)?|\s*(?P<second_kr>\d{1,2})초)?(?:\s*(?P<period_after>am|pm))?'
    r'(?:\s*(?P<zone>(?:GMT|UTC)?[+-]\d{2}:?\d{2}|KST|JST|GMT|UTC|Z))?', re.I)
PUBLICATION_LABEL = re.compile(r'최초\s*(?:입력|등록|게시|발행)|입력|승인|등록|발행|게시|작성|published|posted|수정|업데이트|최종|갱신|modified|updated|revised', re.I)
MODIFIED_LABEL = re.compile(r'수정|업데이트|최종|갱신|modified|updated|revised', re.I)


def display_published(value):
    """Normalize explicit timestamps to Korean local time; never invent a clock time."""
    if not isinstance(value, str):
        return ""
    value = re.sub(r'\s+', ' ', html.unescape(value)).strip().strip('()')
    if not re.search(r'\d{1,2}\s*[:시]\s*\d{1,2}', value):
        return ""
    numeric_zone = re.search(r'[+-](\d{2}):?(\d{2})\s*$', value)
    if numeric_zone and (int(numeric_zone[1]) >= 24 or int(numeric_zone[2]) >= 60):
        return ""
    kst = timezone(timedelta(hours=9))
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        match = PUBLISHED_STAMP.search(value)
        try:
            if match:
                year, month, day, hour, minute = [int(match[name]) for name in ('year','month','day','hour','minute')]
                period = (match['period'] or match['period_after'] or '').lower()
                if period:
                    if not 1 <= hour <= 12:
                        return ""
                    hour = hour % 12 + (12 if period in ('pm', '오후') else 0)
                zone = (match['zone'] or '').upper()
                offset = kst
                if zone in ('UTC', 'GMT', 'Z'):
                    offset = timezone.utc
                elif zone and zone not in ('KST', 'JST'):
                    raw = zone.removeprefix('GMT').removeprefix('UTC').replace(':', '')
                    if int(raw[3:]) >= 60:
                        return ""
                    offset = timezone(timedelta(minutes=(1 if raw[0] == '+' else -1) * (int(raw[1:3])*60 + int(raw[3:]))))
                stamp = datetime(year, month, day, hour, minute, int(match['second'] or match['second_kr'] or 0), tzinfo=offset)
            else:
                stamp = parsedate_to_datetime(re.sub(r'\b(?:KST|JST)\b', '+0900', value, flags=re.I))
                unknown = re.search(r'\d{1,2}:\d{2}(?::\d{2})?\s+([A-Za-z]{2,8})\b', value)
                if stamp.tzinfo is None and unknown and unknown[1].upper() not in ('KST','JST'):
                    return ""
        except (ValueError, TypeError, OverflowError):
            return ""
    try:
        return (stamp.astimezone(kst) if stamp.tzinfo else stamp).strftime('%Y-%m-%d %H:%M')
    except (ValueError, OverflowError):
        return ""


def publication_date(parser, info, headline=''):
    """Resolve the main article's publication time from independent metadata and header evidence."""
    structured = display_published(info.get('datePublished'))
    if structured:
        return structured
    heading_key = lambda value: re.sub(r'\W+', '', html.unescape(value)).casefold()
    title = heading_key(headline)
    def text(node):
        return re.sub(r'\s+', ' ', parser.date_text.get(node, '') or node.text).strip()
    headings = [n for n in parser.nodes if n.tag in ('h1','h2','h3') and text(n)]
    matched = {n for n in headings if title and (heading_key(text(n)) == title or
               (len(heading_key(text(n))) >= 8 and heading_key(text(n)) in title))}
    def article_root(node):
        return next((n for n in ancestors(node) if n.tag == 'article' or re.search(r'(?:NewsArticle|/Article)\b', n.attrs.get('itemtype',''))), None)
    selected = getattr(parser, 'selected', None)
    primary = article_root(selected) if selected else None
    prose = [n.order for n in parser.records(selected) if n.tag not in ('h1','h2','h3','h4') and sentences(n.text,n.links)] if selected else []
    first_prose = min(prose, default=float('inf'))
    excluded = {'related','recommended','recommend','ranking','popular','latest','comments','comment','profile','weather','clock','navigation','menu'}
    candidates = []
    known_meta = {'article:published_time','datepublished','pubdate','publishdate','pub_date','publish_date',
                  'parsely-pub-date','sailthru.date','dc.date.issued','dcterms.issued','citation_publication_date'}

    def add(value, rank, node):
        stamp = display_published(value)
        if stamp:
            candidates.append((rank, -node.order, stamp))

    for node in parser.nodes:
        names = ' '.join(node.attrs.get(k,'') for k in ('property','name','itemprop','id','class'))
        words = tokens(names)
        declared = bool(words & {'published','publish','pubdate','pubtime','publishdate','issued','publication'})
        value = text(node)
        labeled = len(value) <= 240 and bool(PUBLICATION_LABEL.search(value) and PUBLISHED_STAMP.search(value))
        date_words = {'date','time','dateline','datetime','timestamp','regdate'}
        date_attributes = any(k in ('datetime','data-date-time','data-published-time') or tokens(k) & {'published','publish','pubdate','pubtime'} for k in node.attrs)
        if not (node.tag in ('meta','time') or declared or words & date_words or date_attributes or labeled):
            continue
        chain = list(ancestors(node))
        if any(n.tag in ('aside','nav','h1','h2','h3','h4','blockquote','q') or 'Person' in n.attrs.get('itemtype','') or tokens(n.attrs.get('class','')+' '+n.attrs.get('id','')) & excluded for n in chain):
            continue
        root = article_root(node)
        if primary is not None and root is not None and root is not primary:
            continue
        modified = bool(words & {'modified','updated','update','revised','edited','lastmod','lastmodified'})
        if modified:
            continue
        in_head = any(n.tag == 'head' for n in chain) or (
            node.tag == 'meta' and node.parent is not None
            and node.parent.tag in ('document','html','body') and node.order < first_prose)
        near_title = None
        for parent in chain:
            if parent.tag in ('html','body','document'):
                break
            inside = [h for h in headings if within(h, parent)]
            if inside:
                near_title = any(h in matched for h in inside)
                break
        in_article = near_title if near_title is not None else (primary is not None and root is primary)
        if any(n.tag == 'footer' for n in chain) and not (declared and in_article):
            continue
        if node.tag == 'meta' and (in_head or in_article):
            key = (node.attrs.get('property') or node.attrs.get('name') or node.attrs.get('itemprop') or '').lower()
            if declared or key in known_meta:
                add(node.attrs.get('content'), 95, node)
            elif key == 'date':
                add(node.attrs.get('content'), 40, node)
            continue
        if not in_article:
            continue
        if not declared:
            is_update = False
            for parent in chain[1:4]:
                parent_words = tokens(parent.attrs.get('class','')+' '+parent.attrs.get('id','')+' '+parent.attrs.get('itemprop',''))
                if parent_words & {'modified','updated','update','revised','edited','lastmod','lastmodified'}:
                    is_update = True
                    break
                if selected and within(selected, parent):
                    break
                context = text(parent)
                if len(context) > 240:
                    continue
                position = context.find(value) if value else -1
                prefix = context[:position] if position >= 0 else context
                labels = list(PUBLICATION_LABEL.finditer(prefix))
                if labels:
                    is_update = bool(MODIFIED_LABEL.search(labels[-1].group()))
                    break
            if is_update:
                continue
        for key, attr_value in node.attrs.items():
            keys = tokens(key)
            if keys & {'published','publish','pubdate','pubtime'}:
                add(attr_value, 90, node)
            elif key in ('datetime','content','value') and declared:
                add(attr_value, 90, node)
            elif key in ('datetime','data-date-time','data-published-time') and node.order < first_prose:
                add(attr_value, 65, node)
        if selected and within(selected, node):
            continue
        for heading in matched:
            value = value.replace(text(heading), '')
        # Long narrative, quotes and the body itself are not publication-date fields.
        if len(value) > 240 or (node.order >= first_prose and not declared):
            continue
        date_field = node.tag == 'time' or bool(words & date_words) or declared or labeled
        if not date_field:
            continue
        for match in PUBLISHED_STAMP.finditer(value):
            labels = list(PUBLICATION_LABEL.finditer(value[:match.start()]))
            label = labels[-1].group() if labels else ''
            if label and MODIFIED_LABEL.search(label):
                continue
            if label or declared:
                add(match.group(), 85, node)
            elif node.order < first_prose:
                add(match.group(), 60, node)
        if node.tag == 'time' and node.order < first_prose and not MODIFIED_LABEL.search(value):
            add(value, 60, node)
    return max(candidates)[2] if candidates else ""


def image_dimensions(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        width, height = struct.unpack(">II", data[16:24])
        return "png", width, height
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        width, height = struct.unpack("<HH", data[6:10])
        return "gif", width, height
    if data.startswith(b"\xff\xd8"):
        offset = 2
        while offset + 4 <= len(data):
            if data[offset] != 0xFF:
                break
            while offset < len(data) and data[offset] == 0xFF:
                offset += 1
            marker = data[offset]
            offset += 1
            if marker in (0xD8, 0xD9, 0x01):
                continue
            length = int.from_bytes(data[offset:offset+2], "big")
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                height, width = struct.unpack(">HH", data[offset+3:offset+7])
                return "jpeg", width, height
            if length < 2:
                break
            offset += length
    raise ValueError("지원하는 사진 형식은 PNG, JPEG, GIF입니다.")


def cached_article_image(image, directory):
    url = article_url(image["url"])
    path = Path(directory) / (sha256(url.encode()).hexdigest() + ".image")
    if path.is_file():
        blob = path.read_bytes()
    else:
        download_url = url
        if urlsplit(url).hostname == "blogger.googleusercontent.com":
            download_url = url.replace("-rw-", "-")
        _, blob, _ = public_resource(download_url, limit=8_000_000)
    extension, width, height = image_dimensions(blob)
    if min(width, height) < 60 or width * height > 35_000_000:
        raise ValueError("사진 크기를 확인하세요.")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        path.write_bytes(blob)
    return {**image, "data": blob, "extension": extension, "width": width, "height": height}


ArticleHTML = ContentDocument


def schema_article(nodes, source_url="", headline=""):
    candidates = []
    def visit(value, depth=0):
        if depth > 12:
            return
        if isinstance(value, list):
            for item in value:
                visit(item, depth+1)
        elif isinstance(value, dict):
            types = value.get("@type", [])
            types = [types] if isinstance(types, str) else types
            if isinstance(types, list) and any(isinstance(t, str) and t.endswith(("NewsArticle", "Article")) for t in types):
                candidates.append(value)
            for key in ("@graph", "mainEntity"):
                visit(value.get(key), depth+1)
    visit(nodes)
    target = set(re.findall(r"[\w가-힣]{2,}", html.unescape(headline).lower()))
    def score(item):
        page = item.get("mainEntityOfPage") or item.get("url") or item.get("@id")
        if isinstance(page, dict):
            page = page.get("@id") or page.get("url")
        matching_url = isinstance(page, str) and urljoin(source_url, page).split("?")[0].rstrip("/") == source_url.split("?")[0].rstrip("/")
        words = set(re.findall(r"[\w가-힣]{2,}", html.unescape(str(item.get("headline", ""))).lower()))
        agreement = len(target & words) / max(1, len(target | words))
        return (10 if matching_url else 0) + agreement * 5 + (1 if item.get("articleBody") else 0)
    best = max(candidates, key=score) if candidates else {}
    return best if not target or score(best) >= 1.2 else {}


def embedded_story(content, final):
    """Read a public Arc story JSON value, without executing scripts or scanning feeds."""
    match = re.search(r'\bFusion\.globalContent\s*=\s*(\{)', content)
    if not match:
        return ""
    try:
        story, _ = json.JSONDecoder().raw_decode(content, match.start(1))
    except (ValueError, RecursionError):
        return ""
    if not isinstance(story, dict) or story.get("type") != "story":
        return ""
    canonical = story.get("canonical_url") or story.get("website_url")
    if not isinstance(canonical, str):
        return ""
    target, current = urlsplit(urljoin(final, canonical)), urlsplit(final)
    if target.hostname != current.hostname or target.path.rstrip("/") != current.path.rstrip("/"):
        return ""
    restrictions = story.get("content_restrictions", {})
    if not isinstance(restrictions, dict) or str(restrictions.get("content_code", "0")) not in ("0", ""):
        return ""
    if any(story.get(key) is True for key in ("is_paid", "is_premium", "subscriber_only")):
        return ""
    elements = story.get("content_elements")
    if not isinstance(elements, list) or len(elements) > 1500:
        return ""
    fragments = []
    for item in elements:
        if not isinstance(item, dict):
            continue
        kind, text = item.get("type"), item.get("content")
        if kind in ("text", "header", "quote") and isinstance(text, str):
            tag = "h2" if kind == "header" else "p"
            fragments.append(f'<{tag}>{text}</{tag}>')
        elif kind == "image" and isinstance(item.get("url"), str):
            caption = item.get("caption", "")
            caption = caption if isinstance(caption, str) else ""
            fragments.append('<figure><img src="' + html.escape(item["url"], quote=True) + '" alt="' +
                             html.escape(caption, quote=True) + '"><figcaption>' + caption + '</figcaption></figure>')
    return '<article itemprop="articleBody">' + "".join(fragments) + '</article>' if fragments else ""


def parse_article_page(final, content):
    parser = ArticleHTML(final)
    parser.feed(content)
    meta = parser.meta
    info = schema_article(parser.schema, final, meta.get("og:title") or meta.get("twitter:title") or "")
    title = next((value for value in (info.get("headline"), meta.get("og:title"), meta.get("twitter:title"))
                  if isinstance(value,str) and value.strip()), "")
    title = html.unescape(title)
    def image_values(value):
        if isinstance(value, list):
            return [part for item in value for part in image_values(item)]
        if isinstance(value, dict):
            return image_values(value.get("url") or value.get("contentUrl"))
        return [value] if isinstance(value, str) else []
    authors = info.get("author", [])
    authors = authors if isinstance(authors, list) else [authors]
    author_images = [urljoin(final, item) for author in authors if isinstance(author, dict)
                     for item in image_values(author.get("image"))]
    author_names = [author.get("name", "") if isinstance(author,dict) else author for author in authors]
    images = [urljoin(final, item) for item in image_values(info.get("image"))]
    publication = page_publisher(parser, info, title)
    options = dict(structured=info.get("articleBody", ""), schema_images=images,
                   author_images=author_images, author_names=author_names,
                   headline=title, publisher=publication)
    try:
        extracted = parser.extract(**options)
    except ValueError:
        fragment = embedded_story(content, final)
        if not fragment:
            raise
        embedded = ArticleHTML(final)
        embedded.feed(fragment)
        extracted = embedded.extract(**options)
        extracted["method"] = "embedded"
    body = clean_article_body(extracted["body"], final, publication)
    if not title or len(body) < 80:
        raise ValueError("본문 영역을 찾을 수 없습니다.")
    photos = extracted["images"]
    photos = list({urljoin(final, image["url"]): {
        **image, "url": urljoin(final, image["url"])
    } for image in photos if is_article_image(image["url"])}.values())
    stamp = publication_date(parser, info, title)
    result = {"title": title, "press": publication,
            "published": stamp, "summary": article_summary(body),
            "body": body, "resolved": final, "images": photos}
    result["extraction"] = {"version": VERSION, "method": extracted["method"],
                            "warnings": extracted["warnings"], "fingerprint": content_fingerprint(result)}
    return result


def content_fingerprint(article):
    value = {key: article.get(key, "") for key in ("title", "press", "body", "summary", "resolved")}
    value["images"] = article.get("images", [])
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def content_issues(article):
    """Independent final check, also applied to saved and manually edited drafts."""
    problems = []
    evidence = article.get("extraction", {})
    if evidence.get("version") != VERSION:
        problems.append("이전 방식으로 수집했거나 직접 입력한 기사입니다. 본문과 사진을 확인하세요.")
    elif evidence.get("fingerprint") != content_fingerprint(article):
        problems.append("수집 후 본문이나 사진을 수정했습니다. 최종 내용을 확인하세요.")
    else:
        problems.extend(evidence.get("warnings", []))
    for field in ("body", "summary"):
        text = article.get(field, "")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        controls = [line for line in lines if INTERFACE_LINE.fullmatch(line) or BOILERPLATE_START.search(line)]
        if controls:
            problems.append(("본문" if field == "body" else "요약") + "에 공유·추천·제보 안내가 남아 있을 수 있습니다.")
        if field == "body" and len(lines) >= 6:
            short = [line for line in lines if len(line) < 45 and not re.search(r"[.!?。]$", line)]
            if len(short) / len(lines) > .55:
                problems.append("짧은 제목·목록이 많습니다. 다른 기사나 메뉴가 섞이지 않았는지 확인하세요.")
    return list(dict.fromkeys(problems))[:8]


def amp_publication_time(url, content, title):
    """Recover a missing time from an AMP article's same-site canonical page."""
    if not re.search(r"<html\b[^>]*\s(?:amp|⚡)(?=[\s=>])", content[:5000], re.I):
        return ""
    document = ArticleHTML(url)
    document.feed(content)
    host = urlsplit(url).hostname
    try:
        for node in document.nodes:
            if node.tag != "link" or "canonical" not in node.attrs.get("rel", "").lower().split():
                continue
            target = article_url(urljoin(url, node.attrs.get("href") or ""))
            if target == url or urlsplit(target).hostname != host:
                continue
            final, canonical_html = public_page(target)
            if urlsplit(final).hostname != host:
                return ""
            canonical = parse_article_page(final, canonical_html)
            if re.sub(r"\W+", "", canonical["title"]).casefold() == re.sub(r"\W+", "", title).casefold():
                return canonical["published"]
            return ""
    except (OSError, ValueError, http.client.HTTPException):
        return ""
    return ""


def read_article(url):
    try:
        from honeypot import is_honeypot, resolve_article
        discovered = is_honeypot(url)
        if discovered:
            url = resolve_article(url)
        final, content = public_page(url)
        result = parse_article_page(final, content)
        if not result.get("published"):
            stamp = amp_publication_time(final, content, result["title"])
            if stamp:
                result["published"] = stamp
        if discovered:
            result["discoveredVia"] = "honeypot"
        return result
    except (OSError, ValueError, http.client.HTTPException) as exc:
        detail = str(exc) if isinstance(exc, (OSError, ValueError)) else "기사 서버 연결에 실패했습니다."
        return {"error": detail + " 편집에서 원문 링크를 확인하거나 본문을 직접 입력하세요."}


def normalize_indicator_text(value):
    value = unicodedata.normalize("NFKC", html.unescape(value))
    value = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]", "", value).replace("。", ".")
    value = re.sub(r"\s*(?:\[\s*(?:\.|·|dot)\s*\]|\(\s*(?:\.|dot)\s*\)|\{\.\})\s*", ".", value, flags=re.I)
    return re.sub(r"\s*(?:\[:\]|\(:\))\s*", ":", value)


def indicators(article):
    host = urlsplit(article.get("resolved") or article.get("url") or "").hostname or ""
    seen = set()
    for key in ("title", "press", "summary", "body"):
        value = article.get(key, "")
        defanged = bool(re.search(r"\[\s*(?:\.|·|dot)\s*\]|\(\s*(?:\.|dot)\s*\)|\{\.\}", value, re.I))
        normalized = normalize_indicator_text(value)
        for kind, pattern in (("IP", IPV4), ("IP", IPV6), ("해시", HASH), ("도메인", DOMAIN)):
            for match in pattern.finditer(normalized):
                candidate = match.group()
                if kind == "IP":
                    try:
                        address = ipaddress.ip_address(candidate)
                    except ValueError:
                        continue
                    before = normalized[max(0, match.start()-100):match.start()]
                    if address.version == 4 and VERSION_PREFIX.search(before):
                        continue
                if kind == "도메인":
                    name = candidate.lower()
                    tld = name.rsplit(".", 1)[1]
                    before = normalized[max(0, match.start()-36):match.start()]
                    after = normalized[match.end():match.end()+18]
                    context = re.split(r"[.!?]\s+|\n", before)[-1] + candidate + re.split(r"[.!?]\s+|\n", after)[0]
                    risk = INDICATOR.search(context)
                    link = before.endswith(("http://", "https://", "hxxp://", "hxxps://"))
                    if tld not in TLDS and not tld.startswith("xn--") and not (risk or defanged or link):
                        continue
                    if any(name == s or name.endswith("." + s) for s in NEWS | {host}) and not risk:
                        continue
                if (key, candidate) not in seen:
                    seen.add((key, candidate))
                    yield {"field": key, "value": candidate, "kind": kind}


def remove_indicators(article):
    """Replace only findings that the user explicitly chose to remove."""
    matches = list(indicators(article))
    for key in {match["field"] for match in matches}:
        value = normalize_indicator_text(article[key])
        candidates = {match["value"] for match in matches if match["field"] == key}
        patterns = (IPV4, IPV6, HASH, DOMAIN)
        spans = sorted({(m.start(), m.end()) for pattern in patterns for m in pattern.finditer(value)
                        if m.group() in candidates}, reverse=True)
        replacement = "[침해지표 삭제]"
        for start, end in spans:
            value = value[:start] + replacement + value[end:]
        article[key] = value
    count = len(matches)
    for image in article.get("images", []):
        content = {"body": image.get("caption", ""), "language": article.get("language")}
        count += remove_indicators(content)
        image["caption"] = content["body"]
    return count
