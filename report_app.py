"""Local news clipping dashboard. Run with Python 3.10+; no pip packages."""
import argparse
import hashlib
import json
import re
import socket
import threading
import traceback
import webbrowser
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
from uuid import uuid4

import calendar_kr as calendar
from branding import report_settings, report_logo, save_settings
from content_extract import VERSION as EXTRACTOR_VERSION, topical_photo, UNRELATED_PHOTO
from news import (
    article_url, article_summary, cached_article_image, clean_article_body, display_published,
    content_fingerprint, indicators, is_article_image, parse_input, read_article, remove_indicators, publisher_name,
)
from word_report import build_docx, notepad_word_text
from honeypot import Catalog, is_honeypot

ROOT = Path(__file__).resolve().parent
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/dashboard.css": ("dashboard.css", "text/css; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
}
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
LIMITS = {"title": 500, "press": 160, "published": 45, "summary": 1000, "body": 50_000}
FIELD_LABELS = {"title": "제목", "press": "언론사", "published": "게시일", "body": "본문"}


def string(value, limit):
    if not isinstance(value, str):
        raise ValueError("입력 내용을 확인하세요.")
    value = value.strip()
    if len(value) > limit:
        raise ValueError("입력이 너무 깁니다. 기사 편집에서 필요한 내용만 남겨 주세요.")
    return value


def clean_draft(data):
    articles = data.get("articles", [])
    if not isinstance(articles, list) or len(articles) > 100:
        raise ValueError("발송일당 100건까지 담을 수 있습니다.")
    cleaned = []
    seen = set()
    for raw in articles:
        if not isinstance(raw, dict):
            raise ValueError("기사 목록을 확인하세요.")
        identifier = raw.get("id")
        language = raw.get("language", "ko")
        if language == "en":
            continue
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-f0-9-]{36}", identifier):
            raise ValueError("기사 목록을 다시 열어 주세요.")
        if identifier in seen or language != "ko":
            raise ValueError("기사 목록을 확인하세요.")
        seen.add(identifier)
        item = {name: string(raw.get(name, ""), size) for name, size in LIMITS.items()}
        item["title"] = unescape(item["title"])
        source_url = string(raw.get("resolved") or raw.get("url") or "", 4000)
        item["press"] = publisher_name(source_url, item["press"])
        item["body"] = clean_article_body(item["body"], source_url, item["press"])
        item["summary"] = clean_article_body(item["summary"], source_url, item["press"])
        item["published"] = display_published(item["published"]) or item["published"]
        images = raw.get("images", [])
        if not isinstance(images, list) or len(images) > 30:
            raise ValueError("기사 사진 목록을 확인하세요.")
        item["images"] = [
            {"url": article_url(string(image.get("url", ""), 4000)),
             "caption": string(image.get("caption", ""), 1000)}
            for image in images if isinstance(image, dict) and is_article_image(string(image.get("url", ""), 4000))
            and not UNRELATED_PHOTO.search(string(image.get("caption", ""),1000))
        ]
        for key in ("url", "resolved"):
            value = string(raw.get(key, ""), 4000)
            item[key] = article_url(value) if value else ""
        discovery = raw.get("discoveryUrl", "")
        if item["url"] and is_honeypot(item["url"]):
            if item["resolved"] and not is_honeypot(item["resolved"]):
                item["url"] = item["resolved"]
            else:
                discovery = item["url"]
                item["url"] = item["resolved"] = ""
        if discovery and not item["url"]:
            discovery = article_url(string(discovery, 4000))
            if is_honeypot(discovery):
                item["discoveryUrl"] = discovery
        extraction = raw.get("extraction", {})
        if isinstance(extraction, dict) and extraction.get("version") == EXTRACTOR_VERSION and re.fullmatch(r"[a-f0-9]{64}", str(extraction.get("fingerprint", ""))):
            warnings = extraction.get("warnings", [])
            if not isinstance(warnings, list) or len(warnings) > 8:
                raise ValueError("본문 검토 정보를 확인하세요.")
            item["extraction"] = {"version": EXTRACTOR_VERSION, "fingerprint": extraction["fingerprint"],
                                  "method": string(extraction.get("method", ""), 30),
                                  "warnings": [string(warning, 240) for warning in warnings]}
        cleaned.append({**item, "id": identifier, "language": language})
    return {"articles": cleaned}


