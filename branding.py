"""Local report appearance settings and a replaceable logo; no font downloads."""
import base64
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import calendar_kr as calendar
from news import image_dimensions

ROOT = Path(__file__).resolve().parent
DEFAULTS = {"author": "뉴스 클리핑 담당자", "font": "맑은 고딕", "logo": "assets/logo.png"}


def report_settings():
    path = ROOT / "report_settings.json"
    custom = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    if not isinstance(custom, dict):
        raise ValueError("report_settings.json 내용을 확인하세요.")
    local = calendar.read_data("report_settings.json", {})
    if not isinstance(local, dict):
        raise ValueError("보고서 설정 파일을 확인하세요.")
    return validate_settings({**DEFAULTS, **custom, **local})


def validate_settings(values):
    settings = {key: values.get(key, value) for key, value in DEFAULTS.items()}
    for key in DEFAULTS:
        value = settings[key]
        if not isinstance(value, str) or len(value) > (240 if key == "logo" else 100) or any(ord(c) < 32 for c in value):
            raise ValueError(f"report_settings.json의 {key} 값을 확인하세요.")
        settings[key] = value.strip()
    if not settings["font"]:
        settings["font"] = DEFAULTS["font"]
    return settings


def save_settings(values):
    current = report_settings()
    settings = validate_settings({**current, "author": values.get("author"), "font": values.get("font"),
                                  "logo": (current["logo"] or DEFAULTS["logo"]) if values.get("useLogo") is True else ""})
    upload = values.get("logoData", "")
    if upload and settings["logo"]:
        if not isinstance(upload, str) or len(upload) > 11_000_000:
            raise ValueError("로고는 8MB 이하 이미지로 선택하세요.")
        try:
            data = base64.b64decode(upload.split(",", 1)[-1], validate=True)
        except ValueError as exc:
            raise ValueError("로고 이미지 파일을 다시 선택하세요.") from exc
        image = validate_logo(data)
        settings["logo"] = f"assets/user-logo.{image['extension']}"
        folder = ROOT / "assets"
        folder.mkdir(exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(dir=folder, delete=False) as file:
                temporary = Path(file.name)
                file.write(data)
            os.replace(temporary, ROOT / settings["logo"])
        finally:
            if temporary: temporary.unlink(missing_ok=True)
    report_logo(settings)
    calendar.save_data("report_settings.json", settings)
    return settings


def validate_logo(data):
    if len(data) > 8_000_000:
        raise ValueError("로고는 8MB 이하 이미지로 선택하세요.")
    extension, width, height = image_dimensions(data)
    if not width or not height or width * height > 35_000_000:
        raise ValueError("로고 이미지 크기를 확인하세요.")
    return {"data": data, "extension": extension, "width": width, "height": height}


def report_logo(settings):
    if not settings["logo"]:
        return None
    folder = (ROOT / "assets").resolve()
    path = (ROOT / settings["logo"]).resolve()
    if not path.is_relative_to(folder) or not path.is_file() or path.stat().st_size > 8_000_000:
        raise ValueError("assets 폴더 안의 로고 이미지 파일을 확인하세요. 최대 8MB입니다.")
    data = path.read_bytes()
    return validate_logo(data)
