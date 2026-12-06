from dataclasses import dataclass
from enum import StrEnum
from io import BytesIO
import re

import pymupdf as fitz
from docx import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph


class DocumentParseErrorCode(StrEnum):
    CORRUPTED_PDF = "CORRUPTED_PDF"
    ENCRYPTED_PDF = "ENCRYPTED_PDF"
    EMPTY_DOCUMENT = "EMPTY_DOCUMENT"
    SCANNED_OR_EMPTY_PDF = "SCANNED_OR_EMPTY_PDF"
    CORRUPTED_DOCX = "CORRUPTED_DOCX"
    CORRUPTED_MARKDOWN = "CORRUPTED_MARKDOWN"


class DocumentParseError(Exception):
    def __init__(self, code: DocumentParseErrorCode, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class ParsedSection:
    text: str
    page_number: int | None
    section_heading: str | None


@dataclass(frozen=True)
class ParsedDocument:
    sections: tuple[ParsedSection, ...]
    page_count: int | None


def _pdf_block_text(block: dict) -> tuple[str, list[tuple[str, float, bool]]]:
    lines: list[str] = []
    styles: list[tuple[str, float, bool]] = []
    for line in block.get("lines", []):
        spans = line.get("spans", [])
        text = "".join(span.get("text", "") for span in spans).strip()
        if text:
            lines.append(text)
            for span in spans:
                span_text = span.get("text", "").strip()
                if span_text:
                    styles.append(
                        (
                            span_text,
                            float(span.get("size", 0)),
                            bool(int(span.get("flags", 0)) & 16),
                        )
                    )
    return "\n".join(lines), styles


def _markdown_table(rows: list[list[str | None]]) -> str:
    if not rows:
        return ""
    width = max((len(row) for row in rows), default=0)
    if width == 0:
        return ""

    def format_row(row: list[str | None]) -> str:
        cells = [(cell or "").strip().replace("\n", " / ").replace("|", r"\|") for cell in row]
        cells.extend([""] * (width - len(cells)))
        return "| " + " | ".join(cells) + " |"

    header = format_row(rows[0])
    separator = "| " + " | ".join("---" for _ in range(width)) + " |"
    body = [format_row(row) for row in rows[1:]]
    return "\n".join([header, separator, *body])


def _boxes_overlap(first: tuple[float, ...], second: tuple[float, ...]) -> bool:
    return (
        first[0] < second[2]
        and first[2] > second[0]
        and first[1] < second[3]
        and first[3] > second[1]
    )


def parse_pdf(content: bytes) -> ParsedDocument:
    try:
        document = fitz.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise DocumentParseError(
            DocumentParseErrorCode.CORRUPTED_PDF, "The PDF file could not be opened"
        ) from exc

    try:
        if document.is_encrypted and not document.authenticate(""):
            raise DocumentParseError(
                DocumentParseErrorCode.ENCRYPTED_PDF,
                "The PDF is encrypted and requires a password",
            )

        pages: list[ParsedSection] = []
        found_text = False
        contains_images = False
        current_heading: str | None = None
        for page_index, page in enumerate(document):
            page_dict = page.get_text("dict")
            tables = [
                (tuple(table.bbox), _markdown_table(table.extract()))
                for table in page.find_tables().tables
            ]
            blocks = []
            for block in page_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                bbox = tuple(block.get("bbox", ()))
                if len(bbox) == 4 and any(_boxes_overlap(bbox, table_bbox) for table_bbox, _ in tables):
                    continue
                block_text, styles = _pdf_block_text(block)
                if block_text.strip():
                    blocks.append((bbox, block_text, styles))
            sizes = [
                size
                for _, _, styles in blocks
                for _, size, _ in styles
                if size > 0
            ]
            median_size = sorted(sizes)[len(sizes) // 2] if sizes else 0
            page_items = [
                (bbox[1], bbox[0], "text", block_text, styles)
                for bbox, block_text, styles in blocks
            ]
            page_items.extend(
                (bbox[1], bbox[0], "table", table_text, [])
                for bbox, table_text in tables
                if table_text.strip()
            )
            page_has_text = False
            for _, _, item_type, block_text, styles in sorted(page_items):
                page_has_text = True
                found_text = True
                if item_type == "table":
                    pages.append(
                        ParsedSection(
                            text=block_text.strip(),
                            page_number=page_index + 1,
                            section_heading=current_heading,
                        )
                    )
                    continue
                max_size = max((size for _, size, _ in styles), default=0)
                is_bold = any(bold for _, _, bold in styles)
                is_heading = bool(styles) and (
                    (median_size > 0 and max_size >= median_size * 1.2)
                    or (is_bold and len(block_text) <= 180)
                )
                if is_heading:
                    current_heading = block_text.strip()
                pages.append(
                    ParsedSection(
                        text=block_text.strip(),
                        page_number=page_index + 1,
                        section_heading=current_heading,
                    )
                )
            if not page_has_text and page.get_images(full=True):
                contains_images = True

        if not found_text:
            code = (
                DocumentParseErrorCode.SCANNED_OR_EMPTY_PDF
                if contains_images
                else DocumentParseErrorCode.EMPTY_DOCUMENT
            )
            message = (
                "The PDF has no extractable text; it may contain scanned pages"
                if contains_images
                else "The PDF contains no extractable text"
            )
            raise DocumentParseError(code, message)
        return ParsedDocument(tuple(pages), page_count=document.page_count)
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError(
            DocumentParseErrorCode.CORRUPTED_PDF, "The PDF content could not be extracted"
        ) from exc
    finally:
        document.close()


def _iter_docx_blocks(document):
    for child in document.element.body.iterchildren():
        if child.tag.endswith("}p"):
            yield Paragraph(child, document)
        elif child.tag.endswith("}tbl"):
            yield Table(child, document)


def parse_docx(content: bytes) -> ParsedDocument:
    try:
        document = DocxDocument(BytesIO(content))
        sections: list[ParsedSection] = []
        current_heading: str | None = None
        for block in _iter_docx_blocks(document):
            if isinstance(block, Paragraph):
                text = block.text.strip()
                if not text:
                    continue
                style_name = block.style.name if block.style is not None else ""
                if style_name.lower().startswith("heading"):
                    current_heading = text
                sections.append(
                    ParsedSection(
                        text=text,
                        page_number=None,
                        section_heading=current_heading,
                    )
                )
            elif isinstance(block, Table):
                table_text = _markdown_table(
                    [[cell.text for cell in row.cells] for row in block.rows]
                )
                if table_text.strip():
                    sections.append(
                        ParsedSection(
                            text=table_text,
                            page_number=None,
                            section_heading=current_heading,
                        )
                    )
        if not sections:
            raise DocumentParseError(
                DocumentParseErrorCode.EMPTY_DOCUMENT,
                "The DOCX file contains no extractable text",
            )
        return ParsedDocument(tuple(sections), page_count=None)
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError(
            DocumentParseErrorCode.CORRUPTED_DOCX,
            "The DOCX file could not be opened or extracted",
        ) from exc


def parse_markdown(content: bytes) -> ParsedDocument:
    try:
        markdown = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentParseError(
            DocumentParseErrorCode.CORRUPTED_MARKDOWN,
            "The text document is not valid UTF-8",
        ) from exc
    if not markdown.strip():
        raise DocumentParseError(
            DocumentParseErrorCode.EMPTY_DOCUMENT,
            "The text document contains no extractable text",
        )

    lines = markdown.splitlines()
    sections: list[ParsedSection] = []
    current_heading: str | None = None
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            text = "\n".join(paragraph).strip()
            if text:
                sections.append(
                    ParsedSection(
                        text=text,
                        page_number=None,
                        section_heading=current_heading,
                    )
                )
            paragraph.clear()

    index = 0
    while index < len(lines):
        line = lines[index]
        heading_match = re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        if heading_match:
            flush_paragraph()
            current_heading = heading_match.group(1).strip()
            sections.append(
                ParsedSection(
                    text=line.strip(),
                    page_number=None,
                    section_heading=current_heading,
                )
            )
            index += 1
            continue

        if (
            "|" in line
            and index + 1 < len(lines)
            and re.fullmatch(r"\s*\|?[\s:|-]+\|?\s*", lines[index + 1])
        ):
            flush_paragraph()
            table_lines = [line, lines[index + 1]]
            index += 2
            while index < len(lines) and "|" in lines[index]:
                table_lines.append(lines[index])
                index += 1
            sections.append(
                ParsedSection(
                    text="\n".join(table_lines),
                    page_number=None,
                    section_heading=current_heading,
                )
            )
            continue

        if not line.strip():
            flush_paragraph()
        else:
            paragraph.append(line)
        index += 1

    flush_paragraph()
    return ParsedDocument(tuple(sections), page_count=None)


def parse_document(content: bytes, filename: str) -> ParsedDocument:
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension == "pdf":
        return parse_pdf(content)
    if extension == "docx":
        return parse_docx(content)
    if extension in {"md", "txt", "markdown"}:
        return parse_markdown(content)
    raise ValueError("Only PDF, DOCX, TXT, and Markdown documents are supported")