def save_draft(dispatch, draft):
    name = f"draft-{dispatch}.json"
    previous = calendar.read_data(name, {})
    if any(isinstance(item, dict) and (item.get("language") == "en" or is_honeypot(item.get("url", "")))
           for item in previous.get("articles", [])):
        backup = calendar.DATA / "backups" / (f"before-korean-only-{dispatch}-" + uuid4().hex + ".json")
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_text(json.dumps(previous, ensure_ascii=False, indent=2), encoding="utf-8")
    calendar.save_data(name, draft)


def review(draft, plan, include_images=False):
    included = draft["articles"]
    missing = []
    if not included:
        missing.append({"message": "기사를 한 건 이상 추가하세요."})
    findings = []
    for item in included:
        title = item["title"] or item["url"] or "제목 없는 기사"
        fields = [label for key, label in FIELD_LABELS.items() if not item[key]]
        if item["published"] and not display_published(item["published"]):
            fields.append("게시 시각(YYYY-MM-DD HH:MM)")
        if fields:
            missing.append({"id": item["id"], "message": f"{title} · {', '.join(fields)} 입력 필요"})
        content = {**item}
        if not content["summary"] and content["body"]:
            content["summary"] = article_summary(content["body"])
        for match in indicators(content):
            findings.append({"id": item["id"], "title": title, **match})
        for image in item.get("images", []) if include_images else []:
            for match in indicators({"body": image["caption"]}):
                findings.append({"id": item["id"], "title": title, **match, "field": "caption"})
        item["summary"] = content["summary"]
    receipt = hashlib.sha256(json.dumps(
        {"draft": draft, "plan": plan, "includeImages": include_images}, ensure_ascii=False, sort_keys=True
    ).encode()).hexdigest()
    return included, missing, findings, receipt


