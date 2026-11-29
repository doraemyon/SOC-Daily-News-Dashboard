"""Create the neutral Word template using only Python's standard library."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape

ROOT=Path(__file__).resolve().parents[1]
W="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG="http://schemas.openxmlformats.org/package/2006/relationships"
FONT="맑은 고딕"


def run(text, size=18, bold=False):
    return '<w:r><w:rPr><w:rFonts w:ascii="'+FONT+'" w:hAnsi="'+FONT+'" w:eastAsia="'+FONT+'"/>'+('<w:b/>' if bold else '<w:b w:val="0"/>')+'<w:color w:val="000000"/>'+f'<w:sz w:val="{size}"/></w:rPr><w:t xml:space="preserve">'+escape(text)+'</w:t></w:r>'


def paragraph(text='',size=18,bold=False,align='left',after=0,line=280):
    return f'<w:p><w:pPr><w:spacing w:before="0" w:after="{after}" w:line="{line}" w:lineRule="exact"/><w:jc w:val="{align}"/></w:pPr>'+run(text,size,bold)+'</w:p>'


def space(points):
    return f'<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="{int(points*20)}" w:lineRule="exact"/></w:pPr></w:p>'


def page():
    return '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/></w:pPr><w:r><w:br w:type="page"/></w:r></w:p>'


def picture():
    return '''<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="2032000" cy="508000"/><wp:docPr id="1" name="Brand logo" descr="Replaceable report logo"/><wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="logo.png"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="rIdLogo"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="2032000" cy="508000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'''


def cell(content,width,shade=None,center=False):
    return '<w:tc><w:tcPr>'+f'<w:tcW w:w="{width}" w:type="dxa"/>'+ (f'<w:shd w:val="clear" w:fill="{shade}"/>' if shade else '')+('<w:vAlign w:val="center"/>' if center else '')+'</w:tcPr>'+content+'</w:tc>'


def table(rows,widths,borders=True,align='left'):
    edge='<w:tblBorders>'+''.join(f'<w:{side} w:val="single" w:sz="4" w:color="546573"/>' for side in ('top','left','bottom','right','insideH','insideV'))+'</w:tblBorders>' if borders else ''
    return '<w:tbl><w:tblPr><w:tblW w:w="10150" w:type="dxa"/>'+f'<w:jc w:val="{align}"/><w:tblLayout w:type="fixed"/>'+edge+'<w:tblCellMar><w:top w:w="30" w:type="dxa"/><w:left w:w="100" w:type="dxa"/><w:bottom w:w="30" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>'+''.join(f'<w:gridCol w:w="{w}"/>' for w in widths)+'</w:tblGrid>'+''.join(rows)+'</w:tbl>'


def build():
    cover=table(['<w:tr>'+cell(paragraph('일일 뉴스 클리핑',48,True,'center',180,700)+paragraph('DAILY NEWS CLIPPING',24,False,'center',80,380),10150)+'</w:tr>'],[10150])
    dates=table(['<w:tr>'+cell(paragraph('작성일자 : 2026년 01월 01일',18,False,'right',80),10150)+'</w:tr>', '<w:tr>'+cell(paragraph('작성자 : {{author}}',18,False,'right'),10150)+'</w:tr>'],[10150],False)
    head='<w:tr>'+''.join(cell(paragraph(t,18,True,'center'),w,'E8EEF5') for t,w in zip(('NO','제목 및 내용','출처'),(600,7900,1650)))+'</w:tr>'
    headline='<w:p><w:pPr><w:spacing w:after="60" w:line="280" w:lineRule="exact"/></w:pPr>'+run('□ ',19,True)+run('기사 제목',19,True)+'</w:p>'
    summary=table([head,'<w:tr>'+cell(paragraph('1',18,False,'center'),600,center=True)+cell(headline+paragraph('- 기사 요약',18),7900)+cell(paragraph('언론사',17,False,'center'),1650,center=True)+'</w:tr>'],[600,7900,1650])
    article_rows=[]
    for label,text in [('제목','기사 제목'),('출처','언론사 (2026-01-01 09:00)'),('내용','기사 본문')]:
        content=(picture() if label=='내용' else '')+paragraph(text,19 if label=='제목' else 18,label=='제목')
        article_rows.append('<w:tr>'+('<w:trPr><w:tblHeader/></w:trPr>' if label=='제목' else '')+cell(paragraph(label,16,False,'center'),562,'E8EEF5',True)+cell(content,9588)+'</w:tr>')
    article=table(article_rows,[562,9588])
    section='<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1701" w:right="873" w:bottom="1440" w:left="873" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>'
    body=picture()+space(45)+paragraph('{{organization}}',22,True,after=340)+cover+space(230)+dates+page()+paragraph('1. 기사 요약',24,True,after=160,line=360)+summary+page()+paragraph('2. 기사 본문',24,True,after=160,line=360)+article+space(1)+section
    document=f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{W}" xmlns:r="{R}" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><w:body>{body}</w:body></w:document>'''
    styles=f'<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}"/><w:sz w:val="18"/><w:lang w:val="en-US" w:eastAsia="ko-KR"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="280" w:lineRule="exact"/></w:pPr></w:pPrDefault></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style></w:styles>'
    rels=f'<Relationships xmlns="{PKG}">'+''.join(f'<Relationship Id="{key}" Type="{R}/{kind}" Target="{target}"/>' for key,kind,target in [('rIdStyles','styles','styles.xml'),('rIdSettings','settings','settings.xml'),('rIdFonts','fontTable','fontTable.xml'),('rIdLogo','image','media/image1.png')])+'</Relationships>'
    types='<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'+''.join(f'<Override PartName="{name}" ContentType="{kind}"/>' for name,kind in [('/word/document.xml','application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'),('/word/styles.xml','application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml'),('/word/settings.xml','application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml'),('/word/fontTable.xml','application/vnd.openxmlformats-officedocument.wordprocessingml.fontTable+xml')])+'</Types>'
    parts={'[Content_Types].xml':types,'_rels/.rels':f'<Relationships xmlns="{PKG}"><Relationship Id="rIdDocument" Type="{R}/officeDocument" Target="word/document.xml"/></Relationships>','word/document.xml':document,'word/styles.xml':styles,'word/settings.xml':f'<w:settings xmlns:w="{W}"><w:zoom w:percent="100"/><w:defaultTabStop w:val="720"/></w:settings>','word/fontTable.xml':f'<w:fonts xmlns:w="{W}"><w:font w:name="{FONT}"><w:family w:val="swiss"/></w:font></w:fonts>','word/_rels/document.xml.rels':rels,'word/_rels/fontTable.xml.rels':f'<Relationships xmlns="{PKG}"/>','word/media/image1.png':(ROOT/'assets/logo.png').read_bytes()}
    with ZipFile(ROOT/'template.docx','w',ZIP_DEFLATED) as archive:
        for name,value in parts.items():archive.writestr(name,value)
    print('Created neutral report template')


if __name__=='__main__':build()
