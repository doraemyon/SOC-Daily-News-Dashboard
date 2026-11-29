"""Korean next-business-day scheduling with an official API and offline calendar."""
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import unquote, urlencode
from urllib.error import HTTPError
from urllib.request import urlopen
from xml.etree import ElementTree

DATA = Path(__file__).resolve().parent / "data"
KST = timezone(timedelta(hours=9))
DAY = timedelta(days=1)
API = "https://apis.data.go.kr/B090041/openapi/service/SpcdeInfoService/getRestDeInfo"
OFFLINE = {
    2026: {
        "01-01": "신정", "02-16": "설 연휴", "02-17": "설날", "02-18": "설 연휴",
        "03-01": "삼일절", "03-02": "삼일절 대체공휴일", "05-01": "노동절",
        "05-05": "어린이날", "05-24": "부처님오신날", "05-25": "부처님오신날 대체공휴일",
        "06-03": "전국동시지방선거", "06-06": "현충일", "07-17": "제헌절",
        "08-15": "광복절", "08-17": "광복절 대체공휴일", "09-24": "추석 연휴",
        "09-25": "추석", "09-26": "추석 연휴", "10-03": "개천절", "10-05": "개천절 대체공휴일",
        "10-09": "한글날", "12-25": "성탄절",
    },
    2027: {
        "01-01": "신정", "02-06": "설 연휴", "02-07": "설날", "02-08": "설 연휴",
        "02-09": "설 대체공휴일", "03-01": "삼일절", "05-01": "노동절",
        "05-03": "노동절 대체공휴일", "05-05": "어린이날", "05-13": "부처님오신날",
        "06-06": "현충일", "07-17": "제헌절", "07-19": "제헌절 대체공휴일",
        "08-15": "광복절", "08-16": "광복절 대체공휴일", "09-14": "추석 연휴",
        "09-15": "추석", "09-16": "추석 연휴", "10-03": "개천절",
        "10-04": "개천절 대체공휴일", "10-09": "한글날", "10-11": "한글날 대체공휴일",
        "12-25": "성탄절", "12-27": "성탄절 대체공휴일",
    },
}


def read_data(name, default):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def save_data(name, value):
    DATA.mkdir(exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=DATA, delete=False) as f:
            temporary = Path(f.name)
            json.dump(value, f, ensure_ascii=False, indent=2)
        os.replace(temporary, DATA / name)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def valid_date(value):
    try:
        day = date.fromisoformat(value)
        if day.isoformat() == value and 2000 <= day.year <= 2099:
            return day
    except (TypeError, ValueError):
        pass
    raise ValueError("날짜는 YYYY-MM-DD 형식으로 입력하세요.")


def today():
    return datetime.now(KST).date()


def api_year(year, key):
    query = urlencode({"serviceKey": unquote(key.strip()), "solYear": year, "numOfRows": 100, "pageNo": 1})
    try:
        with urlopen(API + "?" + query, timeout=7) as response:
            root = ElementTree.fromstring(response.read(1_000_000))
        if root.findtext("./header/resultCode") not in ("00", "0000"):
            raise ValueError
        items = root.findall("./body/items/item")
        if not items or int(root.findtext("./body/totalCount", "0")) > len(items):
            raise ValueError
        holidays = {}
        for item in items:
            if item.findtext("isHoliday") == "Y":
                stamp = item.findtext("locdate", "")
                if len(stamp) == 8:
                    iso = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}"
                    if valid_date(iso).year == year:
                        holidays[iso] = item.findtext("dateName") or "공휴일"
        if not holidays:
            raise ValueError
        return holidays
    except HTTPError as exc:
        try:
            error = ElementTree.fromstring(exc.read(100_000))
            code = error.findtext(".//returnReasonCode")
        except (OSError, ElementTree.ParseError):
            code = None
        if code == "30":
            raise ValueError(
                "등록되지 않은 인증키입니다(오류 30). 한국천문연구원 특일 정보 활용신청 승인 상태와 인증키를 확인하세요."
            ) from None
        raise ValueError("공휴일 API가 요청을 거절했습니다. 인증키와 연결 상태를 확인하세요.") from None
    except (ValueError, OSError, ElementTree.ParseError) as exc:
        raise ValueError("천문연구원 API를 조회하지 못했습니다. 서비스 키와 사내 인터넷 연결을 확인하세요.") from exc


def refresh(year, key):
    holidays = api_year(year, key)
    snapshot = read_data("holidays.json", {})
    snapshot[str(year)] = {"updated": today().isoformat(), "days": holidays}
    save_data("holidays.json", snapshot)


