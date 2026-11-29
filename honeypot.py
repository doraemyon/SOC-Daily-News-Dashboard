"""User-initiated HONEYPOT public blog discovery; no private API or login."""
import re
import http.client
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from news import article_url, display_published, public_page, public_resource, publisher_name, REQUEST_HEADERS
from publishers import is_topic

ORIGIN = "https://honeypot.co.kr"
HEADERS = {**REQUEST_HEADERS, "User-Agent": "NewsClippingDashboard/1.0 (local; user-initiated)"}
VOID = set("area base br col embed hr img input link meta param source track wbr".split())


def catalog_publisher(title, feed):
    """A search-feed category is not the publisher of its articles."""
    name = publisher_name(name=feed)
    topic = is_topic(feed) or not name
    head, separator, tail = title.rpartition(" - ")
    suffix = publisher_name(name=tail) if separator else ""
    if topic:
        if suffix and len(suffix) <= 60 and not is_topic(suffix):
            return head.strip(), suffix
        return title, "언론사 확인 필요"
    if separator and suffix == name:
        title = head.strip()
    return title, name or "언론사 확인 필요"


def is_honeypot(url):
    return (urlsplit(url).hostname or "").lower() in ("honeypot.co.kr", "www.honeypot.co.kr")


def detail_url(url):
    parsed = urlsplit(article_url(url))
    match = re.fullmatch(r"/blog/article/(\d{1,24})/?", parsed.path)
    identifier = match[1] if match else parse_qs(parsed.query).get("article", [""])[0] if parsed.path == "/" else ""
    if not is_honeypot(url) or not re.fullmatch(r"\d{1,24}", identifier):
        raise ValueError("HONEYPOT의 기사 상세 주소를 입력하세요.")
    return ORIGIN + "/blog/article/" + identifier


class PublicPage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.items, self.links = [], [], []
        self.item = None
        self.item_depth = 0
        self.has_list = self.has_next = False
        self.nodes = 0
        self.google = []

    def handle_starttag(self, tag, attrs):
        self.nodes += 1
        if self.nodes > 30000 or len(self.stack) > 160:
            raise ValueError("HONEYPOT 페이지 구조를 읽을 수 없습니다.")
        attrs = {key: value or "" for key, value in attrs}
        classes = attrs.get("class", "").split()
        if all(attrs.get(name) for name in ("data-n-a-id", "data-n-a-sg", "data-n-a-ts")):
            self.google.append(attrs)
        if tag == "ul" and "article-list" in classes:
            self.has_list = True
        if tag == "li" and "article-item" in classes and self.item is None:
            self.item = {"title": "", "source": "", "published": "", "url": ""}
            self.item_depth = len(self.stack)
        if tag == "time" and self.item is not None:
            self.item["published"] = display_published(attrs.get("datetime", ""))
        if tag == "a":
            if "next" in attrs.get("rel", "").split():
                self.has_next = True
            link = {"attrs": attrs, "text": ""}
            self.links.append(link)
            attrs = {**attrs, "_link": link}
            target = urljoin(ORIGIN, attrs.get("href", ""))
            path = urlsplit(target).path
            if self.item is not None and is_honeypot(target) and re.fullmatch(r"/blog/article/\d{1,24}/?", path):
                self.item["url"] = ORIGIN + path.rstrip("/")
        if tag not in VOID:
            self.stack.append((tag, attrs))

    def handle_data(self, data):
        for tag, attrs in self.stack:
            if tag == "a" and attrs.get("_link"):
                attrs["_link"]["text"] += data
        if self.item is None:
            return
        if any(tag == "h2" and "article-title" in attrs.get("class", "").split() for tag, attrs in self.stack):
            self.item["title"] += data
        if any(tag == "span" and "source" in attrs.get("class", "").split() for tag, attrs in self.stack):
            self.item["source"] += data

    def handle_endtag(self, tag):
        for index in range(len(self.stack)-1, -1, -1):
            if self.stack[index][0] == tag:
                if self.item is not None and tag == "li" and index == self.item_depth:
                    self.items.append(self.item)
                    self.item = None
                del self.stack[index:]
                return

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)


def read_public(url):
    final, html = public_page(url, headers=HEADERS)
    if not is_honeypot(final) or urlsplit(final).path.rstrip("/") != urlsplit(url).path.rstrip("/"):
        raise ValueError("HONEYPOT 공개 페이지에 연결하지 못했습니다. 원문 사이트에서 확인해 주세요.")
    page = PublicPage()
    page.feed(html)
    return page


