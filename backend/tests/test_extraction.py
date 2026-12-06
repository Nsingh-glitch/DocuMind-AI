import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from google.genai import errors
from google.genai import types

from app.api import extraction as extraction_api
from app.core.config import settings
from app.schemas import ExtractionField, ExtractionRunRequest
from app.services import extraction as extraction_service
from app.services.extraction import (
    MAX_CONTEXT_CHUNKS,
    ExtractionDocumentError,
    StructuredExtractionService,
    _build_document_context,
    _normalize_extracted_data,
    build_response_json_schema,
)


class FakeResult:
    def __init__(self, values=()):
        self.values = list(values)

    def all(self):
        return self.values


class FakeModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return SimpleNamespace(text=response)


def make_extraction_service(models):
    return StructuredExtractionService(
        client=SimpleNamespace(aio=SimpleNamespace(models=models))
    )


def test_extraction_schema_makes_all_requested_fields_nullable():
    fields = [
        ExtractionField(name="vendor", type="string", description="Invoice vendor."),
        ExtractionField(name="amount", type="number", description="Invoice total."),
        ExtractionField(name="issued_on", type="date", description="Issue date."),
        ExtractionField(name="paid", type="boolean", description="Whether paid."),
    ]

    schema = build_response_json_schema(fields)

    assert schema.type == types.Type.OBJECT
    assert schema.properties["vendor"].type == types.Type.STRING
    assert schema.properties["vendor"].nullable is True
    assert schema.properties["amount"].type == types.Type.NUMBER
    assert schema.properties["amount"].nullable is True
    assert schema.properties["issued_on"].type == types.Type.STRING
    assert schema.properties["issued_on"].nullable is True
    assert schema.properties["paid"].type == types.Type.BOOLEAN
    assert schema.properties["paid"].nullable is True


def test_response_schema_has_no_state_expanding_constraints_in_either_mode():
    fields = [
        ExtractionField(name="issued_on", type="date", description="Issue date."),
        ExtractionField(name="amount", type="number", description="Invoice total."),
    ]
    forbidden = {
        "format",
        "max_items",
        "min_items",
        "max_length",
        "min_length",
        "pattern",
        "minimum",
        "maximum",
        "description",
    }

    def assert_minimal(schema):
        dumped = schema.model_dump(exclude_none=True, by_alias=True)

        def walk(value):
            if isinstance(value, dict):
                assert forbidden.isdisjoint(value)
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(dumped)

    single_schema = build_response_json_schema(fields, "single")
    list_schema = build_response_json_schema(fields, "list")
    assert_minimal(single_schema)
    assert_minimal(list_schema)
    assert list_schema.properties["records"].type == types.Type.ARRAY
    assert list_schema.properties["records"].items.type == types.Type.OBJECT


def test_list_extraction_schema_wraps_nullable_records():
    fields = [
        ExtractionField(name="course_code", type="string", description="Official course code."),
        ExtractionField(name="credits", type="number", description="Course credits."),
    ]

    schema = build_response_json_schema(fields, "list")

    assert schema.type == types.Type.OBJECT
    records_schema = schema.properties["records"]
    assert records_schema.type == types.Type.ARRAY
    assert records_schema.items.type == types.Type.OBJECT
    assert records_schema.items.properties["course_code"].type == types.Type.STRING
    assert records_schema.items.properties["course_code"].nullable is True


def test_extraction_context_is_safely_capped():
    chunks = [
        SimpleNamespace(
            content=f"chunk-{index} " + ("source text " * 1200),
            page_number=index + 1,
            section_heading="Details",
        )
        for index in range(40)
    ]

    context = _build_document_context("Large & detailed.pdf", chunks)

    assert len(context) <= extraction_service._MAX_CONTEXT_CHARS
    assert context.count("<excerpt ") <= extraction_service.MAX_CONTEXT_CHUNKS
    assert "Large &amp; detailed.pdf" in context
    assert context.endswith("</document>")


