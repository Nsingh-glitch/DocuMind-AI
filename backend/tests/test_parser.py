from io import BytesIO

import pymupdf as fitz
import pytest
from docx import Document as DocxDocument

from app.services.parser import (
    DocumentParseError,
    DocumentParseErrorCode,
    parse_docx,
    parse_document,
    parse_pdf,
)


def make_pdf() -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Travel Policy", fontname="hebo", fontsize=20)
    page.insert_text((72, 110), "Employees may claim approved travel costs.", fontsize=11)
    document.new_page().insert_text((72, 72), "Second page content.", fontsize=11)
    data = document.tobytes()
    document.close()
    return data


def make_table_pdf() -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Usage Summary", fontname="hebo", fontsize=18)
    page.insert_text((72, 108), "Annual values are listed below.", fontsize=11)
    xs = [72, 230, 380]
    ys = [135, 165, 195]
    for y in ys:
        page.draw_line((xs[0], y), (xs[-1], y))
    for x in xs:
        page.draw_line((x, ys[0]), (x, ys[-1]))
    page.insert_text((80, 155), "Category")
    page.insert_text((238, 155), "tCO2e")
    page.insert_text((80, 185), "Category 4")
    page.insert_text((238, 185), "12.5")
    page.insert_text((72, 230), "Values are reported in metric tons.")
    content = document.tobytes()
    document.close()
    return content


def make_docx() -> bytes:
    document = DocxDocument()
    document.add_heading("Expense Policy", level=1)
    document.add_paragraph("Submit expenses within thirty days.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Item"
    table.cell(0, 1).text = "Limit"
    table.cell(1, 0).text = "Meals"
    table.cell(1, 1).text = "$50"
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_pdf_extraction_preserves_pages_and_headings():
    parsed = parse_pdf(make_pdf())

    assert parsed.page_count == 2
    assert any(section.page_number == 1 for section in parsed.sections)
    assert any(section.page_number == 2 for section in parsed.sections)
    assert any(section.section_heading == "Travel Policy" for section in parsed.sections)
    assert any("approved travel costs" in section.text for section in parsed.sections)


def test_pdf_table_extraction_preserves_reading_order_without_duplicate_text():
    parsed = parse_pdf(make_table_pdf())
    texts = [section.text for section in parsed.sections]
    table = next(text for text in texts if "| Category | tCO2e |" in text)

    assert texts.index("Annual values are listed below.") < texts.index(table)
    assert texts.index(table) < texts.index("Values are reported in metric tons.")
    assert "| --- | --- |" in table
    assert "| Category 4 | 12.5 |" in table
    assert sum("Category 4" in text for text in texts) == 1
    assert next(section for section in parsed.sections if section.text == table).page_number == 1
    assert next(section for section in parsed.sections if section.text == table).section_heading == "Usage Summary"


def test_docx_extraction_preserves_heading_and_table_text():
    parsed = parse_docx(make_docx())

    assert parsed.page_count is None
    assert any(section.section_heading == "Expense Policy" for section in parsed.sections)
    assert any("Submit expenses" in section.text for section in parsed.sections)
    assert any("Meals | $50" in section.text for section in parsed.sections)


def test_parse_document_dispatches_by_extension():
    assert parse_document(make_pdf(), "policy.PDF").page_count == 2
    assert parse_document(make_docx(), "policy.docx").sections


@pytest.mark.parametrize(
    ("content", "expected_code"),
    [
        (b"not a pdf", DocumentParseErrorCode.CORRUPTED_PDF),
        (b"not a docx", DocumentParseErrorCode.CORRUPTED_DOCX),
    ],
)
def test_corrupt_documents_raise_typed_errors(content, expected_code):
    parser = parse_pdf if expected_code == DocumentParseErrorCode.CORRUPTED_PDF else parse_docx

    with pytest.raises(DocumentParseError) as error:
        parser(content)

    assert error.value.code == expected_code


def test_encrypted_pdf_raises_typed_error():
    source = fitz.open()
    source.new_page().insert_text((72, 72), "Private")
    encrypted = source.tobytes(
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="secret",
    )
    source.close()

    with pytest.raises(DocumentParseError) as error:
        parse_pdf(encrypted)

    assert error.value.code == DocumentParseErrorCode.ENCRYPTED_PDF


def test_empty_pdf_raises_empty_document_error():
    document = fitz.open()
    document.new_page()
    content = document.tobytes()
    document.close()

    with pytest.raises(DocumentParseError) as error:
        parse_pdf(content)

    assert error.value.code == DocumentParseErrorCode.EMPTY_DOCUMENT


def test_scanned_pdf_raises_scanned_or_empty_error():
    document = fitz.open()
    page = document.new_page()
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 20, 20), 0)
    pixmap.clear_with(255)
    page.insert_image(page.rect, pixmap=pixmap)
    content = document.tobytes()
    document.close()

    with pytest.raises(DocumentParseError) as error:
        parse_pdf(content)

    assert error.value.code == DocumentParseErrorCode.SCANNED_OR_EMPTY_PDF
