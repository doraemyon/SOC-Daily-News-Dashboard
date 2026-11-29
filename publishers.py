"""Publisher identity from article/site metadata; Python standard library only."""
import html
import re
import unicodedata
from urllib.parse import urljoin, urlsplit

# Compatibility aliases for old drafts; page extraction does not require this list.
PUBLISHERS = {"yna.co.kr": "연합뉴스", "etnews.com": "전자신문", "jtbc.co.kr": "JTBC",
              "reuters.com": "Reuters", "therecord.media": "The Record", "ytn.co.kr": "YTN",
              "boannews.com": "보안뉴스", "dailysecu.com": "데일리시큐", "zdnet.co.kr": "지디넷코리아",
              "thehackernews.com": "The Hacker News", "bleepingcomputer.com": "BleepingComputer"}
TOPIC = re.compile(r"^(?:해킹(?:사고)?|취약점|랜섬웨어|악성코드|개인정보(?:유출)?|정보보호|인공지능|사이버보안|보안(?:위협)?|CVE|zero[- ]?day|0[- ]?day|hacking|cybersecurity|security)(?:키워드|동향|뉴스|알림|소식|news|feed)?$", re.I)
AGGREGATORS = {"네이버뉴스", "navernews", "다음뉴스", "daum", "구글뉴스", "googlenews", "honeypot", "허니팟"}
DECORATION = r"(?:로고|logo|홈페이지|공식\s*(?:사이트|홈페이지)|메인(?:으로)?|바로가기|홈으로|home)"


def is_topic(value):
    compact = re.sub(r"\s+", "", str(value or ""))
    return compact not in PUBLISHERS.values() and bool(TOPIC.fullmatch(compact) or
        re.fullmatch(r".{1,40}(?:키워드|검색결과|뉴스모음|기사모음|뉴스알림|기사알림|RSS피드)", compact, re.I))


def clean_name(value):
    """Preserve the publisher's own spelling; remove wrappers, not word boundaries."""
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKC", html.unescape(value))
    value = re.sub(r"[\u200b-\u200f\ufeff]", "", value)
    value = re.sub(r"\s+", " ", value).strip()
    if not value or re.search(r"https?://|www\.|@|[/\\]|\.(?:png|jpe?g|gif|webp|svg|ico)(?:\?|$)", value, re.I):
        return ""
    value = re.sub(r"^(?:copyright\s*)?[©ⓒ]\s*", "", value, flags=re.I)
    value = re.sub(r"^\d{4}(?:\s*[-–]\s*\d{4})?\s+", "", value)
    value = re.split(r"\s*(?:\||ㅣ|｜|::)\s*|\s+[-–—]\s+", value, maxsplit=1)[0]
    value = re.sub(r"\s*(?:all rights reserved|무단\s*전재|재배포\s*금지).*$", "", value, flags=re.I)
    value = re.sub(r"^(?:\(주\)|주식회사)\s*", "", value)
    for _ in range(2):
        value = re.sub(r"^" + DECORATION + r"\s*[:：-]?\s+", "", value, flags=re.I)
        value = re.sub(r"\s*(?:\([^()]*" + DECORATION + r"[^()]*\)|\s+" + DECORATION + r")\s*$", "", value, flags=re.I)
    value = value.strip(' \t.:：-–—©ⓒ')
    compact = re.sub(r"\s+", "", value).casefold()
    if (not value or len(value) > 80 or compact in AGGREGATORS or is_topic(value) or
            re.search(r"(?:기자|특파원|리포터|기자소개|편집장|reporter|correspondent)\b|[=＝]|[!?]", value, re.I) or
            re.fullmatch(r"(?:로고|logo|홈|home|뉴스|news|언론사|언론사 확인 필요|image not found|URL\s*복사|링크\s*복사|공유하기|구독하기|인쇄)", value, re.I)):
        return ""
    return value


def publisher_name(url="", name=""):
    """Normalize saved/manual names without issuing network requests."""
    value = clean_name(name)
    if re.fullmatch(r"(?:zd\s*net\s*korea|zd\s*넷\s*코리아|지디넷\s*코리아)", value, re.I):
        return "지디넷코리아"
    if value:
        return value
    host = (urlsplit(url).hostname or "").lower()
    return next((canonical for domain, canonical in PUBLISHERS.items()
                 if host == domain or host.endswith("." + domain)), "")