def test_extraction_normalizes_values_and_requests_json_schema(monkeypatch):
    async def no_wait():
        return None

    monkeypatch.setattr(extraction_service, "pace_gemini_request", no_wait)
    fields = [
        ExtractionField(name="invoice_number", type="string", description="Invoice number."),
        ExtractionField(name="total", type="number", description="Invoice total."),
        ExtractionField(name="invoice_date", type="date", description="Issue date."),
        ExtractionField(name="paid", type="boolean", description="Whether paid."),
    ]
    models = FakeModels(
        [
            json.dumps(
                {
                    "invoice_number": "INV-142",
                    "total": True,
                    "invoice_date": "2025-03-08",
                    "paid": "yes",
                    "unexpected": "ignored",
                }
            )
        ]
    )
    chunks = [
        SimpleNamespace(
            content="Invoice INV-142 was issued March 8, 2025.",
            page_number=1,
            section_heading="Invoice details",
        )
    ]

    result = asyncio.run(
        make_extraction_service(models).extract_document(
            "invoice.pdf", chunks, fields, "single"
        )
    )

    assert result == {
        "invoice_number": "INV-142",
        "total": None,
        "invoice_date": "2025-03-08",
        "paid": True,
    }
    call = models.calls[0]
    assert call["model"] == settings.gemini_chat_model
    assert call["config"].response_mime_type == "application/json"
    assert call["config"].response_schema.properties["invoice_number"].type == types.Type.STRING
    assert call["config"].response_schema.properties["invoice_number"].nullable is True
    assert "Invoice number." in call["config"].system_instruction
    assert "YYYY-MM-DD" in call["config"].system_instruction
    assert "<document name=\"invoice.pdf\">" in call["contents"]


def test_schema_complexity_400_retries_once_without_response_schema(monkeypatch):
    async def no_wait():
        return None

    monkeypatch.setattr(extraction_service, "pace_gemini_request", no_wait)
    fields = [
        ExtractionField(name="invoice_number", type="string", description="Invoice number."),
        ExtractionField(name="invoice_date", type="date", description="Invoice date."),
    ]
    complexity_error = errors.ClientError(
        400,
        {
            "error": {
                "message": (
                    "The specified schema produces a constraint that has too many states "
                    "for serving"
                )
            }
        },
    )
    models = FakeModels([complexity_error, '{"invoice_number":"INV-42","invoice_date":null}'])
    chunks = [SimpleNamespace(content="Invoice INV-42.", page_number=1, section_heading=None)]

    result = asyncio.run(
        make_extraction_service(models).extract_document(
            "invoice.pdf", chunks, fields, "single"
        )
    )

    assert result == {"invoice_number": "INV-42", "invoice_date": None}
    assert len(models.calls) == 2
    first_config, fallback_config = (call["config"] for call in models.calls)
    assert first_config.response_schema is not None
    assert fallback_config.response_mime_type == "application/json"
    assert fallback_config.response_schema is None
    assert fallback_config.response_json_schema is None
    assert "Invoice number." in fallback_config.system_instruction
    assert '"invoice_number": null' in fallback_config.system_instruction


def test_non_schema_complexity_400_is_not_retried(monkeypatch):
    async def no_wait():
        return None

    monkeypatch.setattr(extraction_service, "pace_gemini_request", no_wait)
    invalid_argument = errors.ClientError(400, {"error": {"message": "Invalid field name"}})
    models = FakeModels([invalid_argument])
    fields = [ExtractionField(name="value", type="string", description="Extract a value.")]
    chunks = [SimpleNamespace(content="A source.", page_number=1, section_heading=None)]

    with pytest.raises(errors.ClientError):
        asyncio.run(
            make_extraction_service(models).extract_document(
                "source.pdf", chunks, fields, "single"
            )
        )

    assert len(models.calls) == 1


