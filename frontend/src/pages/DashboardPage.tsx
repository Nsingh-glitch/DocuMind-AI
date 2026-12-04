import { useQuery } from "@tanstack/react-query";
import {
  ArrowUpRight,
  ArrowRight,
  CircleHelp,
  FileStack,
  FolderKanban,
  MessageSquareText,
  Plus,
  Sparkles,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { formatBytes, formatDate } from "../lib/format";
import { EmptyState, ErrorBanner, LoadingRows, PageHeading, SectionHeader } from "../components/Primitives";

const statusNames: Record<string, string> = {
  uploaded: "Pending",
  processing: "Processing",
  ready: "Completed",
  completed: "Completed",
  failed: "Failed",
};

export function DashboardPage() {
  const dashboard = useQuery({ queryKey: ["dashboard"], queryFn: api.dashboard });
  const data = dashboard.data;
  const metrics = [
    { label: "Total documents", value: data?.total_documents ?? 0, icon: FileStack, tone: "lime" },
    { label: "Knowledge bases", value: data?.total_knowledge_bases ?? 0, icon: FolderKanban, tone: "blue" },
    { label: "Storage used", value: formatBytes(data?.total_storage_bytes ?? 0), icon: Sparkles, tone: "purple" },
    { label: "Questions asked", value: data?.total_questions ?? 0, icon: MessageSquareText, tone: "orange" },
  ];

  return (
    <div className="page-content dashboard-page">
      <PageHeading
        eyebrow="OVERVIEW"
        title="Your knowledge, at a glance"
        description="A clear view of your team's library and what needs attention."
        action={<Link className="primary-button" to="/documents"><Plus size={16} /> Add documents</Link>}
      />
      {dashboard.isError && <ErrorBanner message={dashboard.error.message} />}
      <div className="metric-grid">
        {metrics.map(({ label, value, icon: Icon, tone }) => (
          <div className="metric-card" key={label}>
            <div className="metric-top">
              <span>{label}</span>
              <span className={`metric-icon ${tone}`}><Icon size={17} /></span>
            </div>
            <strong>{dashboard.isLoading ? <span className="skeleton metric-skeleton" /> : value}</strong>
            <span className="metric-foot">{label === "Storage used" ? "Across this workspace" : "In this workspace"}</span>
          </div>
        ))}
      </div>

      <div className="dashboard-grid">
        <section className="panel recent-panel">
          <SectionHeader
            title="Recent uploads"
            detail="Your latest documents"
            action={<Link to="/documents" className="subtle-link">View all <ArrowUpRight size={14} /></Link>}
          />
          {dashboard.isLoading ? <LoadingRows count={3} /> : data?.recent_documents.length ? (
            <div className="recent-list">
              {data.recent_documents.map((document) => (
                <div className="recent-row" key={document.id}>
                  <span className="file-type-mark">{document.filename.toLowerCase().endsWith(".pdf") ? "PDF" : "DOC"}</span>
                  <span className="recent-main"><strong>{document.filename}</strong><small>{formatDate(document.created_at)}</small></span>
                  <span className={`status-pill status-${document.status}`}>{statusNames[document.status] ?? document.status}</span>
                </div>
              ))}
            </div>
          ) : <EmptyState title="Your library is ready" description="Upload your first document to make it searchable." action={<Link className="text-link" to="/documents">Browse documents <ArrowRight size={14} /></Link>} />}
        </section>

        <section className="panel status-panel">
          <SectionHeader title="Processing status" detail="Document pipeline" />
          {dashboard.isLoading ? <div className="status-skeleton"><span className="skeleton" /><span className="skeleton" /><span className="skeleton" /></div> : (
            <div className="status-summary">
              <div className="status-total">
                <div className="status-total-ring"><span>{data?.total_documents ?? 0}</span></div>
                <div><strong>Documents</strong><small>in your workspace</small></div>
              </div>
              <div className="status-breakdown">
                {["completed", "processing", "uploaded", "failed"].map((status) => {
                  const count = data?.processing_status_breakdown[status] ?? 0;
                  return (
                    <div className="status-break-row" key={status}>
                      <span className={`status-dot dot-${status}`} />
                      <span>{statusNames[status] ?? status}</span>
                      <strong>{count}</strong>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </section>
      </div>

      <div className="dashboard-bottom-grid">
        <section className="panel conversations-panel">
          <SectionHeader
            title="Recent conversations"
            detail="Your team's latest questions"
            action={<Link to="/chat" className="subtle-link">Open chat <ArrowUpRight size={14} /></Link>}
          />
          {dashboard.isLoading ? <LoadingRows count={3} /> : data?.recent_conversations.length ? (
            <div className="conversation-recent-list">
              {data.recent_conversations.map((conversation) => (
                <Link to={`/chat?conversation=${conversation.id}`} className="conversation-recent-row" key={conversation.id}>
                  <span className="conversation-mini-icon"><MessageSquareText size={16} /></span>
                  <span><strong>{conversation.title}</strong><small>{formatDate(conversation.updated_at)}</small></span>
                  <ArrowUpRight size={15} />
                </Link>
              ))}
            </div>
          ) : <EmptyState title="No conversations yet" description="Ask questions across your indexed documents." action={<Link className="text-link" to="/chat">Start a conversation <ArrowRight size={14} /></Link>} />}
        </section>
        <section className="quick-start-card">
          <div className="quick-start-orb"><CircleHelp size={24} /></div>
          <span className="page-eyebrow">YOUR AI WORKSPACE</span>
          <h2>Answers with<br />a paper trail.</h2>
          <p>Every response is grounded in your documents, with citations you can verify.</p>
          <Link className="quick-start-link" to="/chat">Start asking <ArrowRight size={15} /></Link>
          <span className="quick-card-glow" />
        </section>
      </div>
    </div>
  );
}
