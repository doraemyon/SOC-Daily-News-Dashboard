# 운영·배포 안내

**SOC Daily News Dashboard · 일반판 v1.0.4 · 2026-12-08**

공개 저장소와 배포 ZIP을 받아 처음 실행하거나, 조직에 맞게 설정하고 다음 담당자에게 전달할 때 참고하는 문서입니다. 공휴일 API 키와 개인 작업 데이터는 각 PC에서 관리합니다.

## 실행용 ZIP과 환경

[릴리스의 Assets](https://github.com/doraemyon/SOC-Daily-News-Dashboard/releases/latest)에서 **`SOC-Daily-News-Dashboard.zip`**을 받습니다. 같은 릴리스의 `SHA256SUMS.txt`에는 파일을 대조할 SHA-256이 있습니다. GitHub의 `Source code (zip)`은 개발용 소스 전체를 받을 때 사용합니다.

ZIP을 모두 풀고 Windows에서 **보고서 생성기.bat**을 실행합니다. Python 3.10 이상과 최신 브라우저가 필요하며, ZIP에는 Python·Microsoft Word 설치 파일을 포함하지 않습니다. 별도 pip 패키지나 AI API 키는 필요하지 않습니다. macOS·Linux에서는 `python3 -B report_app.py`를 사용합니다.

처음 실행한 뒤 **사용 안내 → 보고서 설정**에서 작성자·문서 글꼴·표지 로고를 설정합니다. 기본은 맑은 고딕과 직접 제작한 YOUR LOGO 이미지입니다. 글꼴 파일은 배포본·DOCX·Word XML에 삽입하지 않으므로 문서를 여는 PC에도 지정한 글꼴이 필요합니다. 공휴일 자동 갱신은 각자의 키를 **공휴일 설정**에 등록합니다.

다운로드 파일을 확인하려면 PowerShell에서 다음 명령을 실행해 `SHA256SUMS.txt`와 비교합니다.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath '.\SOC-Daily-News-Dashboard.zip'
```

## 프로젝트 구성

| 파일 | 역할 |
| --- | --- |
| index.html / dashboard.css / dashboard.js | 대시보드, 편집·확인·다운로드 |
| report_app.py | 루프백 HTTP 서버와 로컬 API |
| calendar_kr.py | 공휴일·휴무·다음 영업일 및 기사 범위 계산 |
| news.py / content_extract.py / publishers.py | 기사 요청·본문 정리·발행사명 확인 |
| honeypot.py | 공개 목록과 언론사 원문 주소 확인 |
| word_report.py | OOXML 보고서, 기사별 표, Word XML 텍스트 |
| branding.py / report_settings.json | 시스템 글꼴·작성자·교체 가능한 로고 |

이 배포본은 **로컬 Python 앱**입니다. 브라우저와 서버는 같은 PC의 `127.0.0.1`에서 통신합니다. GitHub는 소스와 ZIP 배포에 사용하며, 별도의 웹 호스팅 서비스나 사용자 로그인 서버는 포함하지 않습니다.

## 개발과 공개 배포

```powershell
python -B report_app.py
python -B -m unittest discover -s tests
python -B tools/check_template.py
python -B tools/package_release.py
python -B tools/check_release.py
```

배포 ZIP은 지정 파일만 `dist/SOC-Daily-News-Dashboard.zip`으로 묶으며 `SHA256SUMS.txt`를 함께 만듭니다. 개발용 `tests`·`tools`, 실제 키·초안·추가 휴무일·사용자 로고·이미지 캐시·생성 문서를 넣지 않습니다. 배포 검사는 허용된 구성과 기본 설정, 기업 전용 자산·개인 데이터 제외, 상대 경로 문서 링크를 확인합니다. GitHub Release에는 ZIP과 체크섬 파일을 올립니다.

`template.docx`가 기준 양식이며 로고·글꼴·작성자 외의 표지·문단·표·페이지 배치를 유지합니다. `tools/check_template.py`로 배치 기준을 확인합니다. 사용자가 로고를 교체할 때 양식을 다시 만들 필요는 없습니다. 설명 이미지는 예시 기사와 기본 설정으로 촬영합니다.

## 공휴일 인증키와 오프라인 계산

공휴일 API는 한국천문연구원 특일 정보의 `https://apis.data.go.kr/B090041/openapi/service/SpcdeInfoService/getRestDeInfo`를 사용합니다. 각 사용자가 자기 키와 활용 기간을 등록합니다. 만료 안내 후에도 저장된 달력은 계속 사용할 수 있습니다.

`data/calendar_api.example.json`은 값이 비어 있는 설정 예시입니다. 실제 키는 대시보드에서 등록하면 `data/calendar_api.json`에 저장하며 공개 Git과 ZIP에서 제외합니다. 프로그램 폴더 전체를 다른 사람에게 전달할 때는 이 로컬 파일과 개인 초안·설정을 구분하세요.

키 없이도 동봉된 2026~2027년 공휴일 자료로 계산합니다. 이후 지정되는 임시공휴일이나 다른 연도의 자료는 API 갱신 또는 수동 확인이 필요하며, 조직별 휴무일은 화면에서 추가합니다. 같은 발송일로 계산되는 기준일은 하나의 기사 초안을 공유합니다.

## 통신과 저장 위치

| 대상 | 용도 |
| --- | --- |
| `http://127.0.0.1:8766` | 같은 PC의 브라우저와 Python 서버 간 통신 |
| `apis.data.go.kr` | 공휴일 인증키·연도 조건으로 공식 달력 조회 |
| `honeypot.co.kr` | 사용자 요청에 따른 공개 기사 목록과 원문 링크 확인 |
| 선택한 언론사 원문·리다이렉트 주소 | 기사 제목·게시 시각·언론사·본문 수집 |
| 선택한 사진 호스트 | 사진 포함을 켠 경우 기사 사진 다운로드. 기본은 사진 제외 |

HONEYPOT 공개 HTML은 사용자 요청 시 한 페이지씩 읽고 5분 동안 캐시합니다. 선택한 상세 페이지에서 원문 링크를 가져옵니다. 로그인·내부 API·보관함 동기화는 사용하지 않습니다. 원문이 CAPTCHA·로그인·요청 제한으로 차단되면 오류를 표시합니다.

기사 수집과 공휴일 갱신에는 인터넷이 필요합니다. 직접 입력하거나 저장해 둔 기사와 달력으로 문서를 생성하고, 받은 Word XML을 Word에서 여는 작업은 오프라인에서도 가능합니다. 보고서는 브라우저 다운로드 위치에 저장하며 메일은 사용자가 직접 발송합니다.

| 저장 경로 | 내용 |
| --- | --- |
| `data/draft-발송일.json` | 날짜별 기사 초안 |
| `data/calendar_api.json` | 등록한 공휴일 키와 활용기간 |
| `data/holidays.json` | 저장된 공휴일 자료 |
| `data/closed_days.json` | 조직별 추가 휴무일 |
| `data/report_settings.json` | 사용자 작성자·글꼴·로고 설정 |
| `assets/user-logo.*` | 대시보드에서 업로드한 사용자 로고 |
| `data/images/` | 기사 사진 캐시 |

## 업데이트와 PC 이전

1. 실행 중인 콘솔을 정상 종료하고 기존 폴더를 보관용으로 복사합니다.
2. 새 ZIP은 **다른 새 폴더**에 압축을 풉니다. 새 배포본의 기본 `data`를 기존 작업 폴더에 통째로 덮어쓰지 않습니다.
3. 이어서 사용할 `data/draft-*.json`, `data/report_settings.json`, `data/closed_days.json`과 사진 캐시를 필요한 만큼 새 폴더로 옮깁니다. 인증키도 이어 쓸 경우 `data/calendar_api.json`을 옮기거나 화면에서 등록합니다.
4. 업로드한 로고를 쓰고 있었다면 설정 파일뿐 아니라 해당 `assets/user-logo.*` 파일도 함께 옮깁니다. 기본 `assets/logo.png`를 직접 교체했다면 그 이미지도 옮깁니다.
5. 새 BAT를 실행해 작성자·글꼴·로고·공휴일 상태·발송일과 초안을 확인합니다. 한 PC에서 바꾼 키·설정은 다른 PC에 자동으로 전달되지 않습니다.

설정과 초안은 폴더 단위로 저장됩니다. 개인별로 독립적으로 사용하려면 폴더를 따로 두세요. 다음 담당자에게 공개 배포 ZIP만 전달하면 기존 담당자의 초안은 넘어가지 않으므로, 업무 인수인계에 필요한 자료는 별도로 전달합니다.

## Word와 텍스트 이동

Windows에서는 Python 3.10 이상과 일반 브라우저를 사용합니다. Word가 없어도 DOCX를 생성하며 표의 페이지 하단을 정밀 보정하려면 설치형 Microsoft Word가 필요합니다. 다른 환경에서는 최소 높이를 적용합니다. 수신 PC의 Word는 인터넷 없이 Word XML을 열어 DOCX로 저장할 수 있으며 같은 글꼴을 사용해야 배치가 일치합니다.
