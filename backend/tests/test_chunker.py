import tiktoken

from app.services.chunker import TokenChunker
from app.services.parser import ParsedDocument, ParsedSection


def test_chunker_enforces_token_limit_and_overlap_with_source_metadata():
    text = "alpha " * 160
    document = ParsedDocument(
        sections=(ParsedSection(text, page_number=3, section_heading="Policy"),),
        page_count=3,
    )
    chunker = TokenChunker(chunk_size_tokens=50, chunk_overlap_tokens=10)

    chunks = chunker.chunk(document)

    encoding = tiktoken.get_encoding("cl100k_base")
    assert len(chunks) > 2
    assert all(len(encoding.encode(chunk.content)) <= 50 for chunk in chunks)
    assert all(chunk.page_number == 3 for chunk in chunks)
    assert all(chunk.section_heading == "Policy" for chunk in chunks)
    first = encoding.encode(chunks[0].content)
    second = encoding.encode(chunks[1].content)
    assert first[-10:] == second[:10]


def test_chunker_does_not_duplicate_overlap_when_source_metadata_changes():
    document = ParsedDocument(
        sections=(
            ParsedSection("first " * 20, page_number=1, section_heading="First"),
            ParsedSection("second " * 20, page_number=2, section_heading="Second"),
        ),
        page_count=2,
    )

    chunks = TokenChunker(chunk_size_tokens=10, chunk_overlap_tokens=3).chunk(document)

    assert all(chunk.page_number in {1, 2} for chunk in chunks)
    assert all(chunk.section_heading in {"First", "Second"} for chunk in chunks)
    assert not any(chunk.content.strip() == "first first first" for chunk in chunks)


def test_chunker_rejects_invalid_overlap():
    try:
        TokenChunker(chunk_size_tokens=10, chunk_overlap_tokens=10)
    except ValueError as exc:
        assert "smaller" in str(exc)
    else:
        raise AssertionError("overlap equal to chunk size must be rejected")


def test_chunker_keeps_paragraph_boundaries():
    document = ParsedDocument(
        sections=(
            ParsedSection("First paragraph.", page_number=1, section_heading="Policy"),
            ParsedSection("Second paragraph.", page_number=1, section_heading="Policy"),
        ),
        page_count=1,
    )

    chunks = TokenChunker(chunk_size_tokens=100, chunk_overlap_tokens=0).chunk(document)

    assert len(chunks) == 1
    assert "First paragraph.\nSecond paragraph." == chunks[0].content


def test_chunker_keeps_small_markdown_table_intact():
    table = "| Course | Code |\n| --- | --- |\n| Biology | BIO-101 |"
    document = ParsedDocument(
        sections=(ParsedSection(table, page_number=2, section_heading="Catalog"),),
        page_count=2,
    )

    chunks = TokenChunker(chunk_size_tokens=100, chunk_overlap_tokens=10).chunk(document)

    assert len(chunks) == 1
    assert chunks[0].content.endswith(table)
    assert chunks[0].page_number == 2
    assert chunks[0].section_heading == "Catalog"


def test_chunker_repeats_table_header_and_heading_on_continuation_chunks():
    rows = "\n".join(f"| Course {index} | BIO-{index:03d} |" for index in range(24))
    table = f"| Course | Code |\n| --- | --- |\n{rows}"
    document = ParsedDocument(
        sections=(ParsedSection(table, page_number=5, section_heading="Course Catalog"),),
        page_count=5,
    )
    chunker = TokenChunker(chunk_size_tokens=80, chunk_overlap_tokens=10)

    chunks = chunker.chunk(document)

    assert len(chunks) > 1
    encoding = tiktoken.get_encoding("cl100k_base")
    for chunk in chunks:
        assert len(encoding.encode(chunk.content)) <= 80
        assert chunk.content.startswith("Course Catalog\n| Course | Code |\n| --- | --- |")
        assert chunk.page_number == 5
        assert chunk.section_heading == "Course Catalog"
