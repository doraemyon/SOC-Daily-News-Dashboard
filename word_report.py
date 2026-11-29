"""Fill the retained Word template with Python's ZIP and XML standard library."""
import io
import json
import base64
import os
import re
import subprocess
import tempfile
from pathlib import Path
from xml.dom import minidom
from zipfile import ZIP_DEFLATED, ZipFile

from news import display_published
from branding import report_settings, report_logo
ROOT = Path(__file__).resolve().parent
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
FLAT_OPC = "http://schemas.microsoft.com/office/2006/xmlPackage"


def word_xml_text(document, include_fonts=True):
    """Represent an entire DOCX as a standalone text document understood by Word."""
    flat = minidom.Document()
    flat.appendChild(flat.createProcessingInstruction("mso-application", 'progid="Word.Document"'))
    package = flat.createElementNS(FLAT_OPC, "pkg:package")
    package.setAttribute("xmlns:pkg", FLAT_OPC)
    flat.appendChild(package)
    with ZipFile(io.BytesIO(document)) as source:
        types = minidom.parseString(source.read("[Content_Types].xml"))
        defaults = {node.getAttribute("Extension"): node.getAttribute("ContentType")
                    for node in types.getElementsByTagName("Default")}
        overrides = {node.getAttribute("PartName"): node.getAttribute("ContentType")
                     for node in types.getElementsByTagName("Override")}
        for name in source.namelist():
            if name == "[Content_Types].xml" or name.endswith("/"):
                continue
            content_type = overrides.get("/" + name) or defaults[name.rsplit(".", 1)[-1]]
            if not include_fonts and (name.startswith("word/fonts/") or "obfuscatedFont" in content_type or content_type in ("application/x-font-ttf", "application/x-font-opentype", "font/ttf", "font/otf")):
                continue
            part = flat.createElementNS(FLAT_OPC, "pkg:part")
            part.setAttribute("pkg:name", "/" + name)
            part.setAttribute("pkg:contentType", content_type)
            data = source.read(name)
            if content_type.endswith("+xml") or content_type in ("application/xml", "text/xml"):
                wrapper = flat.createElementNS(FLAT_OPC, "pkg:xmlData")
                parsed = minidom.parseString(data)
                if not include_fonts:
                    if name == "word/fontTable.xml":
                        for node in list(parsed.getElementsByTagNameNS(W, "*")):
                            if node.localName.startswith("embed"):
                                node.parentNode.removeChild(node)
                    elif name == "word/_rels/fontTable.xml.rels":
                        for node in list(parsed.documentElement.childNodes):
                            if node.nodeType == node.ELEMENT_NODE and node.getAttribute("Type").endswith("/font"):
                                node.parentNode.removeChild(node)
                    elif name == "word/settings.xml":
                        for tag in ("embedTrueTypeFonts", "embedSystemFonts", "saveSubsetFonts"):
                            for node in list(parsed.getElementsByTagNameNS(W, tag)):
                                node.parentNode.removeChild(node)
                wrapper.appendChild(flat.importNode(parsed.documentElement, True))
            else:
                part.setAttribute("pkg:compression", "store")
                wrapper = flat.createElementNS(FLAT_OPC, "pkg:binaryData")
                wrapper.appendChild(flat.createTextNode("\n" + base64.encodebytes(data).decode("ascii")))
            part.appendChild(wrapper)
            package.appendChild(part)
    return flat.toxml(encoding="utf-8").decode("utf-8")


def notepad_word_text(document):
    """Keep typography references and local images without embedding font binaries."""
    return word_xml_text(document, include_fonts=False), True


def children(node, tag):
    return [part for part in node.childNodes if part.nodeName == "w:" + tag]


def text_content(node):
    return "".join(n.firstChild.data for n in node.getElementsByTagName("w:t") if n.firstChild)


def run_text(run, value):
    for node in list(run.childNodes):
        if node.nodeName != "w:rPr":
            run.removeChild(node)
    value = re.sub(r"[^\u0009\u000A\u000D\u0020-\uD7FF\uE000-\uFFFD\U00010000-\U0010FFFF]", "", value)
    doc = run.ownerDocument
    node = doc.createElementNS(W, "w:t")
    node.setAttribute("xml:space", "preserve")
    node.appendChild(doc.createTextNode(value))
    run.appendChild(node)