def two_years_after(day):
    try:
        return day.replace(year=day.year + 2)
    except ValueError:
        return day.replace(year=day.year + 2, day=28)


def api_status(settings=None):
    if settings is None:
        settings = read_data("calendar_api.json", {})
    expires = settings.get("expiresOn", "")
    expired = bool(expires and today() > valid_date(expires))
    return {
        "configured": bool(settings.get("serviceKey") or os.getenv("KASI_SERVICE_KEY")),
        "checked": settings.get("checked", ""),
        "issuedOn": settings.get("issuedOn", ""),
        "expiresOn": expires, "expired": expired,
        "error": "공휴일 API 인증키의 활용기간이 만료되었습니다. 연장 또는 새 키 재등록이 필요합니다."
                 if expired else settings.get("error", ""),
    }


def sync_for_anchor(anchor, supplied_key="", force=False, issued_on="", expires_on=""):
    settings = read_data("calendar_api.json", {})
    key = supplied_key.strip() or settings.get("serviceKey") or os.getenv("KASI_SERVICE_KEY", "")
    if not key:
        if force:
            raise ValueError("공공데이터포털 일반 인증키를 입력하세요.")
        return api_status()
    changed_key = bool(supplied_key and supplied_key.strip() != settings.get("serviceKey"))
    if changed_key:
        settings = {"serviceKey": supplied_key.strip()}
    if issued_on or changed_key:
        issued = valid_date(issued_on) if issued_on else today()
        settings["issuedOn"] = issued.isoformat()
        settings["expiresOn"] = two_years_after(issued).isoformat()
    if expires_on:
        settings["expiresOn"] = valid_date(expires_on).isoformat()
    if settings.get("issuedOn") and settings.get("expiresOn") and settings["expiresOn"] < settings["issuedOn"]:
        raise ValueError("만료일은 발급일 이후로 지정하세요.")
    if api_status(settings)["expired"]:
        save_data("calendar_api.json", settings)
        return api_status(settings)
    attempts = settings.get("attempts", {})
    snapshot = read_data("holidays.json", {})
    years = {anchor.year, (anchor - timedelta(days=14)).year, (anchor + timedelta(days=14)).year}
    checked = today().isoformat()
    errors = []
    attempted = False
    for year in sorted(years, key=lambda value: (value != anchor.year, value)):
        stamp = str(year)
        if not force and not changed_key and (
            snapshot.get(stamp, {}).get("updated") == checked or attempts.get(stamp) == checked
        ):
            continue
        attempted = True
        attempts[stamp] = checked
        try:
            refresh(year, key)
        except ValueError as exc:
            if changed_key and year == anchor.year:
                raise ValueError(str(exc)) from None
            errors.append(f"{year}년 {exc}")
    if attempted:
        settings.update(
            attempts=attempts, checked=checked,
            error=" ".join(errors) + " 저장된 달력으로 계산합니다." if errors else "",
        )
        save_data("calendar_api.json", settings)
    return api_status()


def plan(anchor):
    live = read_data("holidays.json", {})
    overrides = read_data("closed_days.json", {})
    sources = {}

    def holiday(day):
        stamp = day.isoformat()
        bundled = OFFLINE.get(day.year, {})
        now = live.get(str(day.year), {})
        sources[day.year] = (
            f"{day.year}년 천문연구원 API · {now['updated']} 조회" if now
            else f"{day.year}년 기본 공휴일" if bundled else f"{day.year}년 공휴일 자료 없음"
        )
        holidays = now.get("days", {}) if now else {
            f"{day.year}-{month_day}": label for month_day, label in bundled.items()
        }
        return overrides.get(stamp) or holidays.get(stamp)

    def closed(day):
        return holiday(day) or ("토요일" if day.weekday() == 5 else "일요일" if day.weekday() == 6 else "")

    dispatch = anchor + DAY
    while closed(dispatch):
        dispatch += DAY
    start = dispatch - DAY
    while closed(start):
        start -= DAY
    window = []
    day = start
    while day < dispatch:
        window.append({"date": day.isoformat(), "reason": closed(day)})
        day += DAY
    return {
        "anchor": anchor.isoformat(), "dispatch": dispatch.isoformat(), "window": window,
        "sources": list(sources.values()),
        "unknown": [year for year in sources if year not in OFFLINE and str(year) not in live],
        "anchorClosed": closed(anchor),
    }
