"""Validate the portable public release without reading local private settings."""
import argparse
import hashlib
import io
import json
import re
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from package_release import FILES, ROOT

PRIVATE_MARKERS = re.compile(r'(?i)hana\s*2|hana금융|하나금융|하나\s*2[.]?0|\bjesoo\b|[c-z]:[\\/]users[\\/]', re.I)
CREDENTIAL = re.compile(r'(?i)(?:github_pat_[a-z0-9_]{20,}|gh[pousr]_[a-z0-9]{20,}|sk-proj-[a-z0-9_-]{20,})')


def inspect_archive(path):
    with ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or set(names) != set(FILES) or archive.testzip() is not None:
            raise ValueError('공개 배포본에 허용되지 않은 파일이 있거나 ZIP이 손상됐습니다.')
        links = 0
        for name in names:
            data = archive.read(name)
            if name.endswith(('.py', '.js', '.css', '.html', '.md', '.json', '.svg', '.bat')):
                text = data.decode('utf-8')
                if PRIVATE_MARKERS.search(text) or CREDENTIAL.search(text):
                    raise ValueError('기업 전용 정보·개인 경로·인증정보가 발견된 파일: ' + name)
            if name.endswith('.md'):
                for target in re.findall(r'\]\(([^)]+)\)', text):
                    target = target.split('#', 1)[0]
                    if not target or re.match(r'[a-z]+:', target, re.I):
                        continue
                    parts = list(PurePosixPath(name).parent.parts)
                    for part in PurePosixPath(target).parts:
                        if part == '..':
                            if not parts:
                                raise ValueError('배포 폴더 밖으로 연결된 문서: ' + name)
                            parts.pop()
                        elif part != '.':
                            parts.append(part)
                    if '/'.join(parts) not in names:
                        raise ValueError('ZIP에서 찾을 수 없는 문서·이미지 링크: ' + name)
                    links += 1
        sample = json.loads(archive.read('data/calendar_api.example.json'))
        if set(sample) != {'serviceKey', 'issuedOn', 'expiresOn'} or any(value != '' for value in sample.values()):
            raise ValueError('인증키 설정 예시는 빈 값이어야 합니다.')
        defaults = json.loads(archive.read('report_settings.json'))
        if defaults != {'author': '뉴스 클리핑 담당자', 'font': '맑은 고딕', 'logo': 'assets/logo.png'}:
            raise ValueError('공개 배포본의 기본 작성자·글꼴·예시 로고 설정을 확인하세요.')
        with ZipFile(io.BytesIO(archive.read('template.docx'))) as template:
            for name in template.namelist():
                if name.startswith('word/fonts/'):
                    raise ValueError('공개 양식에 글꼴 바이너리가 포함되어 있습니다.')
                if name.endswith(('.xml', '.rels')):
                    if PRIVATE_MARKERS.search(template.read(name).decode('utf-8')):
                        raise ValueError('공개 양식의 기업 전용 정보·개인 경로를 확인하세요: ' + name)
    return {'files': len(names), 'document_links': links, 'public_release': 'verified',
            'sha256': hashlib.sha256(Path(path).read_bytes()).hexdigest()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', nargs='?', type=Path, default=ROOT/'dist/SOC-Daily-News-Dashboard.zip')
    args = parser.parse_args()
    result = inspect_archive(args.archive)
    checksum = args.archive.parent/'SHA256SUMS.txt'
    if checksum.read_text(encoding='utf-8') != result['sha256']+'  '+args.archive.name+'\n':
        raise ValueError('체크섬 파일이 배포 ZIP과 일치하지 않습니다.')
    print(json.dumps(result, ensure_ascii=False))