def paragraph_text(paragraph, value, style_run=None):
    runs = children(paragraph, "r")
    run = style_run or next((r for r in runs if text_content(r)), runs[0] if runs else None)
    if run is None:
        run = paragraph.ownerDocument.createElementNS(W, "w:r")
    else:
        run = run.cloneNode(True)
    for node in list(paragraph.childNodes):
        if node.nodeName != "w:pPr":
            paragraph.removeChild(node)
    run_text(run, value)
    paragraph.appendChild(run)


def cell(row, index):
    return children(row, "tc")[index]


def cell_text(row, index, value):
    paragraph_text(children(cell(row, index), "p")[0], value)


def paragraph_spacing(paragraph, after=160):
    doc = paragraph.ownerDocument
    props = children(paragraph, "pPr")
    props = props[0] if props else doc.createElementNS(W, "w:pPr")
    if not props.parentNode:
        paragraph.insertBefore(props, paragraph.firstChild)
    for node in list(props.childNodes):
        if node.nodeName in ("w:spacing", "w:contextualSpacing", "w:keepNext"):
            props.removeChild(node)
    spacing = doc.createElementNS(W, "w:spacing")
    for name, value in {"before": "0", "after": str(after), "line": "240", "lineRule": "auto"}.items():
        spacing.setAttribute("w:" + name, value)
    props.insertBefore(spacing, props.firstChild)


def page_break(doc):
    paragraph = doc.createElementNS(W, "w:p")
    props = doc.createElementNS(W, "w:pPr")
    spacing = doc.createElementNS(W, "w:spacing")
    for key, value in {"before": "0", "after": "0", "line": "20", "lineRule": "exact"}.items():
        spacing.setAttribute("w:" + key, value)
    props.appendChild(spacing)
    paragraph.appendChild(props)
    run = doc.createElementNS(W, "w:r")
    br = doc.createElementNS(W, "w:br")
    br.setAttribute("w:type", "page")
    run.appendChild(br)
    paragraph.appendChild(run)
    return paragraph


def tail_space(doc, index):
    """An editable empty paragraph inside the article, measured in Word below."""
    paragraph = doc.createElementNS(W, "w:p")
    props = doc.createElementNS(W, "w:pPr")
    spacing = doc.createElementNS(W, "w:spacing")
    for key, value in {"before": "0", "after": "0", "line": "20", "lineRule": "exact"}.items():
        spacing.setAttribute("w:" + key, value)
    props.appendChild(spacing)
    paragraph.appendChild(props)
    start = doc.createElementNS(W, "w:bookmarkStart")
    start.setAttribute("w:id", str(9000 + index))
    start.setAttribute("w:name", f"news_tail_{index}")
    end = doc.createElementNS(W, "w:bookmarkEnd")
    end.setAttribute("w:id", str(9000 + index))
    paragraph.appendChild(start)
    paragraph.appendChild(end)
    return paragraph


