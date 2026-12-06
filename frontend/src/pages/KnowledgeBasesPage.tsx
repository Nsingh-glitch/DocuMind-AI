import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  ChevronDown,
  FileStack,
  FolderKanban,
  MoreHorizontal,
  Pencil,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { formatDate } from "../lib/format";
import { ErrorBanner, LoadingRows, PageHeading } from "../components/Primitives";

export function KnowledgeBasesPage() {
  const queryClient = useQueryClient();
  const knowledgeBases = useQuery({ queryKey: ["knowledge-bases"], queryFn: api.knowledgeBases });
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingName, setEditingName] = useState("");
  const [error, setError] = useState("");
  const [insightsKnowledgeBaseId, setInsightsKnowledgeBaseId] = useState<string | null>(null);
  const [expandedFaqIndex, setExpandedFaqIndex] = useState<number | null>(0);
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
  const selectedInsightsBase = knowledgeBases.data?.find(
    (base) => base.id === insightsKnowledgeBaseId,
  );
  const insights = useQuery({
    queryKey: ["knowledge-base-insights", insightsKnowledgeBaseId],
    queryFn: () => api.knowledgeBaseInsights(insightsKnowledgeBaseId!),
    enabled: Boolean(insightsKnowledgeBaseId),
  });
  const generateInsights = useMutation({
    mutationFn: api.generateKnowledgeBaseInsights,
    onSuccess: (response, id) => {
      queryClient.setQueryData(["knowledge-base-insights", id], response);
      setExpandedFaqIndex(0);
    },
  });
  const create = useMutation({
    mutationFn: () => api.createKnowledgeBase({ name, description: description || undefined }),
    onSuccess: () => { setName(""); setDescription(""); setError(""); void invalidate(); },
    onError: (cause) => setError(cause.message),
  });
  const rename = useMutation({
    mutationFn: ({ id, nextName }: { id: string; nextName: string }) =>
      api.updateKnowledgeBase(id, { name: nextName }),
    onSuccess: () => { setEditingId(null); setError(""); void invalidate(); },
    onError: (cause) => setError(cause.message),
  });
  const remove = useMutation({
    mutationFn: api.deleteKnowledgeBase,
    onSuccess: () => { setError(""); void invalidate(); },
    onError: (cause) => setError(cause.message),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setError("");
    create.mutate();
  };
  const openInsights = (id: string) => {
    setInsightsKnowledgeBaseId(id);
    setExpandedFaqIndex(0);
    generateInsights.reset();
  };

  return (
    <>
    <div className="page-content">
      <PageHeading
        eyebrow="CONTENT ORGANIZATION"
        title="Knowledge bases"
        description="Organize documents into focused collections for more relevant answers."
        action={<span className="count-chip">{knowledgeBases.data?.length ?? 0} collections</span>}
      />
      {(error || knowledgeBases.isError) && <ErrorBanner message={error || knowledgeBases.error?.message || "Could not load knowledge bases."} />}
      <div className="kb-layout">
        <form className="panel create-kb-card" onSubmit={submit}>
          <div className="create-kb-icon"><Plus size={18} /></div>
          <h2>Create a knowledge base</h2>
          <p>Keep related documents together and search them as a collection.</p>
          <label className="field-label">Name
            <input className="text-input" value={name} onChange={(event) => setName(event.target.value)} required maxLength={200} placeholder="e.g. Product documentation" />
          </label>
          <label className="field-label">Description <span className="optional-label">Optional</span>
            <textarea className="text-input textarea" value={description} onChange={(event) => setDescription(event.target.value)} maxLength={5000} rows={3} placeholder="What kind of knowledge belongs here?" />
          </label>
          <button className="primary-button full-button" type="submit" disabled={create.isPending}>
            {create.isPending ? <span className="spinner spinner-dark" /> : <>Create collection <ArrowRight size={15} /></>}
          </button>
        </form>

        <section className="kb-list-section">
          <div className="list-heading"><div><h2>Your collections</h2><p>Choose a collection to manage its documents.</p></div><MoreHorizontal size={19} /></div>
          {knowledgeBases.isLoading ? <LoadingRows count={4} /> : knowledgeBases.data?.length ? (
            <div className="kb-card-list">
              {knowledgeBases.data.map((base, index) => (
                <article className="kb-card" key={base.id}>
                  <div className={`kb-card-symbol kb-color-${index % 4}`}><FolderKanban size={20} /></div>
                  <div className="kb-card-content">
                    {editingId === base.id ? (
                      <form className="inline-edit" onSubmit={(event) => { event.preventDefault(); rename.mutate({ id: base.id, nextName: editingName.trim() }); }}>
                        <input className="text-input" autoFocus value={editingName} onChange={(event) => setEditingName(event.target.value)} maxLength={200} required />
                        <button className="small-button primary-small" type="submit" disabled={rename.isPending}>Save</button>
                        <button className="small-button" type="button" onClick={() => setEditingId(null)}>Cancel</button>
                      </form>
                    ) : (
                      <>
                        <Link className="kb-name-link" to={`/documents?knowledge_base_id=${base.id}`}><h3>{base.name}</h3><ArrowRight size={14} /></Link>
                        <p>{base.description || "No description added."}</p>
                      </>
                    )}
                    <div className="kb-card-meta"><span><FileStack size={13} /> Document library</span><span>Created {formatDate(base.created_at)}</span></div>
                    <button className="kb-insights-link" onClick={() => openInsights(base.id)}>
                      <Sparkles size={13} /> Insights <ArrowRight size={12} />
                    </button>
                  </div>
                  <div className="kb-card-actions">
                    <button className="icon-button" title="Rename" aria-label={`Rename ${base.name}`} onClick={() => { setEditingId(base.id); setEditingName(base.name); }}><Pencil size={15} /></button>
                    <button className="icon-button danger-hover" title="Delete" aria-label={`Delete ${base.name}`} onClick={() => { if (window.confirm(`Delete "${base.name}"? It will be hidden from your workspace.`)) remove.mutate(base.id); }}><Trash2 size={15} /></button>
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <div className="empty-panel"><div className="empty-icon"><FolderKanban size={21} /></div><h3>Start with a collection</h3><p>Create your first knowledge base to organize documents and start a focused AI chat.</p></div>
          )}
        </section>
      </div>
    </div>
    {selectedInsightsBase && (
      <div
        className="insights-backdrop"
        role="presentation"
        onMouseDown={(event) => {
          if (event.target === event.currentTarget) setInsightsKnowledgeBaseId(null);
        }}
      >
        <section
          className="insights-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="insights-dialog-title"
        >
          <header className="insights-dialog-header">
            <div className="insights-dialog-title">
              <span className="insights-dialog-icon"><Sparkles size={17} /></span>
              <div>
                <span className="page-eyebrow">KNOWLEDGE BASE INSIGHTS</span>
                <h2 id="insights-dialog-title">{selectedInsightsBase.name}</h2>
              </div>
            </div>
            <button
              className="icon-button"
              aria-label="Close insights"
              onClick={() => setInsightsKnowledgeBaseId(null)}
            >
              <X size={17} />
            </button>
          </header>
          <div className="insights-dialog-body">
            {insights.isLoading ? (
              <div className="insights-loading"><span className="spinner" /> Loading insights…</div>
            ) : insights.isError ? (
              <div className="insights-empty">
                <div className="empty-icon"><Sparkles size={20} /></div>
                <h3>Insights could not be loaded</h3>
                <p>{insights.error.message}</p>
                <button className="secondary-button" onClick={() => void insights.refetch()}>Try again</button>
              </div>
            ) : !insights.data?.insights ? (
              <div className="insights-empty">
                <div className="empty-icon"><Sparkles size={20} /></div>
                <h3>See the bigger picture</h3>
                <p>Generate an executive summary, recurring themes, and suggested questions from your completed documents.</p>
                <button
                  className="primary-button"
                  disabled={generateInsights.isPending || !insights.data?.completed_document_count}
                  onClick={() => generateInsights.mutate(selectedInsightsBase.id)}
                >
                  {generateInsights.isPending ? <><span className="spinner spinner-dark" /> Generating…</> : <><Sparkles size={14} /> Generate insights</>}
                </button>
                {!insights.data?.completed_document_count && <small>Finish indexing a document to get started.</small>}
                {generateInsights.isError && <p className="insights-error">{generateInsights.error.message}</p>}
              </div>
            ) : (
              <>
                <div className="insights-toolbar">
                  <span>{insights.data.completed_document_count} completed documents</span>
                  <button
                    className="insights-refresh"
                    disabled={generateInsights.isPending}
                    onClick={() => generateInsights.mutate(selectedInsightsBase.id)}
                  >
                    {generateInsights.isPending ? <span className="spinner" /> : <RefreshCw size={13} />}
                    {insights.data.is_stale ? "Refresh insights" : "Regenerate"}
                  </button>
                </div>
                {insights.data.is_stale && (
                  <div className="insights-stale" role="status">
                    <Sparkles size={14} /> New documents added — refresh insights for an updated view.
                  </div>
                )}
                {generateInsights.isError && <p className="insights-error">{generateInsights.error.message}</p>}
                <section className="insights-summary-card">
                  <span className="insights-section-label"><Sparkles size={13} /> EXECUTIVE SUMMARY</span>
                  <p>{insights.data.insights.summary}</p>
                </section>
                <section className="insights-section">
                  <div className="insights-section-heading">
                    <div><h3>Recurring topics</h3><span>Patterns appearing across your sources</span></div>
                    <span className="insights-count">{insights.data.insights.topics.length} themes</span>
                  </div>
                  <div className="insights-topic-grid">
                    {insights.data.insights.topics.map((topic) => (
                      <article className="insights-topic-card" key={topic.title}>
                        <div><strong>{topic.title}</strong><span>{topic.document_count} {topic.document_count === 1 ? "document" : "documents"}</span></div>
                        <p>{topic.description}</p>
                        <small>{topic.sample_documents.join(" · ")}</small>
                      </article>
                    ))}
                  </div>
                </section>
                <section className="insights-section">
                  <div className="insights-section-heading">
                    <div><h3>Suggested FAQs</h3><span>Grounded questions to explore next</span></div>
                  </div>
                  <div className="insights-faq-list">
                    {insights.data.insights.faqs.map((faq, index) => (
                      <article className="insights-faq" key={`${faq.question}-${index}`}>
                        <button
                          className="insights-faq-question"
                          aria-expanded={expandedFaqIndex === index}
                          onClick={() => setExpandedFaqIndex((current) => current === index ? null : index)}
                        >
                          <span>{faq.question}</span>
                          <ChevronDown size={15} />
                        </button>
                        {expandedFaqIndex === index && (
                          <div className="insights-faq-answer">
                            <p>{faq.answer}</p>
                            <small>{faq.source_documents.join(" · ")}</small>
                            <Link
                              className="insights-ask-link"
                              to={`/chat?knowledge_base_id=${selectedInsightsBase.id}&question=${encodeURIComponent(faq.question)}`}
                            >
                              Ask in AI Chat <ArrowRight size={13} />
                            </Link>
                          </div>
                        )}
                      </article>
                    ))}
                  </div>
                </section>
              </>
            )}
          </div>
        </section>
      </div>
    )}
    </>
  );
}