def test_extraction_retries_gemini_429_with_retry_delay(monkeypatch):
    async def no_wait():
        return None

    monkeypatch.setattr(extraction_service, "pace_gemini_request", no_wait)
    slept = []

    async def fake_sleep(seconds):
        slept.append(seconds)

    monkeypatch.setattr(extraction_service.asyncio, "sleep", fake_sleep)
    rate_limit_error = errors.ClientError(
        429,
        {"error": {"details": [{"retryDelay": "1.5s"}]}},
    )
    models = FakeModels(['{"invoice_number": null}'])
    models.responses.insert(0, rate_limit_error)
    fields = [
        ExtractionField(
            name="invoice_number",
            type="string",
            description="Invoice number.",
        )
    ]
    chunks = [SimpleNamespace(content="No number shown.", page_number=1, section_heading=None)]

    result = asyncio.run(
        make_extraction_service(models).extract_document(
            "invoice.pdf", chunks, fields, "single"
        )
    )

    assert result == {"invoice_number": None}
    assert len(models.calls) == 2
    assert slept == [3.5]


def test_extraction_retries_transient_server_errors(monkeypatch):
    async def no_wait():
        return None

    slept = []

    async def fake_sleep(seconds):
        slept.append(seconds)

    monkeypatch.setattr(extraction_service, "pace_gemini_request", no_wait)
    monkeypatch.setattr(extraction_service.asyncio, "sleep", fake_sleep)
    models = FakeModels(
        [
            errors.ServerError(503, {"error": {"message": "Service unavailable"}}),
            '{"value":"ready"}',
        ]
    )
    fields = [ExtractionField(name="value", type="string", description="A value.")]
    chunks = [SimpleNamespace(content="A source.", page_number=1, section_heading=None)]

    result = asyncio.run(
        make_extraction_service(models).extract_document(
            "source.pdf", chunks, fields, "single"
        )
    )

    assert result == {"value": "ready"}
    assert len(models.calls) == 2
    assert slept == [2.0]


def test_extraction_reports_persistent_rate_limit_as_document_error(monkeypatch):
    async def no_wait():
        return None

    monkeypatch.setattr(extraction_service, "pace_gemini_request", no_wait)

    async def fake_sleep(seconds):
        assert seconds >= 0
        return None

    monkeypatch.setattr(extraction_service.asyncio, "sleep", fake_sleep)
    rate_limit_error = errors.ClientError(429, {"error": {"message": "Quota exceeded"}})
    models = FakeModels([rate_limit_error] * 4)
    fields = [ExtractionField(name="value", type="string", description="A value.")]
    chunks = [SimpleNamespace(content="A source.", page_number=1, section_heading=None)]

    with pytest.raises(ExtractionDocumentError, match="still rate limited"):
        asyncio.run(
            make_extraction_service(models).extract_document(
                "source.pdf", chunks, fields, "single"
            )
        )
    assert len(models.calls) == 4


def test_extraction_normalizes_currency_numbers_and_missing_fields_to_null(monkeypatch):
    async def no_wait():
        return None

    fields = [
        ExtractionField(name="total", type="number", description="Invoice total."),
        ExtractionField(name="po_number", type="string", description="Purchase order number."),
        ExtractionField(name="iban", type="string", description="Bank account IBAN."),
    ]
    models = FakeModels(['{"total":"$1,250.50","po_number":null,"iban":null}'])
    monkeypatch.setattr(extraction_service, "pace_gemini_request", no_wait)
    chunks = [
        SimpleNamespace(
            content="Invoice total is $1,250.50.",
            page_number=1,
            section_heading=None,
        )
    ]

    result = asyncio.run(
        make_extraction_service(models).extract_document(
            "invoice.pdf", chunks, fields, "single"
        )
    )

    assert result == {"total": 1250.5, "po_number": None, "iban": None}


def test_extraction_normalizer_handles_reserved_field_names():
    fields = [
        ExtractionField(name="model_config", type="string", description="Model config value."),
        ExtractionField(name="normalized_value_1", type="string", description="Another value."),
    ]

    normalized = _normalize_extracted_data(
        {"model_config": "enabled", "normalized_value_1": "present"},
        fields,
    )

    assert normalized == {
        "model_config": "enabled",
        "normalized_value_1": "present",
    }