class Server(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.address = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.address
        self.guard = threading.Lock()
        self.downloads = {}
        self.public_requests = threading.BoundedSemaphore(4)
        self.photo_checks = {}
        self.honeypot = Catalog()


class Handler(BaseHTTPRequestHandler):
    def write(self, payload, kind, status=200, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if filename:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(filename))
        self.end_headers()
        self.wfile.write(payload)

    def answer(self, data, status=200):
        self.write(json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def allowed(self, path):
        if self.headers.get("Host") != self.server.address:
            return False
        if not path.startswith("/api/"):
            return True
        if path == "/api/report-logo" and self.command == "GET" and self.headers.get("Sec-Fetch-Site") == "same-origin":
            return self.headers.get("Origin") in (None, self.server.origin)
        return (
            self.headers.get("X-Report-Client") == "dashboard"
            and self.headers.get("Origin") in (None, self.server.origin)
            and self.headers.get("Sec-Fetch-Site") in (None, "same-origin")
        )

    def do_GET(self):
        url = urlsplit(self.path)
        if not self.allowed(url.path):
            return self.answer({"error": "로컬 대시보드에서 다시 열어 주세요."}, 403)
        try:
            if url.path in STATIC:
                name, kind = STATIC[url.path]
                return self.write((ROOT / name).read_bytes(), kind)
            if url.path == "/api/report-settings":
                return self.answer(report_settings())
            if url.path == "/api/report-logo":
                logo = report_logo(report_settings())
                return self.write(logo["data"], "image/" + logo["extension"]) if logo else self.write(b"", "image/png", 204)
            if url.path == "/api/plan":
                value = parse_qs(url.query).get("date", [None])[0]
                anchor = calendar.valid_date(value) if value else calendar.today()
                with self.server.guard:
                    status = calendar.sync_for_anchor(anchor)
                    plan = calendar.plan(anchor)
                    draft = clean_draft(calendar.read_data(f"draft-{plan['dispatch']}.json", {"articles": [], "selected": None}))
                return self.answer({"plan": plan, "draft": draft, "today": calendar.today().isoformat(),
                                    "calendar": status})
            if url.path == "/api/calendar":
                return self.answer({"closed": calendar.read_data("closed_days.json", {}),
                                    "calendar": calendar.api_status()})
            if url.path == "/api/honeypot":
                query = parse_qs(url.query)
                anchor = calendar.valid_date(query.get("date", [None])[0])
                with self.server.guard:
                    plan = calendar.plan(anchor)
                with self.server.public_requests:
                    listing = self.server.honeypot.list(plan["window"][0]["date"], plan["window"][-1]["date"],
                                                       query.get("q", [""])[0], int(query.get("page", ["1"])[0]))
                return self.answer(listing)
            if url.path.startswith("/download/"):
                parts = url.path.split("/")
                if len(parts) == 4:
                    with self.server.guard:
                        artifact = self.server.downloads.get(parts[2], {}).get(parts[3])
                    if artifact:
                        name, kind, content = artifact
                        return self.write(content, kind, filename=name)
                return self.answer({"error": "다운로드가 만료되었습니다. 대시보드에서 다시 생성하세요."}, 404)
        except ValueError as exc:
            return self.answer({"error": str(exc)}, 400)
        except OSError:
            return self.answer({"error": "폴더의 파일을 읽을 수 없습니다."}, 500)
        self.answer({"error": "요청한 항목이 없습니다."}, 404)

    def do_POST(self):
        path = urlsplit(self.path).path
        if not path.startswith("/api/") or not self.allowed(path):
            return self.answer({"error": "로컬 대시보드에서 다시 열어 주세요."}, 403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 20_000_000 or self.headers.get_content_type() != "application/json":
                raise ValueError("입력 형식 또는 크기를 확인하세요.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("입력 형식을 확인하세요.")
            if path == "/api/report-settings":
                with self.server.guard:
                    settings = save_settings(data)
                return self.answer({"settings": settings, "message": "저장했습니다. 다음 보고서 생성부터 적용됩니다."})
            if path == "/api/parse":
                return self.answer(self.server.honeypot.resolve_many(parse_input(string(data.get("text", ""), 200_000)), self.server.public_requests))
            if path == "/api/honeypot/resolve":
                return self.answer(self.server.honeypot.resolve_many(data.get("articles"), self.server.public_requests))
            if path == "/api/article":
                with self.server.public_requests:
                    return self.answer(read_article(article_url(data.get("url"))))
            if path == "/api/calendar":
                anchor = calendar.valid_date(data.get("date"))
                key = string(data.get("key", ""), 512)
                issued_on = string(data.get("issuedOn", ""), 10)
                expires_on = string(data.get("expiresOn", ""), 10)
                with self.server.guard:
                    status = calendar.sync_for_anchor(anchor, key, force=True,
                                                       issued_on=issued_on, expires_on=expires_on)
                return self.answer({"message": "공휴일을 확인했습니다.", "warning": status["error"]})
            if path == "/api/closures":
                closed = {}
                for line in string(data.get("text", ""), 8000).splitlines():
                    if line.strip():
                        value, _, label = line.strip().partition(" ")
                        closed[calendar.valid_date(value).isoformat()] = label.strip()[:60] or "회사 휴무"
                with self.server.guard:
                    calendar.save_data("closed_days.json", closed)
                return self.answer({"message": "추가 휴무일을 저장했습니다."})
            if path in ("/api/draft", "/api/review", "/api/export", "/api/remove-indicators", "/api/word-text"):
                return self.workflow(path, data)
            self.answer({"error": "요청한 항목이 없습니다."}, 404)
        except ValueError as exc:
            self.answer({"error": str(exc)}, 400)
        except Exception:
            traceback.print_exc()
            self.answer({"error": "작업을 완료하지 못했습니다. 파일과 연결 상태를 확인하세요."}, 500)

    def workflow(self, path, data):
        anchor = calendar.valid_date(data.get("anchor"))
        draft = clean_draft(data)
        with self.server.guard:
            plan = calendar.plan(anchor)
            dispatch = plan["dispatch"]
            if dispatch != data.get("dispatch"):
                raise ValueError("공휴일 정보가 바뀌었습니다. 기준일을 다시 선택하세요.")
            if path == "/api/draft":
                save_draft(dispatch, draft)
                return self.answer({"ok": True, "draft": draft})
            if data.get("scope", "ko") != "ko":
                raise ValueError("일일 뉴스 클리핑 보고서만 생성할 수 있습니다.")
            include_images = data.get("includeImages") is True
            articles, missing, found, receipt = review(draft, plan, include_images)
            if path == "/api/remove-indicators":
                count = sum(remove_indicators(item) for item in articles)
                save_draft(dispatch, draft)
                return self.answer({"draft": draft, "removed": count})
            if path == "/api/review":
                return self.answer({"missing": missing, "indicators": found, "receipt": receipt,
                                    "count": len(articles)})
            if missing or receipt != data.get("receipt") or data.get("confirmed") is not True:
                raise ValueError("발송일을 확인하고 입력 누락을 해결한 뒤 다시 검토하세요.")
            if found and data.get("indicatorsConfirmed") is not True:
                raise ValueError("의심 IoC를 그대로 포함하려면 검토 화면의 IoC 확인 항목에 표시하세요.")
            if plan["unknown"] and data.get("calendarConfirmed") is not True:
                raise ValueError("공휴일을 확인한 뒤 검토 화면에서 확인 표시를 해 주세요.")
            dispatch_day = calendar.valid_date(dispatch)
            name_ko = f"일일 뉴스 클리핑({dispatch}).docx"
            image_warnings = []
            for item in articles:
                item["_pictures"] = []
                if include_images:
                    item["images"] = self.related_photos(item)
                for image in item.get("images", []) if include_images else []:
                    try:
                        item["_pictures"].append(cached_article_image(image, calendar.DATA / "images"))
                    except Exception:
                        image_warnings.append(item["title"])
            generated = {"ko": (name_ko, WORD, build_docx(articles, dispatch_day))}
            if path == "/api/word-text":
                filename, _, document = generated["ko"]
                text, compact = notepad_word_text(document)
                return self.answer({"text": text, "filename": filename.removesuffix(".docx") + ".xml",
                                    "compact": compact, "embeddedFonts": False,
                                    "characters": len(text), "textBytes": len(text.encode("utf-8")),
                                    "imageWarnings": list(dict.fromkeys(image_warnings))})
            token = uuid4().hex
            while len(self.server.downloads) >= 2:
                del self.server.downloads[next(iter(self.server.downloads))]
            self.server.downloads[token] = generated
            for item in articles:
                item.pop("_pictures", None)
            save_draft(dispatch, draft)
            return self.answer({"token": token, "files": list(generated),
                                "imageWarnings": list(dict.fromkeys(image_warnings))})

    def related_photos(self, article):
        images=article.get("images",[])
        if not images:
            return []
        evidence=article.get("extraction",{})
        if evidence.get("version")==EXTRACTOR_VERSION and evidence.get("fingerprint")==content_fingerprint(article):
            return images
        source=article.get("resolved") or article.get("url")
        if source:
            key=(source,calendar.today().isoformat())
            if key not in self.server.photo_checks:
                with self.server.public_requests:
                    fetched=read_article(source)
                if len(self.server.photo_checks)>=128:
                    self.server.photo_checks.pop(next(iter(self.server.photo_checks)))
                self.server.photo_checks[key]=fetched.get("images",[]) if not fetched.get("error") else []
            verified={image["url"]:image for image in self.server.photo_checks[key]}
            return [verified[image["url"]] for image in images if image["url"] in verified]
        text=article.get("title","")+"\n"+article.get("body","")
        return [image for image in images if topical_photo(image.get("caption",""),text,image["url"],article.get("press",""))]

    def log_message(self, *_args):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    try:
        server = Server(args.port)
    except OSError:
        parser.exit(1, f"포트 {args.port}를 열 수 없습니다. 이미 열려 있으면 http://127.0.0.1:{args.port}를 사용하세요.\n")
    print(f"뉴스 클리핑 대시보드  {server.origin}", flush=True)
    print("이 창을 닫으면 대시보드가 종료됩니다.", flush=True)
    if not args.no_browser:
        webbrowser.open(server.origin)
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
