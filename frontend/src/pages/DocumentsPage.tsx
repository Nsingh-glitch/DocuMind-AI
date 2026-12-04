import { useEffect, useRef, useState, type DragEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowDownToLine,
  Check,
  Clock3,
  FileText,
  LoaderCircle,
  RefreshCw,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { formatBytes, formatDate } from "../lib/format";
import type { Document, DocumentStatus } from "../types";
import { EmptyState, ErrorBanner, LoadingRows, PageHeading } from "../components/Primitives";

const MAX_FILE_BYTES = 25 * 1024 * 1024;
const ACTIVE_STATUSES: DocumentStatus[] = ["uploaded", "processing"];

function statusLabel(status: DocumentStatus): string {
  if (status === "uploaded") return "Pending";
  if (status === "ready" || status === "completed") return "Completed";
  return status[0].toUpperCase() + status.slice(1);
}

function statusIcon(status: DocumentStatus) {
  if (status === "processing") return <LoaderCircle size={13} className="spin" />;
  if (status === "completed" || status === "ready") return <Check size={13} />;
  if (status === "failed") return <AlertCircle size={13} />;
  return <Clock3 size={13} />;
}

export function DocumentsPage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [selectedKb, setSelectedKb] = useState(searchParams.get("knowledge_base_id") ?? "");
  const [files, setFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [message, setMessage] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const bases = useQuery({ queryKey: ["knowledge-bases"], queryFn: api.knowledgeBases });
  const documents = useQuery({
    queryKey: ["documents", selectedKb],
    queryFn: () => api.documents(selectedKb || undefined),
    refetchInterval: (query) =>
      query.state.data?.some((document) => ACTIVE_STATUSES.includes(document.status)) ? 2500 : false,
  });
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["documents"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };
  const upload = useMutation({
    mutationFn: () => api.uploadDocuments(selectedKb, files, setProgress),
    onSuccess: ({ documents: uploaded }) => {
      setFiles([]);
      setProgress(null);
      setMessage(`${uploaded.length} ${uploaded.length === 1 ? "document" : "documents"} uploaded and queued for indexing.`);
      refresh();
    },
    onError: (cause) => { setProgress(null); setMessage(cause.message); },
  });
  const retry = useMutation({
    mutationFn: api.retryDocument,
    onSuccess: () => { setMessage("Document queued for processing."); refresh(); },
    onError: (cause) => setMessage(cause.message),
  });
  const remove = useMutation({
    mutationFn: api.deleteDocument,
    onSuccess: () => { setMessage("Document deleted."); refresh(); },
    onError: (cause) => setMessage(cause.message),
  });

  useEffect(() => {
    const urlKb = searchParams.get("knowledge_base_id") ?? "";
    if (urlKb !== selectedKb) setSelectedKb(urlKb);
  }, [searchParams, selectedKb]);

  const validateFiles = (selected: FileList | File[]) => {
    setMessage("");
    const next = Array.from(selected);
    if (!next.length) return;
    const invalid = next.find((file) => {
      const lower = file.name.toLowerCase();
      return !lower.endsWith(".pdf") && !lower.endsWith(".docx");
    });
    if (invalid) {
      setMessage(`${invalid.name}: only PDF and DOCX files are supported.`);
      return;
    }
    const tooLarge = next.find((file) => file.size > MAX_FILE_BYTES);
    if (tooLarge) {
      setMessage(`${tooLarge.name} exceeds the 25 MB per-file limit.`);
      return;
    }
    const empty = next.find((file) => file.size === 0);
    if (empty) {
      setMessage(`${empty.name} is empty.`);
      return;
    }
    setFiles(next);
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    validateFiles(event.dataTransfer.files);
  };

  const selectKb = (id: string) => {
    setSelectedKb(id);
    if (id) setSearchParams({ knowledge_base_id: id });
    else setSearchParams({});
    setMessage("");
  };

  const openDownload = async (document: Document) => {
    try {
      const { url } = await api.downloadDocument(document.id);
      window.open(url, "_blank", "noopener,noreferrer");
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Could not download the document.");
    }
  };

  return (
    <div className="page-content">
      <PageHeading
        eyebrow="YOUR LIBRARY"
        title="Documents"
        description="Upload, organize, and track the documents that power your answers."
        action={<span className="count-chip">{documents.data?.length ?? 0} documents</span>}
      />
      {bases.isError && <ErrorBanner message={bases.error.message} />}
      {!bases.isLoading && !bases.data?.length ? (
        <div className="no-kb-notice">
          <FolderKanbanIcon />
          <span>Create a knowledge base before uploading documents.</span>
          <a href="/knowledge-bases">Create knowledge base →</a>
        </div>
      ) : (
        <>
          <section className="panel upload-panel">
            <div className="upload-panel-heading">
              <div><h2>Add documents</h2><p>PDF or DOCX · up to 25 MB each</p></div>
              <label className="kb-select-label">Add to
                <select className="text-input kb-select" value={selectedKb} onChange={(event) => selectKb(event.target.value)}>
                  <option value="">Choose a knowledge base</option>
                  {bases.data?.map((base) => <option value={base.id} key={base.id}>{base.name}</option>)}
                </select>
              </label>
            </div>
            <div
              className={`drop-zone ${dragging ? "drag-active" : ""} ${!selectedKb ? "drop-disabled" : ""}`}
              onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
              onClick={() => selectedKb && fileInput.current?.click()}
              role="button"
              tabIndex={0}
              onKeyDown={(event) => { if (event.key === "Enter" && selectedKb) fileInput.current?.click(); }}
            >
              <input ref={fileInput} className="visually-hidden" type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" multiple onChange={(event) => event.target.files && validateFiles(event.target.files)} />
              <span className="upload-icon"><UploadCloud size={22} /></span>
              <div><strong>Drop files here, or <span>browse</span></strong><small>{selectedKb ? "Select multiple PDF or DOCX documents" : "Choose a knowledge base to enable uploads"}</small></div>
            </div>
            {files.length > 0 && (
              <div className="selected-files">
                {files.map((file) => <span className="selected-file" key={`${file.name}-${file.size}`}><FileText size={14} />{file.name}<small>{formatBytes(file.size)}</small></span>)}
                <button className="text-button" onClick={() => setFiles([])}>Clear</button>
              </div>
            )}
            {progress !== null && <div className="upload-progress"><span style={{ width: `${progress}%` }} /><small>Uploading {progress}%</small></div>}
            {message && <div className={message.includes("uploaded") || message.includes("queued") || message.includes("deleted") ? "inline-success" : "inline-error"}>{message}</div>}
            <div className="upload-actions">
              <span>Files are indexed securely in your workspace.</span>
              <button className="primary-button" disabled={!selectedKb || !files.length || upload.isPending} onClick={() => { setMessage(""); upload.mutate(); }}>
                {upload.isPending ? <><span className="spinner spinner-dark" /> Uploading</> : <><UploadCloud size={16} /> Upload {files.length ? `${files.length} ${files.length === 1 ? "file" : "files"}` : "documents"}</>}
              </button>
            </div>
          </section>

          <section className="document-list-panel">
            <div className="document-list-heading">
              <div><h2>Document library</h2><p>Processing updates automatically while files are being indexed.</p></div>
              <select className="text-input filter-select" aria-label="Filter by knowledge base" value={selectedKb} onChange={(event) => selectKb(event.target.value)}>
                <option value="">All knowledge bases</option>
                {bases.data?.map((base) => <option value={base.id} key={base.id}>{base.name}</option>)}
              </select>
            </div>
            {documents.isError && <ErrorBanner message={documents.error.message} />}
            {documents.isLoading ? <LoadingRows count={5} /> : documents.data?.length ? (
              <div className="table-scroll">
                <table className="document-table">
                  <thead><tr><th>DOCUMENT</th><th>KNOWLEDGE BASE</th><th>STATUS</th><th>SIZE</th><th>ADDED</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
                  <tbody>
                    {documents.data.map((document) => {
                      const base = bases.data?.find((item) => item.id === document.knowledge_base_id);
                      return (
                        <tr key={document.id}>
                          <td><div className="doc-name"><span className={`file-type-mark ${document.filename.toLowerCase().endsWith(".pdf") ? "pdf-mark" : ""}`}>{document.filename.toLowerCase().endsWith(".pdf") ? "PDF" : "DOC"}</span><div><strong>{document.filename}</strong><small>{document.page_count ? `${document.page_count} pages · ` : ""}{document.chunk_count} chunks</small></div></div></td>
                          <td><span className="table-muted">{base?.name ?? "—"}</span></td>
                          <td><span className={`status-pill status-${document.status}`} title={document.status === "failed" ? [document.error_code, document.error_message].filter(Boolean).join(" · ") : undefined}>{statusIcon(document.status)}{statusLabel(document.status)}</span></td>
                          <td className="table-muted">{formatBytes(document.size_bytes)}</td>
                          <td className="table-muted">{formatDate(document.created_at)}</td>
                          <td><div className="table-actions">
                            {document.status === "failed" && <button className="icon-button" title="Retry processing" aria-label={`Retry ${document.filename}`} onClick={() => retry.mutate(document.id)} disabled={retry.isPending}><RefreshCw size={15} /></button>}
                            <button className="icon-button" title="Download" aria-label={`Download ${document.filename}`} onClick={() => void openDownload(document)}><ArrowDownToLine size={15} /></button>
                            <button className="icon-button danger-hover" title="Delete" aria-label={`Delete ${document.filename}`} onClick={() => { if (window.confirm(`Delete "${document.filename}"?`)) remove.mutate(document.id); }}><Trash2 size={15} /></button>
                          </div></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : <EmptyState title="No documents here yet" description="Upload PDF or DOCX files above to start building your searchable library." />}
          </section>
        </>
      )}
    </div>
  );
}

function FolderKanbanIcon() {
  return <span className="no-kb-icon"><FileText size={17} /></span>;
}