class FakeExtractionSession:
    def __init__(self, knowledge_base, documents, chunks):
        self.knowledge_base = knowledge_base
        self.documents = documents
        self.chunks = chunks
        self.statements = []

    async def scalar(self, statement):
        self.statements.append(statement)
        return self.knowledge_base

    async def scalars(self, statement):
        self.statements.append(statement)
        if "FROM documents" in str(statement):
            return FakeResult(self.documents)
        return FakeResult(self.chunks)


def test_extraction_endpoint_scopes_documents_and_returns_typed_rows(monkeypatch):
    organization_id = uuid4()
    knowledge_base_id = uuid4()
    document_ids = [uuid4(), uuid4()]
    knowledge_base = SimpleNamespace(
        id=knowledge_base_id,
        organization_id=organization_id,
        is_active=True,
    )
    documents = [
        SimpleNamespace(
            id=document_id,
            filename=f"document-{index}.pdf",
            page_count=1,
            chunk_count=1,
        )
        for index, document_id in enumerate(document_ids, start=1)
    ]
    chunks = [SimpleNamespace(content="Invoice text", chunk_index=0)]
    db = FakeExtractionSession(knowledge_base, documents, chunks)

    class FakeExtractionService:
        async def extract_document(self, document_name, document_chunks, fields, extraction_mode):
            assert document_chunks == chunks
            assert extraction_mode == "single"
            return {field.name: document_name for field in fields}

        async def close(self):
            return None

    monkeypatch.setattr(
        extraction_api,
        "StructuredExtractionService",
        FakeExtractionService,
    )
    payload = ExtractionRunRequest(
        knowledge_base_id=knowledge_base_id,
        document_ids=document_ids,
        fields=[
            ExtractionField(
                name="vendor_name",
                type="string",
                description="Invoice vendor.",
            )
        ],
    )

    result = asyncio.run(
        extraction_api.run_extraction(
            payload,
            db,
            SimpleNamespace(organization_id=organization_id),
        )
    )

    assert [row.document_id for row in result.rows] == document_ids
    assert result.rows[0].data == {"vendor_name": "document-1.pdf"}
    assert result.rows[0].error is None
    assert result.rows[0].extraction_status == "complete"
    assert result.rows[0].fields_populated == "1/1"
    document_query = next(statement for statement in db.statements if "FROM documents" in str(statement))
    assert "documents.organization_id" in str(document_query)
    assert "documents.knowledge_base_id" in str(document_query)
    chunk_query = next(statement for statement in db.statements if "FROM document_chunks" in str(statement))
    assert "document_chunks.organization_id" in str(chunk_query)
    assert MAX_CONTEXT_CHUNKS in chunk_query.compile().params.values()


