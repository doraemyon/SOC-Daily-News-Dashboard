# 구성 및 배포

| 파일 | 역할 |
| --- | --- |
| index.html / dashboard.css / dashboard.js | 대시보드, 편집·확인·다운로드 |
| report_app.py | 루프백 HTTP 서버와 로컬 API |
| calendar_kr.py | 공휴일·휴무·다음 영업일 및 기사 범위 계산 |
| news.py / content_extract.py / publishers.py | 기사 요청·본문 정리·발행사명 확인 |
| honeypot.py | 공개 목록과 언론사 원문 주소 확인 |
| word_report.py | OOXML 보고서, 기사별 표, Word XML 텍스트 |
| branding.py / report_settings.json | 시스템 글꼴·작성자·교체 가능한 로고 |

이 프로젝트는 **로컬 Python 앱**입니다. GitHub는 소스와 Release ZIP 배포에 사용하며, GitHub Pages만으로 Python 기사 수집과 문서 생성을 실행할 수 없습니다.

```powershell
python -B report_app.py
python -B -m unittest discover -s tests
python -B tools/package_release.py
```

배포 ZIP은 지정 파일만 포함합니다. `.gitignore`와 배포 도구는 실제 키·기사 초안·이미지 캐시·생성 문서를 제외합니다. `template.docx`가 기준 양식이며 새 양식으로 재생성하지 않습니다. `tools/check_template.py`로 표·문단·페이지 배치가 기준과 같은지 검사합니다. 로고를 교체할 때 양식을 다시 만들 필요는 없습니다.

공휴일 API는 한국천문연구원 특일 정보의 `https://apis.data.go.kr/B090041/openapi/service/SpcdeInfoService/getRestDeInfo`를 사용합니다. 각 사용자가 자기 키와 활용 기간을 등록합니다. 만료 안내 후에도 저장된 달력은 계속 사용할 수 있습니다.

HONEYPOT 공개 HTML은 사용자 요청 시 한 페이지씩 읽고 5분 동안 캐시합니다. 선택한 상세 페이지에서 원문 링크를 가져옵니다. 로그인·내부 API·보관함 동기화는 사용하지 않습니다. 원문이 CAPTCHA·로그인·요청 제한으로 차단되면 오류를 표시합니다.

Windows에서는 Python 3.10 이상과 일반 브라우저를 사용합니다. Word가 없어도 DOCX를 생성하며 표의 페이지 하단을 정밀 보정하려면 설치형 Microsoft Word가 필요합니다. 다른 환경에서는 최소 높이를 적용합니다. 수신 PC의 Word는 인터넷 없이 Word XML을 열어 DOCX로 저장할 수 있으며 같은 글꼴을 사용해야 배치가 일치합니다.
