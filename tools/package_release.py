"""Build a clean portable release from an explicit file allowlist."""
import argparse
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
)


def build(target):
    from zipfile import ZIP_DEFLATED
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    missing = [name for name in FILES if not (ROOT/name).is_file()]
    if missing:
        raise FileNotFoundError(', '.join(missing))
    with ZipFile(target, 'w', ZIP_DEFLATED, compresslevel=9) as archive:
        for name in FILES:
            archive.write(ROOT/name, name)
    print(f'{target}: {len(FILES)} files, {target.stat().st_size:,} bytes')
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', nargs='?', type=Path, default=ROOT/'dist/news-clipping-dashboard.zip')
    build(parser.parse_args().target)
