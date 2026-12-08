"""Build a clean portable release from an explicit file allowlist."""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    'report_app.py', 'calendar_kr.py', 'news.py', 'content_extract.py', 'publishers.py',
    'honeypot.py', 'word_report.py', 'branding.py', 'report_settings.json',
    'index.html', 'dashboard.css', 'dashboard.js', '보고서 생성기.bat', 'template.docx',
    'assets/logo.png', 'assets/logo.svg', 'data/holidays.json',
    'data/calendar_api.example.json', 'README.md', 'LICENSE',
    'docs/USER_GUIDE.md', 'docs/DEPLOYMENT.md', 'docs/images/dashboard.jpg',
    'docs/images/report.jpg', 'docs/images/flow.svg', 'docs/images/settings.jpg',
    'docs/images/guide.jpg',
)


def build(target):
    from zipfile import ZIP_DEFLATED
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    missing = [name for name in FILES if not (ROOT/name).is_file()]
    if missing:
        raise FileNotFoundError(', '.join(missing))
    temporary = target.with_suffix(target.suffix + '.tmp')
    with ZipFile(temporary, 'w', ZIP_DEFLATED, compresslevel=9) as archive:
        for name in FILES:
            archive.write(ROOT/name, name)
    with ZipFile(temporary) as archive:
        if archive.testzip() is not None or set(archive.namelist()) != set(FILES):
            raise ValueError('배포 ZIP 구성 확인에 실패했습니다.')
        if any(archive.read(name) != (ROOT/name).read_bytes() for name in FILES):
            raise ValueError('배포 ZIP 내용 확인에 실패했습니다.')
    temporary.replace(target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (target.parent/'SHA256SUMS.txt').write_text(digest+'  '+target.name+'\n', encoding='utf-8')
    print(f'{target}: {len(FILES)} files, {target.stat().st_size:,} bytes')
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', nargs='?', type=Path, default=ROOT/'dist/SOC-Daily-News-Dashboard.zip')
    build(parser.parse_args().target)
