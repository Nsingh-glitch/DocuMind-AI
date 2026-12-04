import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  FileStack,
  FolderKanban,
  MoreHorizontal,
  Pencil,
  Plus,
  Trash2,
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
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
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

  return (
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
  );
}
