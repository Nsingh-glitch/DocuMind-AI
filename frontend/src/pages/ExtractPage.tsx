import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  ArrowDownToLine,
  Braces,
  Check,
  ChevronDown,
  ClipboardList,
  FileText,
  LoaderCircle,
  Plus,
  Table2,
  Trash2,
} from "lucide-react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorBanner, LoadingRows, PageHeading } from "../components/Primitives";
import { api } from "../lib/api";
import type { ExtractionField, ExtractionFieldType, ExtractionResult } from "../types";

const PRESETS: Record<string, ExtractionField[]> = {
  Invoices: [
    { name: "vendor_name", type: "string", description: "Name of the company or vendor issuing the invoice." },
    { name: "invoice_number", type: "string", description: "Invoice identifier or reference number." },
    { name: "invoice_date", type: "date", description: "Date the invoice was issued, in YYYY-MM-DD format." },
    { name: "total_amount", type: "number", description: "Final invoice total, excluding no stated fees or taxes." },
  ],
  Contracts: [
    { name: "party_names", type: "string", description: "Names of the parties entering the agreement." },
    { name: "effective_date", type: "date", description: "Date the agreement becomes effective, in YYYY-MM-DD format." },
    { name: "renewal_term", type: "string", description: "Stated renewal period or renewal conditions." },
    { name: "termination_notice", type: "string", description: "Required notice period or process for termination." },
  ],
  "Syllabus / Courses": [
    { name: "course_code", type: "string", description: "Official course code or catalog number." },
    { name: "course_title", type: "string", description: "Full title of the course." },
    { name: "credits", type: "number", description: "Number of academic credits assigned to the course." },
    { name: "units", type: "number", description: "Number of course units, if stated separately from credits." },
  ],
};

const FIELD_TYPES: ExtractionFieldType[] = ["string", "number", "date", "boolean"];

