from dataclasses import dataclass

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

        for section in document.sections:
            text = section.text.strip()
            if not text:
                continue
            metadata = (section.page_number, section.section_heading)
            same_metadata = buffered_metadata == metadata
            if buffered_metadata is not None and metadata != buffered_metadata:
                flush()
            buffered_metadata = metadata
            section_tokens = self.encoding.encode(
                f"\n{text}" if same_metadata else text
            )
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
        flush()
        return chunks


def chunk_document(document: ParsedDocument) -> list[DocumentChunkData]:
    return TokenChunker().chunk(document)
