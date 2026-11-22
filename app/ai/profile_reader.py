"""Split the restaurant profile .docx into one text section per Heading 1."""

import zipfile
from pathlib import Path
from xml.etree import ElementTree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _paragraph_text(paragraph: ElementTree.Element) -> str:
    return "".join(node.text or "" for node in paragraph.iter(f"{W}t")).strip()


def _style(paragraph: ElementTree.Element) -> str:
    style = paragraph.find(f"{W}pPr/{W}pStyle")
    return style.get(f"{W}val", "") if style is not None else ""


def _table_lines(table: ElementTree.Element) -> list[str]:
    lines = []
    for row in table.iter(f"{W}tr"):
        cells = [
            " ".join(_paragraph_text(p) for p in cell.iter(f"{W}p")).strip()
            for cell in row.iter(f"{W}tc")
        ]
        lines.append(" | ".join(cells))
    return lines


def read_profile_sections(path: Path) -> list[tuple[str, str]]:
    """Return [(heading, text), ...]."""
    xml = zipfile.ZipFile(path).read("word/document.xml")
    body = ElementTree.fromstring(xml).find(f"{W}body")
    sections: list[tuple[str, list[str]]] = [("Overview", [])]

    for element in body if body is not None else []:
        if element.tag == f"{W}p":
            text = _paragraph_text(element)
            if not text:
                continue
            if _style(element) == "Heading1":
                sections.append((text, []))
            else:
                sections[-1][1].append(text)
        elif element.tag == f"{W}tbl":
            sections[-1][1].extend(_table_lines(element))

    return [(title, "\n".join(lines)) for title, lines in sections if lines]