def measured_tails(document, count):
    """Read Word's pagination; keep the original ZIP, fonts and content untouched."""
    if os.name != "nt" or not count:
        return None
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = r'''
$ErrorActionPreference = 'Stop'
$word = $null
$document = $null
$saveChanges = 0
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3
    $document = $word.Documents.Open($env:NEWS_LAYOUT_INPUT, $false, $true, $false)
    $document.Repaginate()
    $heights = @()
    for ($i = 1; $i -le [int]$env:NEWS_LAYOUT_COUNT; $i++) {
        $paragraph = $document.Bookmarks.Item("news_tail_$i").Range.Paragraphs.Item(1)
        $position = $paragraph.Range.Duplicate
        $position.Collapse(1)
        $y = $position.Information(6)
        $page = $position.Information(3)
        if ($y -lt 0) { throw 'Page position unavailable' }
        $lastArticle = $i -eq [int]$env:NEWS_LAYOUT_COUNT
        if ($lastArticle) {
            $next = $document.Content.Duplicate
            $next.Start = $next.End - 1
        } else {
            $next = $document.Tables.Item(4 + $i).Range.Duplicate
            $next.Collapse(1)
        }
        $nextPage = $next.Information(3)
        $height = [Math]::Max(1, $document.PageSetup.PageHeight - $document.PageSetup.BottomMargin - $y - 5)
        $paragraph.Format.LineSpacingRule = 4
        $paragraph.Format.LineSpacing = $height
        $document.Repaginate()
        $position = $paragraph.Range.Duplicate
        $position.Collapse(1)
        if ($lastArticle) {
            $next = $document.Content.Duplicate
            $next.Start = $next.End - 1
        } else {
            $next = $document.Tables.Item(4 + $i).Range.Duplicate
            $next.Collapse(1)
        }
        # Leave the one-point page-break paragraph on this page, avoiding blank pages.
        while (($next.Information(3) -gt $nextPage -or $position.Information(3) -gt $page) -and $height -gt 1) {
            $height = [Math]::Max(1, $height - 1)
            $paragraph.Format.LineSpacing = $height
            $document.Repaginate()
        }
        $heights += [int][Math]::Floor($height * 20)
    }
    ConvertTo-Json -InputObject $heights -Compress
} finally {
    try { if ($null -ne $document) { $document.Close([ref]$saveChanges) } }
    finally { if ($null -ne $word) { $word.Quit([ref]$saveChanges) } }
}
'''
    try:
        with tempfile.TemporaryDirectory(prefix="news-page-layout-") as folder:
            source = Path(folder) / "report.docx"
            source.write_bytes(document)
            result = subprocess.run(
                [str(powershell), "-NoProfile", "-NonInteractive", "-Command", script],
                env={**os.environ, "NEWS_LAYOUT_INPUT": str(source), "NEWS_LAYOUT_COUNT": str(count)},
                capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if result.returncode == 0:
                heights = json.loads(result.stdout.decode("utf-8-sig"))
                if isinstance(heights, list) and len(heights) == count and all(type(n) is int and 20 <= n <= 16000 for n in heights):
                    return heights
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def fill_article_tails(document, count):
    if not count:
        return document
    heights = measured_tails(document, count)
    with ZipFile(io.BytesIO(document)) as source:
        doc = minidom.parseString(source.read("word/document.xml"))
        tables = children(doc.getElementsByTagName("w:body")[0], "tbl")[3:]
        for index, table in enumerate(tables):
            content = children(table, "tr")[-1]
            paragraph = children(cell(content, 1), "p")[-1]
            if heights is not None:
                paragraph.getElementsByTagName("w:spacing")[0].setAttribute("w:line", str(heights[index]))
            else:
                # Without Word, at-least height fills short articles without clipping long ones.
                props = doc.createElementNS(W, "w:trPr")
                height = doc.createElementNS(W, "w:trHeight")
                # Reserve room for this template's heading, metadata rows and cell margins.
                height.setAttribute("w:val", "12500" if index == 0 else "13040")
                height.setAttribute("w:hRule", "atLeast")
                props.appendChild(height)
                content.insertBefore(props, content.firstChild)
        output = io.BytesIO()
        with ZipFile(output, "w", ZIP_DEFLATED, compresslevel=4) as target:
            for name in source.namelist():
                target.writestr(name, doc.toxml(encoding="utf-8") if name == "word/document.xml" else source.read(name))
        return output.getvalue()


def add_picture(cell, image, drawing_template, relationship):
    doc = cell.ownerDocument
    width, height = image["width"], image["height"]
    scale = min(6.1 * 914400 / width, 3.8 * 914400 / height)
    cx, cy = int(width * scale), int(height * scale)
    drawing = drawing_template.cloneNode(True)
    for node in drawing.getElementsByTagName("a:blip"):
        node.setAttribute("r:embed", relationship)
    for tag in ("wp:extent", "a:ext"):
        for node in drawing.getElementsByTagName(tag):
            node.setAttribute("cx", str(cx))
            node.setAttribute("cy", str(cy))
    for node in drawing.getElementsByTagName("wp:docPr"):
        node.setAttribute("id", relationship.removeprefix("rIdPhoto"))
        node.setAttribute("name", "Article photo")
        node.setAttribute("descr", image.get("caption", ""))
    paragraph = doc.createElementNS(W, "w:p")
    props = doc.createElementNS(W, "w:pPr")
    align = doc.createElementNS(W, "w:jc")
    align.setAttribute("w:val", "center")
    props.appendChild(align)
    paragraph.appendChild(props)
    run = doc.createElementNS(W, "w:r")
    run.appendChild(drawing)
    paragraph.appendChild(run)
    paragraph_spacing(paragraph, after=80)
    cell.appendChild(paragraph)






def apply_font(doc, font):
    for node in doc.getElementsByTagName("w:rFonts"):
        for name in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "csTheme"):
            if node.hasAttribute("w:"+name):
                node.removeAttribute("w:"+name)
        for name in ("ascii", "hAnsi", "eastAsia", "cs"):
            node.setAttribute("w:"+name, font)