def google_original(url, final, content):
    host = (urlsplit(final).hostname or "").lower()
    if host != "google.com" and not host.endswith(".google.com") and not is_honeypot(final):
        return article_url(final)
    match = re.fullmatch(r"/(?:rss/)?(?:articles|read)/([A-Za-z0-9_-]+)", urlsplit(url).path)
    if match:
        page = PublicPage()
        page.feed(content)
        params = next((item for item in page.google if item["data-n-a-id"] == match[1]), None)
        if params and params["data-n-a-ts"].isdigit():
            # Google News' public article redirect protocol; no account or API key.
            context = [["X","X",["X","X"],None,None,1,1,"US:en",None,1,None,None,None,None,None,0,1],
                       "X","X",1,[1,1,1],1,1,None,0,0,None,0]
            inner = ["garturlreq", context, match[1], int(params["data-n-a-ts"]), params["data-n-a-sg"]]
            payload = urlencode({"f.req": json.dumps([[["Fbv4je",json.dumps(inner)]]])}).encode("utf-8")
            _, raw, _ = public_resource("https://news.google.com/_/DotsSplashUi/data/batchexecute?rpcids=Fbv4je",
                limit=200000, headers={**HEADERS,"Content-Type":"application/x-www-form-urlencoded;charset=UTF-8"},post_data=payload)
            text = raw.decode("utf-8",errors="replace")
            start = text.find("[")
            try:
                frames, _ = json.JSONDecoder().raw_decode(text,start)
                for frame in frames:
                    if isinstance(frame,list) and len(frame)>2 and frame[:2]==["wrb.fr","Fbv4je"] and isinstance(frame[2],str):
                        value=json.loads(frame[2])
                        if isinstance(value,list) and len(value)>1 and value[0]=="garturlres" and isinstance(value[1],str):
                            target=article_url(value[1])
                            target_host=(urlsplit(target).hostname or "").lower()
                            if target_host!="google.com" and not target_host.endswith(".google.com") and not is_honeypot(target):
                                return target
            except (ValueError,TypeError,IndexError):
                pass
    raise ValueError("중계 링크에서 언론사 원문 주소를 확인하지 못했습니다. 언론사 기사 주소를 직접 입력하세요.")


def resolve_article(url):
    page = read_public(detail_url(url))
    for link in page.links:
        if re.sub(r"\s+", "", link["text"]) not in ("원문보기", "원문열기"):
            continue
        target = urljoin(ORIGIN, link["attrs"].get("href", ""))
        try:
            target = article_url(target)
        except ValueError:
            continue
        if not is_honeypot(target):
            host = (urlsplit(target).hostname or "").lower()
            if host == "google.com" or host.endswith(".google.com"):
                final, content = public_page(target, headers=HEADERS)
                return google_original(target, final, content)
            return target
    raise ValueError("HONEYPOT 기사에서 원문 링크를 찾지 못했습니다. 언론사 원문 주소를 직접 입력하세요.")


class Catalog:
    def __init__(self):
        self.cache = {}
        self.lock = threading.Lock()
        self.origins = {}

    def resolve(self, url):
        key = detail_url(url)
        with self.lock:
            cached = self.origins.get(key)
            if cached and time.monotonic()-cached[0] < 300:
                return cached[1]
        target = resolve_article(key)
        with self.lock:
            if len(self.origins) >= 256:
                self.origins.pop(next(iter(self.origins)))
            self.origins[key] = (time.monotonic(), target)
        return target

    def resolve_many(self, articles, semaphore=None):
        if not isinstance(articles, list) or not 1 <= len(articles) <= 50:
            raise ValueError("한 번에 기사 1~50건을 선택하세요.")
        def resolve_one(raw):
            title = str(raw.get("title", ""))[:500]
            try:
                url = article_url(raw.get("url", ""))
                if is_honeypot(url):
                    if semaphore is not None:
                        with semaphore:
                            url = self.resolve(url)
                    else:
                        url = self.resolve(url)
                return {"url": url, "title": title}
            except (ValueError, OSError, http.client.HTTPException) as exc:
                return {"error": str(exc) or "원문 주소를 확인할 수 없습니다.", "title": title}
        if any(not isinstance(item, dict) for item in articles):
            raise ValueError("기사 목록을 확인하세요.")
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(resolve_one, articles))
        unique, seen, errors = [], set(), []
        for item in results:
            if "error" in item:
                errors.append(item)
            elif item["url"] not in seen:
                seen.add(item["url"])
                unique.append(item)
        return {"articles": unique, "errors": errors}

    def list(self, start, end, query="", page=1):
        if not isinstance(page, int) or not 1 <= page <= 200 or len(query) > 120:
            raise ValueError("검색어 또는 페이지 번호를 확인하세요.")
        query = re.sub(r"\s+", " ", query).strip()
        params = {"queryVersion": 2, "from": start, "to": end, "sort": "published_desc", "page": page}
        if query:
            params.update({"queryVersion": 2, "include[]": query})
        url = ORIGIN + "/blog/?" + urlencode(params)
        key = (start, end, query, page)
        with self.lock:
            now = time.monotonic()
            saved = self.cache.get(key)
            if saved and now-saved[0] < 300:
                return {**saved[1], "cached": True}
            try:
                document = read_public(url)
            except (OSError, http.client.HTTPException) as exc:
                raise ValueError("HONEYPOT 공개 목록에 연결하지 못했습니다. 잠시 후 다시 조회하거나 원문 링크를 직접 입력하세요.") from exc
            if not document.has_list:
                raise ValueError("HONEYPOT 목록 구조가 변경되어 자동 조회를 중단했습니다. 원문 링크는 직접 입력할 수 있습니다.")
            articles, seen, signatures = [], set(), set()
            for item in document.items:
                item = {key: re.sub(r"\s+", " ", value).strip() for key, value in item.items()}
                if (not re.search(r"[가-힣]", item["title"]) or not item["url"] or item["url"] in seen or
                        not item["published"] or not start <= item["published"][:10] <= end):
                    continue
                seen.add(item["url"])
                item["title"], item["source"] = catalog_publisher(item["title"], item["source"])
                signature = (re.sub(r"\s+", "", item["title"]), item["source"], item["published"])
                if item["source"] != "언론사 확인 필요" and signature in signatures:
                    continue
                signatures.add(signature)
                articles.append({**item, "title": item["title"][:500], "source": item["source"][:160]})
            result = {"articles": articles[:50], "page": page, "hasNext": document.has_next,
                      "source": url, "start": start, "end": end, "cached": False}
            if len(self.cache) >= 20:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = (time.monotonic(), result)
            return result