function downloadFile(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

function csvValue(value: unknown): string {
  const text = value === null || value === undefined ? "" : String(value);
  return `"${text.replaceAll('"', '""')}"`;
}

function resultCsv(result: ExtractionResult): string {
  const columns = [
    "document_id",
    "document_name",
    "extraction_status",
    "fields_populated",
    "error",
    ...result.columns.map((column) => column.name),
  ];
  const lines = [
    columns.map(csvValue).join(","),
    ...result.rows.map((row) =>
      [
        row.document_id,
        row.document_name,
        row.extraction_status,
        row.fields_populated,
        row.error ?? "",
        ...result.columns.map((column) => row.data[column.name] ?? ""),
      ].map(csvValue).join(","),
    ),
  ];
  return lines.join("\r\n");
}

function displayValue(value: string | number | boolean | null): string {
  if (value === null) return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return String(value);
}

export function ExtractPage() {
  const knowledgeBases = useQuery({
    queryKey: ["knowledge-bases"],
    queryFn: api.knowledgeBases,
  });
  const [knowledgeBaseId, setKnowledgeBaseId] = useState("");
  const activeKnowledgeBaseId = knowledgeBaseId || knowledgeBases.data?.[0]?.id || "";
  const documents = useQuery({
    queryKey: ["documents", activeKnowledgeBaseId],
    queryFn: () => api.documents(activeKnowledgeBaseId),
    enabled: Boolean(activeKnowledgeBaseId),
    refetchInterval: (query) =>
      query.state.data?.some((document) =>
        document.status === "uploaded" || document.status === "processing",
      ) ? 2500 : false,
  });
  const completedDocuments = (documents.data ?? []).filter(
    (document) => document.status === "completed",
  );
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([]);
  const [fields, setFields] = useState<ExtractionField[]>([]);
  const [extractionMode, setExtractionMode] = useState<"single" | "list">("single");
  const [selectedPreset, setSelectedPreset] = useState("");
  const [customFieldOpen, setCustomFieldOpen] = useState(false);
  const [customField, setCustomField] = useState<ExtractionField>({
    name: "",
    type: "string",
    description: "",
  });
  const [resultView, setResultView] = useState<"table" | "json">("table");
  const [error, setError] = useState("");
  const extraction = useMutation({ mutationFn: api.runExtraction });

  useEffect(() => {
    if (!documents.data) return;
    const completedIds = new Set(
      documents.data
        .filter((document) => document.status === "completed")
        .map((document) => document.id),
    );
    setSelectedDocumentIds((current) => {
      const next = current.filter((id) => completedIds.has(id));
      return next.length === current.length ? current : next;
    });
  }, [documents.data]);

  const clearResult = () => {
    extraction.reset();
    setError("");
  };

  const applyPreset = (name: string) => {
    setFields(PRESETS[name].map((field) => ({ ...field })));
    setSelectedPreset(name);
    setExtractionMode(name === "Syllabus / Courses" ? "list" : "single");
    clearResult();
  };

  const updateField = (index: number, patch: Partial<ExtractionField>) => {
    setFields((current) =>
      current.map((field, fieldIndex) =>
        fieldIndex === index ? { ...field, ...patch } : field,
      ),
    );
    setSelectedPreset("");
    clearResult();
  };

  const addCustomField = (event: FormEvent) => {
    event.preventDefault();
    const name = customField.name.trim();
    const description = customField.description.trim();
    if (!/^[A-Za-z_][A-Za-z0-9_]{0,63}$/.test(name)) {
      setError("Use a field name starting with a letter or underscore, with no spaces.");
      return;
    }
    if (!description) {
      setError("Add a short description so the extractor knows what to find.");
      return;
    }
    if (fields.some((field) => field.name === name)) {
      setError("Each extraction field must have a unique name.");
      return;
    }
    setFields((current) => [...current, { ...customField, name, description }]);
    setCustomField({ name: "", type: "string", description: "" });
    setCustomFieldOpen(false);
    setSelectedPreset("");
    clearResult();
  };

  const toggleDocument = (documentId: string) => {
    if (selectedDocumentIds.includes(documentId)) {
      setSelectedDocumentIds((current) => current.filter((id) => id !== documentId));
    } else if (selectedDocumentIds.length >= 20) {
      setError("Select no more than 20 documents per extraction.");
      return;
    } else {
      setError("");
      setSelectedDocumentIds((current) => [...current, documentId]);
    }
    extraction.reset();
  };

  const runExtraction = () => {
    setError("");
    if (!activeKnowledgeBaseId) {
      setError("Select a knowledge base before running an extraction.");
      return;
    }
    if (!selectedDocumentIds.length) {
      setError("Select at least one completed document.");
      return;
    }
    if (!fields.length) {
      setError("Choose a preset or add at least one extraction field.");
      return;
    }
    if (fields.some((field) =>
      !/^[A-Za-z_][A-Za-z0-9_]{0,63}$/.test(field.name) || !field.description.trim(),
    )) {
      setError("Each field needs a valid identifier and a non-empty description.");
      return;
    }
    if (new Set(fields.map((field) => field.name)).size !== fields.length) {
      setError("Each extraction field must have a unique name.");
      return;
    }
    extraction.mutate({
      knowledge_base_id: activeKnowledgeBaseId,
      document_ids: selectedDocumentIds,
      fields,
      extraction_mode: extractionMode,
    });
  };

  const result = extraction.data;

  return (
    <div className="page-content extraction-page">
      <PageHeading
        eyebrow="DOCUMENT INTELLIGENCE"
        title="Structured extraction"
        description="Turn document details into clean, typed data you can review and export."
        action={
          <span className="count-chip">
            <ClipboardList size={13} /> {selectedDocumentIds.length} selected
          </span>
        }
      />

      {(error || knowledgeBases.isError || documents.isError || extraction.isError) && (
        <ErrorBanner
          message={
            error ||
            knowledgeBases.error?.message ||
            documents.error?.message ||
            extraction.error?.message ||
            "Could not load extraction data."
          }
        />
      )}

      {!knowledgeBases.isLoading && !knowledgeBases.data?.length ? (
        <div className="extraction-empty panel">
          <EmptyState
            title="Create a knowledge base first"
            description="Add a collection and upload documents before extracting structured data."
            action={<Link className="text-link" to="/knowledge-bases">Open knowledge bases</Link>}
          />
        </div>
      ) : (
        <>
          <section className="extraction-setup">
            <div className="panel extraction-panel">
              <div className="extraction-panel-heading">
                <span className="extraction-step">01</span>
                <div><h2>Choose documents</h2><p>Select one or more completed documents in a knowledge base.</p></div>
              </div>
              <label className="field-label extraction-kb-label">
                Knowledge base
                <span className="extraction-select-wrap">
                  <select
                    className="text-input"
                    value={activeKnowledgeBaseId}
                    onChange={(event) => {
                      setKnowledgeBaseId(event.target.value);
                      setSelectedDocumentIds([]);
                      extraction.reset();
                      setError("");
                    }}
                    disabled={knowledgeBases.isLoading}
                  >
                    {knowledgeBases.data?.map((knowledgeBase) => (
                      <option key={knowledgeBase.id} value={knowledgeBase.id}>{knowledgeBase.name}</option>
                    ))}
                  </select>
                  <ChevronDown size={14} />
                </span>
              </label>
              <div className="extraction-document-heading">
                <span>Completed documents</span>
                <small>{completedDocuments.length} available · select up to 20</small>
              </div>
              {documents.isLoading ? (
                <LoadingRows count={3} />
              ) : completedDocuments.length ? (
                <div className="extraction-document-list">
                  {completedDocuments.map((document) => {
                    const selected = selectedDocumentIds.includes(document.id);
                    return (
                      <label
                        key={document.id}
                        className={`extraction-document-option${selected ? " selected" : ""}`}
                      >
                        <input
                          type="checkbox"
                          checked={selected}
                          disabled={extraction.isPending}
                          onChange={() => toggleDocument(document.id)}
                        />
                        <span className="extraction-file-icon"><FileText size={15} /></span>
                        <span className="extraction-document-name">
                          <strong>{document.filename}</strong>
                          <small>{document.page_count ?? "—"} pages · {document.chunk_count} chunks</small>
                        </span>
                        {selected && <Check size={14} className="extraction-check" />}
                      </label>
                    );
                  })}
                </div>
              ) : (
                <div className="extraction-inline-empty">
                  <FileText size={16} />
                  <span>No completed documents in this knowledge base yet.</span>
                  <Link to="/documents">Add documents</Link>
                </div>
              )}
            </div>

            <div className="panel extraction-panel extraction-fields-panel">
              <div className="extraction-panel-heading">
                <span className="extraction-step">02</span>
                <div><h2>Define fields</h2><p>Choose what to extract. Unsupported values are returned as null.</p></div>
              </div>
              <div className="preset-heading"><span>PRESET TEMPLATES</span><small>Quick-fill common fields</small></div>
              <div className="preset-list">
                {Object.keys(PRESETS).map((name) => (
                  <button
                    key={name}
                    type="button"
                    className={`preset-button${selectedPreset === name ? " active" : ""}`}
                    onClick={() => applyPreset(name)}
                    disabled={extraction.isPending}
                  >
                    {name}
                  </button>
                ))}
              </div>
              <div className="extraction-fields-heading">
                <span>Fields <small>{fields.length}/30</small></span>
                <button
                  type="button"
                  className="add-custom-field"
                  onClick={() => setCustomFieldOpen((open) => !open)}
                  disabled={fields.length >= 30 || extraction.isPending}
                >
                  <Plus size={13} /> Add custom field
                </button>
              </div>
              {fields.length ? (
                <div className="extraction-field-list">
                  {fields.map((field, index) => (
                    <div className="extraction-field-row" key={`${field.name}-${index}`}>
                      <input
                        className="text-input extraction-field-name"
                        aria-label={`Field ${index + 1} name`}
                        value={field.name}
                        maxLength={64}
                        disabled={extraction.isPending}
                        onChange={(event) => updateField(index, { name: event.target.value })}
                      />
                      <select
                        className="text-input extraction-field-type"
                        aria-label={`${field.name || `Field ${index + 1}`} type`}
                        value={field.type}
                        disabled={extraction.isPending}
                        onChange={(event) => updateField(index, { type: event.target.value as ExtractionFieldType })}
                      >
                        {FIELD_TYPES.map((type) => <option key={type} value={type}>{type}</option>)}
                      </select>
                      <input
                        className="text-input extraction-field-description"
                        aria-label={`${field.name || `Field ${index + 1}`} description`}
                        value={field.description}
                        maxLength={1000}
                        disabled={extraction.isPending}
                        onChange={(event) => updateField(index, { description: event.target.value })}
                      />
                      <button
                        type="button"
                        className="icon-button extraction-remove-field"
                        title={`Remove ${field.name}`}
                        aria-label={`Remove ${field.name}`}
                        disabled={extraction.isPending}
                        onClick={() => {
                          setFields((current) => current.filter((_, fieldIndex) => fieldIndex !== index));
                          setSelectedPreset("");
                          clearResult();
                        }}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="extraction-fields-empty">Choose a preset or add a custom field to get started.</div>
              )}
              {customFieldOpen && (
                <form className="custom-field-builder" onSubmit={addCustomField}>
                  <input
                    className="text-input"
                    placeholder="field_name"
                    aria-label="Custom field name"
                    value={customField.name}
                    maxLength={64}
                    disabled={extraction.isPending}
                    onChange={(event) => setCustomField((current) => ({ ...current, name: event.target.value }))}
                    required
                  />
                  <select
                    className="text-input"
                    aria-label="Custom field type"
                    value={customField.type}
                    disabled={extraction.isPending}
                    onChange={(event) => setCustomField((current) => ({ ...current, type: event.target.value as ExtractionFieldType }))}
                  >
                    {FIELD_TYPES.map((type) => <option key={type} value={type}>{type}</option>)}
                  </select>
                  <input
                    className="text-input"
                    placeholder="What should be extracted?"
                    aria-label="Custom field description"
                    value={customField.description}
                    maxLength={1000}
                    disabled={extraction.isPending}
                    onChange={(event) => setCustomField((current) => ({ ...current, description: event.target.value }))}
                    required
                  />
                  <button className="small-button primary-small" type="submit" disabled={extraction.isPending}><Plus size={12} /> Add</button>
                </form>
              )}
              <div className="extraction-mode-picker" role="group" aria-label="Extraction mode">
                <span>RECORD MODE</span>
                <div>
                  <button
                    type="button"
                    className={extractionMode === "single" ? "active" : ""}
                    aria-pressed={extractionMode === "single"}
                    onClick={() => {
                      setExtractionMode("single");
                      clearResult();
                    }}
                    disabled={extraction.isPending}
                  >
                    Single record <small>1 doc → 1 row</small>
                  </button>
                  <button
                    type="button"
                    className={extractionMode === "list" ? "active" : ""}
                    aria-pressed={extractionMode === "list"}
                    onClick={() => {
                      setExtractionMode("list");
                      clearResult();
                    }}
                    disabled={extraction.isPending}
                  >
                    List of records <small>1 doc → N rows</small>
                  </button>
                </div>
              </div>
              <button
                className="primary-button extraction-run-button"
                type="button"
                onClick={runExtraction}
                disabled={extraction.isPending || !selectedDocumentIds.length || !fields.length}
              >
                {extraction.isPending
                  ? <><LoaderCircle size={15} className="spin" /> Extracting…</>
                  : <><ClipboardList size={15} /> Run extraction</>}
              </button>
            </div>
          </section>

          {result && (
            <section className="panel extraction-results">
              <div className="extraction-results-heading">
                <div>
                  <span className="page-eyebrow">EXTRACTION RESULTS</span>
                  <h2>Structured data</h2>
                  <p>
                    {new Set(result.rows.map((row) => row.document_id)).size} documents ·{" "}
                    {result.rows.length} records · {result.columns.length} fields
                  </p>
                </div>
                <div className="extraction-result-actions">
                  <div className="result-view-toggle" role="group" aria-label="Result view">
                    <button
                      type="button"
                      className={resultView === "table" ? "active" : ""}
                      onClick={() => setResultView("table")}
                    >
                      <Table2 size={14} /> Table
                    </button>
                    <button
                      type="button"
                      className={resultView === "json" ? "active" : ""}
                      onClick={() => setResultView("json")}
                    >
                      <Braces size={14} /> Raw JSON
                    </button>
                  </div>
                  <button
                    type="button"
                    className="secondary-button extraction-export"
                    onClick={() => downloadFile("documind-extraction.csv", resultCsv(result), "text/csv;charset=utf-8")}
                  >
                    <ArrowDownToLine size={14} /> Export CSV
                  </button>
                  <button
                    type="button"
                    className="secondary-button extraction-export"
                    onClick={() => downloadFile("documind-extraction.json", JSON.stringify(result, null, 2), "application/json")}
                  >
                    <ArrowDownToLine size={14} /> Download JSON
                  </button>
                </div>
              </div>
              {result.rows.some((row) => row.extraction_status === "empty_extraction") && (
                <div className="extraction-warning" role="status">
                  <strong>No fields were found in one or more documents.</strong>
                  <span>
                    Try List of Records mode or check that the document text was parsed correctly.
                  </span>
                </div>
              )}
              {resultView === "json" ? (
                <pre className="extraction-raw-json">{JSON.stringify(result, null, 2)}</pre>
              ) : (
                <div className="extraction-table-scroll">
                  <table className="extraction-table">
                    <thead>
                      <tr>
                        <th>Document</th>
                        <th>Extraction status</th>
                        <th>Fields populated</th>
                        {result.columns.map((column) => (
                          <th key={column.name}>
                            <span>{column.name}</span><small>{column.type}</small>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {result.rows.map((row, rowIndex) => (
                        <tr key={`${row.document_id}-${rowIndex}`}>
                          <td className="extraction-result-document">
                            <strong title={row.document_name}>{row.document_name}</strong>
                            {row.error && <small className="extraction-row-error" title={row.error}>{row.error}</small>}
                          </td>
                          <td>
                            <span className={`extraction-status ${row.extraction_status}`}>
                              {row.extraction_status.replaceAll("_", " ")}
                            </span>
                          </td>
                          <td>{row.fields_populated}</td>
                          {result.columns.map((column) => (
                            <td key={column.name} className={row.data[column.name] === null ? "value-missing" : ""}>
                              {displayValue(row.data[column.name] ?? null)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