def appearance_parts(source, doc, rels, types, settings, logo, unused):
    styles = minidom.parseString(source.read("word/styles.xml"))
    apply_font(styles, settings["font"])
    fonts = minidom.parseString(f'<w:fonts xmlns:w="{W}"/>')
    font = fonts.createElementNS(W, "w:font")
    font.setAttribute("w:name", settings["font"])
    fonts.documentElement.appendChild(font)
    parts = {"word/styles.xml": styles.toxml(encoding="utf-8"),
             "word/fontTable.xml": fonts.toxml(encoding="utf-8")}
    target = f"media/report-logo.{logo['extension']}" if logo else ""
    for relation in list(rels.getElementsByTagName("Relationship")):
        if relation.getAttribute("Id") == "rId5":
            unused.add("word/" + relation.getAttribute("Target"))
            if logo:
                relation.setAttribute("Target", target)
            else:
                relation.parentNode.removeChild(relation)
    if logo:
        parts["word/" + target] = logo["data"]
        defaults = {n.getAttribute("Extension") for n in types.getElementsByTagName("Default")}
        if logo["extension"] not in defaults:
            node = types.createElementNS(types.documentElement.namespaceURI, "Default")
            node.setAttribute("Extension", logo["extension"])
            node.setAttribute("ContentType", "image/" + logo["extension"])
            types.documentElement.appendChild(node)
    for drawing in list(doc.getElementsByTagName("w:drawing")):
        if not any(n.getAttribute("r:embed") == "rId5" for n in drawing.getElementsByTagName("a:blip")):
            continue
        if not logo:
            drawing.parentNode.removeChild(drawing)
            continue
        # Keep the retained frame, paragraph and position exactly as supplied.
        extent = drawing.getElementsByTagName("wp:extent")[0]
        frame = int(extent.getAttribute("cx")) / int(extent.getAttribute("cy"))
        ratio = logo["width"] / logo["height"]
        horizontal = max(0, round((1 - ratio/frame) * 50000))
        vertical = max(0, round((1 - frame/ratio) * 50000))
        for rect in drawing.getElementsByTagName("a:fillRect"):
            for name, value in (("l", horizontal), ("r", horizontal), ("t", vertical), ("b", vertical)):
                rect.setAttribute(name, str(value))
    return parts


