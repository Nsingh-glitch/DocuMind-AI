from dataclasses import dataclass
import re

import tiktoken

from app.core.config import settings
from app.services.parser import ParsedDocument


@dataclass(frozen=True)
class DocumentChunkData:
    content: str
    page_number: int | None
    section_heading: str | None


class TokenChunker:
    def __init__(
        self,
        chunk_size_tokens: int | None = None,
        chunk_overlap_tokens: int | None = None,
        encoding_name: str = "cl100k_base",
    ) -> None:
        self.chunk_size_tokens = (
            settings.chunk_size_tokens
            if chunk_size_tokens is None
            else chunk_size_tokens
        )
        self.chunk_overlap_tokens = (
            settings.chunk_overlap_tokens
            if chunk_overlap_tokens is None
            else chunk_overlap_tokens
        )
        if self.chunk_size_tokens < 1:
            raise ValueError("chunk_size_tokens must be positive")
        if not 0 <= self.chunk_overlap_tokens < self.chunk_size_tokens:
            raise ValueError("chunk_overlap_tokens must be smaller than chunk_size_tokens")
        self.encoding = tiktoken.get_encoding(encoding_name)

    def chunk(self, document: ParsedDocument) -> list[DocumentChunkData]:
        chunks: list[DocumentChunkData] = []
        buffered_tokens: list[int] = []
        buffered_metadata: tuple[int | None, str | None] | None = None
        buffered_has_new_tokens = False

        def emit(tokens: list[int], metadata: tuple[int | None, str | None]) -> None:
            content = self.encoding.decode(tokens)
            if content.strip():
                chunks.append(
                    DocumentChunkData(
                        content=content,
                        page_number=metadata[0],
                        section_heading=metadata[1],
                    )
                )

        def flush() -> None:
            nonlocal buffered_tokens, buffered_has_new_tokens
            if buffered_tokens and buffered_metadata is not None and buffered_has_new_tokens:
                emit(buffered_tokens, buffered_metadata)
            buffered_tokens = []
            buffered_has_new_tokens = False

        def append_text(text: str, metadata: tuple[int | None, str | None]) -> None:
            nonlocal buffered_tokens, buffered_metadata, buffered_has_new_tokens
            same_metadata = buffered_metadata == metadata
            if buffered_metadata is not None and not same_metadata:
                flush()
            buffered_metadata = metadata
            section_tokens = self.encoding.encode(f"\n{text}" if same_metadata else text)
            cursor = 0
            while cursor < len(section_tokens):
                available = self.chunk_size_tokens - len(buffered_tokens)
                take = min(available, len(section_tokens) - cursor)
                buffered_tokens.extend(section_tokens[cursor : cursor + take])
                buffered_has_new_tokens = buffered_has_new_tokens or take > 0
                cursor += take
                if len(buffered_tokens) == self.chunk_size_tokens:
                    emit(buffered_tokens, metadata)
                    buffered_tokens = (
                        buffered_tokens[-self.chunk_overlap_tokens :]
                        if self.chunk_overlap_tokens
                        else []
                    )
                    buffered_has_new_tokens = False

        def append_table(
            table_text: str,
            metadata: tuple[int | None, str | None],
        ) -> None:
            lines = [line.strip() for line in table_text.splitlines() if line.strip()]
            if len(lines) < 2 or not re.fullmatch(r"\|?[\s:|-]+\|?", lines[1]):
                append_text(table_text, metadata)
                return

            flush()
            table_header = lines[:2]
            row_lines = lines[2:]
            heading = metadata[1]
            prefix_lines = ([heading] if heading else []) + table_header
            prefix_tokens = self.encoding.encode("\n".join(prefix_lines) + "\n")
            if len(prefix_tokens) >= self.chunk_size_tokens:
                raise ValueError("The table heading and header must fit within the chunk size")

            table_chunks: list[list[str]] = []
            current_lines = list(prefix_lines)
            current_tokens = len(prefix_tokens)
            for row in row_lines:
                row_tokens = self.encoding.encode(row + "\n")
                if current_tokens + len(row_tokens) <= self.chunk_size_tokens:
                    current_lines.append(row)
                    current_tokens += len(row_tokens)
                    continue
                if len(current_lines) > len(prefix_lines):
                    table_chunks.append(current_lines)
                current_lines = list(prefix_lines)
                current_tokens = len(prefix_tokens)
                available = self.chunk_size_tokens - current_tokens
                if len(row_tokens) <= available:
                    current_lines.append(row)
                    current_tokens += len(row_tokens)
                    continue
                if current_lines != list(prefix_lines):
                    table_chunks.append(current_lines)
                row_cursor = 0
                while row_cursor < len(row_tokens):
                    row_prefix = prefix_lines
                    if table_chunks:
                        row_prefix = ([heading] if heading else []) + table_header
                    row_prefix_tokens = self.encoding.encode("\n".join(row_prefix) + "\n")
                    row_capacity = self.chunk_size_tokens - len(row_prefix_tokens)
                    piece = row_tokens[row_cursor : row_cursor + row_capacity]
                    table_chunks.append(row_prefix + [self.encoding.decode(piece).rstrip()])
                    row_cursor += len(piece)
                current_lines = list(prefix_lines)
                current_tokens = len(prefix_tokens)
            if len(current_lines) > len(prefix_lines) or not table_chunks:
                table_chunks.append(current_lines)

            for table_chunk in table_chunks:
                emit(self.encoding.encode("\n".join(table_chunk)), metadata)

        for section in document.sections:
            text = section.text.strip()
            if not text:
                continue
            metadata = (section.page_number, section.section_heading)
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            if len(lines) >= 2 and re.fullmatch(r"\|?[\s:|-]+\|?", lines[1]):
                append_table(text, metadata)
            else:
                append_text(text, metadata)
        flush()
        return chunks


def chunk_document(document: ParsedDocument) -> list[DocumentChunkData]:
    return TokenChunker().chunk(document)
