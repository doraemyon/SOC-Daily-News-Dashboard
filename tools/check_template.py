"""Check the retained template's layout; never regenerate or redesign it."""
import hashlib
import json
from pathlib import Path
from xml.dom import minidom
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
PROPERTIES={'w:pPr','w:tblPr','w:tblGrid','w:trPr','w:tcPr','w:sectPr'}


def layout_signature(document):
    return hashlib.sha256('\n'.join(n.toxml() for n in document.getElementsByTagName('*') if n.tagName in PROPERTIES).encode()).hexdigest()


def check():
    expected=json.loads((ROOT/'template_layout.json').read_text(encoding='utf-8'))
    with ZipFile(ROOT/'template.docx') as archive:
        doc=minidom.parseString(archive.read('word/document.xml'))
    if layout_signature(doc)!=expected['layoutSha256']:
        raise ValueError('Template layout changed: review paragraph, table and page geometry.')
    return expected


if __name__=='__main__':
    print(json.dumps({'template':'layout verified',**check()}))
