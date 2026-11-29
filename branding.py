"""Local report appearance settings and a replaceable logo; no font downloads."""
import json
from pathlib import Path
from news import image_dimensions

ROOT = Path(__file__).resolve().parent
DEFAULTS = {"organization": "NEWSROOM", "author": "뉴스 클리핑 담당자", "font": "맑은 고딕", "logo": "assets/logo.png"}


def report_settings():
    path = ROOT / "report_settings.json"
    custom = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    if not isinstance(custom, dict):
        raise ValueError("report_settings.json 내용을 확인하세요.")
    settings = {**DEFAULTS, **custom}
    for key in DEFAULTS:
        value = settings[key]
        if not isinstance(value, str) or len(value) > (240 if key == "logo" else 100) or any(ord(c) < 32 for c in value):
            raise ValueError(f"report_settings.json의 {key} 값을 확인하세요.")
        settings[key] = value.strip()
    if not settings["font"]:
        settings["font"] = DEFAULTS["font"]
    return settings


def report_logo(settings):
    if not settings["logo"]:
        return None
    folder = (ROOT / "assets").resolve()
    path = (ROOT / settings["logo"]).resolve()
    if not path.is_relative_to(folder) or not path.is_file() or path.stat().st_size > 8_000_000:
        raise ValueError("assets 폴더 안의 로고 이미지 파일을 확인하세요. 최대 8MB입니다.")
    data = path.read_bytes()
    extension, width, height = image_dimensions(data)
    if not width or not height or width * height > 35_000_000:
        raise ValueError("로고 이미지 크기를 확인하세요.")
    return {"data": data, "extension": extension, "width": width, "height": height}