def build_docx(articles, dispatch, fonts=False):
    settings = report_settings()
    logo = report_logo(settings)
    buffer = io.BytesIO()
    with ZipFile(ROOT / "template.docx") as source, ZipFile(buffer, "w", ZIP_DEFLATED, compresslevel=4) as output:
        doc = minidom.parseString(source.read("word/document.xml"))
        body = doc.getElementsByTagName("w:body")[0]
        blocks = [n for n in body.childNodes if n.nodeType == n.ELEMENT_NODE]
        cover, dates, summary, pattern = children(body, "tbl")[:4]
        section = blocks[-1]
        apply_font(doc, settings["font"])
        for node in doc.getElementsByTagName("w:t"):
            if node.firstChild:
                node.firstChild.data = node.firstChild.data.replace("{{author}}", settings["author"])
        date_rows = children(dates, "tr")
        summary_rows = children(summary, "tr")
        title_row = summary_rows[1].cloneNode(True)
        table_model = pattern.cloneNode(True)
        drawing_template = pattern.getElementsByTagName("w:drawing")[0].cloneNode(True)
        rels = minidom.parseString(source.read("word/_rels/document.xml.rels"))
        types = minidom.parseString(source.read("[Content_Types].xml"))
        photo_parts = {}
        body_para = next(p for p in children(cell(children(pattern, "tr")[2], 1), "p") if text_content(p))
        body_run = next(r for r in children(body_para, "r") if text_content(r))
        for node in blocks[blocks.index(pattern):-1]:
            body.removeChild(node)
        for row in summary_rows[1:]:
            summary.removeChild(row)
        cell_text(date_rows[0], 0, dispatch.strftime("작성일자 : %Y년 %m월 %d일"))

        for idx, article in enumerate(articles, 1):
            row = title_row.cloneNode(True)
            cell_text(row, 0, str(idx))
            cell_text(row, 2, article["press"])
            details = cell(row, 1)
            headline, lead, *old = children(details, "p")
            for extra in old:
                details.removeChild(extra)
            title_runs = children(headline, "r")
            paragraph_text(headline, "□ " + article["title"], title_runs[1])
            paragraph_text(lead, "- " + article["summary"])
            summary.appendChild(row)

            table = table_model.cloneNode(True)
            title, press, content = children(table, "tr")
            cell_text(title, 1, article["title"])
            stamp = display_published(article["published"])
            date_text = f" ({stamp})" if stamp else ""
            cell_text(press, 1, article["press"] + date_text)
            content_cell = cell(content, 1)
            for old in children(content_cell, "p"):
                content_cell.removeChild(old)
            paragraphs = [line.strip() for line in article["body"].splitlines() if line.strip()]
            for picture in article.get("_pictures", []):
                number = 1001 + len(photo_parts)
                relationship = "rIdPhoto" + str(number)
                target = f"media/article-photo-{number}.{picture['extension']}"
                photo_parts["word/" + target] = picture["data"]
                relation = rels.createElementNS(PKG, "Relationship")
                relation.setAttribute("Id", relationship)
                relation.setAttribute("Type", R + "/image")
                relation.setAttribute("Target", target)
                rels.documentElement.appendChild(relation)
                extension = picture["extension"]
                existing_types = {n.getAttribute("Extension") for n in types.getElementsByTagName("Default")}
                if extension not in existing_types:
                    entry = types.createElementNS(types.documentElement.namespaceURI, "Default")
                    entry.setAttribute("Extension", extension)
                    entry.setAttribute("ContentType", "image/" + extension)
                    types.documentElement.appendChild(entry)
                add_picture(content_cell, picture, drawing_template, relationship)
                if picture.get("caption"):
                    p = body_para.cloneNode(True)
                    paragraph_text(p, picture["caption"], body_run)
                    paragraph_spacing(p)
                    for props in p.getElementsByTagName("w:rPr"):
                        color = doc.createElementNS(W, "w:color")
                        color.setAttribute("w:val", "777777")
                        props.appendChild(color)
                    content_cell.appendChild(p)
            for index, line in enumerate(paragraphs):
                p = body_para.cloneNode(True)
                paragraph_text(p, line, body_run)
                paragraph_spacing(p, after=160 if index < len(paragraphs) - 1 else 0)
                content_cell.appendChild(p)
            content_cell.appendChild(tail_space(doc, idx))
            if idx > 1:
                body.insertBefore(page_break(doc), section)
            body.insertBefore(table, section)
        closing = page_break(doc)
        for run in children(closing, "r"):
            closing.removeChild(run)
        body.insertBefore(closing, section)

        used_images = {node.getAttribute("r:embed") for node in doc.getElementsByTagName("a:blip")}
        unused = set()
        for relation in list(rels.documentElement.getElementsByTagName("Relationship")):
            if relation.getAttribute("Type") == R + "/image" and relation.getAttribute("Id") not in used_images:
                unused.add("word/" + relation.getAttribute("Target"))
                rels.documentElement.removeChild(relation)
        parts = appearance_parts(source, doc, rels, types, settings, logo, unused)
        parts.update({
            **photo_parts,
            "word/document.xml": doc.toxml(encoding="utf-8"),
            "word/_rels/document.xml.rels": rels.toxml(encoding="utf-8"),
            "[Content_Types].xml": types.toxml(encoding="utf-8"),
        })
        for filename in source.namelist():
            if filename not in unused and filename not in parts:
                output.writestr(filename, source.read(filename))
        for filename, blob in parts.items():
            output.writestr(filename, blob)
    return fill_article_tails(buffer.getvalue(), len(articles))