def test_list_extraction_merges_fields_across_overlapping_windows(monkeypatch):
    organization_id = uuid4()
    knowledge_base_id = uuid4()
    document_id = uuid4()
    knowledge_base = SimpleNamespace(
        id=knowledge_base_id,
        organization_id=organization_id,
        is_active=True,
    )
    document = SimpleNamespace(
        id=document_id,
        filename="courses.pdf",
        page_count=16,
        chunk_count=16,
    )
    chunks = [SimpleNamespace(content="course catalog", chunk_index=0)]
    db = FakeExtractionSession(knowledge_base, [document], chunks)

    class FakeExtractionService:
        def __init__(self):
            self.results = [
                [
                    {"course_code": "BIO-101", "credits": 3, "units": None},
                    {"course_code": "CHEM-201", "credits": 4, "units": None},
                ],
                [],
                [{"course_code": "BIO-101", "credits": None, "units": 4}],
                [],
            ]

        async def extract_document(
            self,
            document_name,
            document_chunks,
            fields,
            extraction_mode,
        ):
            assert document_name == "courses.pdf"
            assert document_chunks == chunks
            assert fields == payload.fields
            assert extraction_mode == "list"
            return self.results.pop(0)

        async def close(self):
            return None

    monkeypatch.setattr(extraction_api, "StructuredExtractionService", FakeExtractionService)
    window_delays = []

    async def no_window_delay(seconds):
        window_delays.append(seconds)

    monkeypatch.setattr(extraction_api.asyncio, "sleep", no_window_delay)
    payload = ExtractionRunRequest(
        knowledge_base_id=knowledge_base_id,
        document_ids=[document_id],
        extraction_mode="list",
        fields=[
            ExtractionField(name="course_code", type="string", description="Course identifier."),
            ExtractionField(name="credits", type="number", description="Course credits."),
            ExtractionField(name="units", type="number", description="Course units."),
        ],
    )

    result = asyncio.run(
        extraction_api.run_extraction(
            payload,
            db,
            SimpleNamespace(organization_id=organization_id),
        )
    )

    assert len(result.rows) == 2
    assert result.rows[0].data == {"course_code": "BIO-101", "credits": 3, "units": 4}
    assert result.rows[1].data == {"course_code": "CHEM-201", "credits": 4, "units": None}
    assert result.rows[0].extraction_status == "complete"
    assert result.rows[0].fields_populated == "3/3"
    assert result.rows[1].extraction_status == "partial"
    assert result.rows[1].fields_populated == "2/3"
    assert window_delays == [2.0, 2.0, 2.0]


def test_map_reduce_stops_after_nontransient_400_for_document(monkeypatch):
    organization_id = uuid4()
    knowledge_base_id = uuid4()
    document_id = uuid4()
    knowledge_base = SimpleNamespace(
        id=knowledge_base_id,
        organization_id=organization_id,
        is_active=True,
    )
    document = SimpleNamespace(
        id=document_id,
        filename="long.pdf",
        page_count=9,
        chunk_count=9,
    )
    chunks = [SimpleNamespace(content="page text", chunk_index=0)]
    db = FakeExtractionSession(knowledge_base, [document], chunks)

    class FakeExtractionService:
        instances = []

        def __init__(self):
            self.calls = 0
            self.instances.append(self)

        async def extract_document(
            self,
            document_name,
            document_chunks,
            fields,
            extraction_mode,
        ):
            self.calls += 1
            assert document_name == "long.pdf"
            assert document_chunks == chunks
            assert fields == payload.fields
            assert extraction_mode == "single"
            raise errors.ClientError(400, {"error": {"message": "Invalid argument"}})

        async def close(self):
            return None

    monkeypatch.setattr(extraction_api, "StructuredExtractionService", FakeExtractionService)
    payload = ExtractionRunRequest(
        knowledge_base_id=knowledge_base_id,
        document_ids=[document_id],
        fields=[ExtractionField(name="value", type="string", description="A value.")],
    )

    result = asyncio.run(
        extraction_api.run_extraction(
            payload,
            db,
            SimpleNamespace(organization_id=organization_id),
        )
    )

    assert result.rows[0].extraction_status == "failed"
    assert "400 INVALID_ARGUMENT" in result.rows[0].error
    assert FakeExtractionService.instances[0].calls == 1


def test_extraction_endpoint_rejects_uncompleted_or_unscoped_documents():
    organization_id = uuid4()
    knowledge_base_id = uuid4()
    knowledge_base = SimpleNamespace(
        id=knowledge_base_id,
        organization_id=organization_id,
        is_active=True,
    )
    db = FakeExtractionSession(knowledge_base, [], [])
    payload = ExtractionRunRequest(
        knowledge_base_id=knowledge_base_id,
        document_ids=[uuid4()],
        fields=[ExtractionField(name="value", type="string", description="A value.")],
    )

    with pytest.raises(HTTPException) as exception:
        asyncio.run(
            extraction_api.run_extraction(
                payload,
                db,
                SimpleNamespace(organization_id=organization_id),
            )
        )

    assert exception.value.status_code == 422
    assert "completed documents" in exception.value.detail