def page_publisher(document, article, headline=""):
    """Use the selected article's publisher, resolving JSON-LD graph references."""
    url = document.url
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    index, objects = {}, []

    def walk(value, depth=0):
        if depth > 16 or len(objects) >= 3000:
            return
        if isinstance(value, list):
            for child in value:
                walk(child, depth+1)
        elif isinstance(value, dict):
            objects.append(value)
            identity = value.get("@id")
            if isinstance(identity, str):
                key = urljoin(url, identity)
                if key not in index or len(value) > len(index[key]):
                    index[key] = value
            for child in value.values():
                if isinstance(child, (dict, list)):
                    walk(child, depth+1)
    walk(document.schema)

    def types(item):
        value = item.get("@type", [])
        value = [value] if isinstance(value, str) else value if isinstance(value, list) else []
        return {re.split(r"[/#:]", part)[-1] for part in value if isinstance(part, str)}

    def dereference(item, seen=()):
        if isinstance(item, str):
            key = urljoin(url, item)
            return dereference(index[key], seen+(key,)) if key in index and key not in seen else item
        if isinstance(item, dict):
            identity = item.get("@id")
            key = urljoin(url, identity) if isinstance(identity, str) else ""
            if key in index and key not in seen and index[key] is not item:
                return {**dereference(index[key], seen+(key,)), **item}
        return item

    def names(value):
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            return [name for item in value for name in names(item)]
        if isinstance(value, dict):
            return names(value.get("@value"))
        return []

    author_names = set()
    authors = article.get("author", [])
    for author in authors if isinstance(authors, list) else [authors]:
        author = dereference(author)
        if isinstance(author, dict) and types(author) & {"Organization", "NewsMediaOrganization"}:
            continue
        author_names.update(names(author.get("name")) if isinstance(author, dict) else names(author))
    candidates = []
    korean_page = bool(re.search(r"[가-힣]", headline) or
                       str(document.meta.get("og:locale", "")).startswith("ko"))

    def add(value, priority):
        for raw in names(value):
            name = clean_name(raw)
            if not name or name in author_names or name == clean_name(headline):
                continue
            # Prefer a publisher's own Korean label on a Korean article, without transliteration.
            native = 30 if korean_page and re.search(r"[가-힣]", name) and not re.search(r"[A-Za-z]", name) else 0
            candidates.append((priority+native, name))

    def organization(value, priority):
        if isinstance(value, list):
            for item in value:
                organization(item, priority)
            return
        value = dereference(value)
        if isinstance(value, str):
            if not value.startswith(("http:", "https:", "#")):
                add(value, priority)
        elif isinstance(value, dict) and "Person" not in types(value):
            label = value.get("name")
            if isinstance(label, list):
                label = [item for item in label if isinstance(item, dict) and "@value" in item]
            add(label, priority)
            add(value.get("alternateName"), priority-40)

    organization(article.get("publisher"), 100)

    def own_site(value):
        if not isinstance(value, str):
            return False
        try:
            other = (urlsplit(urljoin(url, value)).hostname or "").lower().removeprefix("www.")
        except ValueError:
            return False
        return bool(host and other and (other == host or host.endswith("."+other)))

    for obj in objects:
        kind = types(obj)
        location = obj.get("url") or obj.get("@id")
        if own_site(location):
            if "WebSite" in kind:
                organization(obj.get("publisher"), 85)
                add(obj.get("name"), 75)
            elif kind & {"Organization", "NewsMediaOrganization", "NewsOrganization"}:
                organization(obj, 80)

    meta = document.meta
    add(meta.get("og:site_name"), 90)
    for key, value in meta.items():
        if key == "publisher" or key.endswith(":publisher"):
            add(value, 85)
    add(meta.get("publisher-logo"), 80)  # A URL/path is rejected by clean_name.
    add(meta.get("application-name"), 65)

    for node in document.nodes:
        attrs = node.attrs
        if "publisher" in str(attrs.get("itemprop", "")).split():
            if "Person" in str(attrs.get("itemtype", "")):
                continue
            parent, unrelated = node.parent, False
            while parent is not None:
                if parent.tag in ("aside", "nav", "footer") or parent.attrs.get("role") in ("complementary", "navigation", "contentinfo") or parent.attrs.get("itemprop") == "author":
                    unrelated = True
                    break
                parent = parent.parent
            if unrelated:
                continue
            pending = [node]
            while pending:
                part = pending.pop()
                if "name" in str(part.attrs.get("itemprop", "")).split():
                    value = part.attrs.get("content") or "".join(child for child in part.children if isinstance(child, str))
                    add(value, 100)
                pending.extend(child for child in part.children if not isinstance(child, str))
        if node.tag != "img":
            continue
        chain, parent = [], node.parent
        while parent is not None and len(chain) < 12:
            chain.append(parent)
            parent = parent.parent
        # Site-logo evidence requires a home link; body photos, sponsors and reporter portraits do not qualify.
        home = any(p.tag == "a" and own_site(p.attrs.get("href")) and
                   urlsplit(urljoin(url, p.attrs.get("href", ""))).path in ("", "/") for p in chain)
        logo = bool(re.search(r"logo|로고", " ".join(str(attrs.get(k, "")) for k in ("src", "class", "id", "alt")), re.I))
        in_article = any(p.tag in ("article", "figure") or p.attrs.get("itemprop") == "author" for p in chain)
        if home and logo and not in_article:
            add(attrs.get("alt") or attrs.get("title"), 75)
    if not candidates:
        return publisher_name(url)
    return max(enumerate(candidates), key=lambda pair: (pair[1][0], -pair[0]))[1][1]
