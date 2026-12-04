import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUp,
  BookOpenText,
  Check,
  ChevronDown,
  Copy,
  FileText,
  LoaderCircle,
  MessageSquarePlus,
  MoreHorizontal,
  Pencil,
  Plus,
  Quote,
  Sparkles,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { api, streamMessage } from "../lib/api";
import type { Citation, Conversation, Message } from "../types";

type StreamPayload = Record<string, unknown>;

function isPayload(value: unknown): value is StreamPayload {
  return typeof value === "object" && value !== null;
}

function parseCitations(value: unknown): Citation[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is Citation =>
    isPayload(item) &&
    typeof item.citation_index === "number" &&
    typeof item.document_id === "string" &&
    typeof item.filename === "string" &&
    typeof item.excerpt === "string" &&
    typeof item.chunk_id === "string" &&
    (typeof item.page_number === "number" || item.page_number === null) &&
    (typeof item.section_heading === "string" || item.section_heading === null),
  );
}

export function ChatPage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialConversation = searchParams.get("conversation");
  const [knowledgeBaseId, setKnowledgeBaseId] = useState("");
  const [conversationId, setConversationId] = useState(initialConversation ?? "");
  const [draft, setDraft] = useState("");
  const [liveAnswer, setLiveAnswer] = useState("");
  const [liveCitations, setLiveCitations] = useState<Citation[]>([]);
  const [citationsByMessage, setCitationsByMessage] = useState<Record<string, Citation[]>>({});
  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(null);
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const [editingId, setEditingId] = useState("");
  const [editingTitle, setEditingTitle] = useState("");
  const [copiedId, setCopiedId] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const autoScrollRef = useRef(true);

  const knowledgeBases = useQuery({
    queryKey: ["knowledge-bases"],
    queryFn: api.knowledgeBases,
  });
  const activeKnowledgeBaseId = knowledgeBaseId || knowledgeBases.data?.[0]?.id || "";
  const conversations = useQuery({
    queryKey: ["conversations", activeKnowledgeBaseId],
    queryFn: () => api.conversations(activeKnowledgeBaseId),
    enabled: Boolean(activeKnowledgeBaseId),
  });
  const conversation = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => api.conversation(conversationId),
    enabled: Boolean(conversationId),
  });
  const createConversation = useMutation({
    mutationFn: () => api.createConversation(activeKnowledgeBaseId),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      setConversationId(created.id);
      setSearchParams({ conversation: created.id });
      setSelectedCitation(null);
      setError("");
    },
    onError: (cause) => setError(cause.message),
  });
  const renameConversation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      api.renameConversation(id, title),
    onSuccess: () => {
      setEditingId("");
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      void queryClient.invalidateQueries({ queryKey: ["conversation", conversationId] });
    },
    onError: (cause) => setError(cause.message),
  });
  const deleteConversation = useMutation({
    mutationFn: api.deleteConversation,
    onSuccess: (_result, deletedId) => {
      if (deletedId === conversationId) {
        setConversationId("");
        setSearchParams({});
        setSelectedCitation(null);
      }
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
    onError: (cause) => setError(cause.message),
  });

  useEffect(() => {
    const urlConversation = searchParams.get("conversation") ?? "";
    if (urlConversation !== conversationId) setConversationId(urlConversation);
  }, [searchParams, conversationId]);

  useEffect(() => {
    if (conversation.data && conversation.data.knowledge_base_id !== activeKnowledgeBaseId) {
      setKnowledgeBaseId(conversation.data.knowledge_base_id);
    }
  }, [conversation.data, activeKnowledgeBaseId]);

  useEffect(() => {
    if (!conversation.data) return;
    setCitationsByMessage((current) => {
      const restored = { ...current };
      for (const message of conversation.data.messages) {
        if (message.citations.length) restored[message.id] = message.citations;
      }
      return restored;
    });
  }, [conversation.data]);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "smooth") => {
    const container = scrollRef.current;
    if (container) {
      container.scrollTo({ top: container.scrollHeight, behavior });
    }
  }, []);

  const handleMessageScroll = useCallback(() => {
    const container = scrollRef.current;
    if (!container) return;
    const distanceToBottom =
      container.scrollHeight - container.scrollTop - container.clientHeight;
    autoScrollRef.current = distanceToBottom < 80;
  }, []);

  useEffect(() => {
    autoScrollRef.current = true;
    scrollToBottom("auto");
  }, [conversationId, scrollToBottom]);

  useEffect(() => {
    if (autoScrollRef.current) scrollToBottom();
  }, [conversation.data?.messages, liveAnswer, streaming, scrollToBottom]);

  const messages = conversation.data?.messages ?? [];
  const activeConversation = useMemo(
    () => conversations.data?.find((item) => item.id === conversationId),
    [conversations.data, conversationId],
  );

  const beginNewChat = () => {
    setError("");
    if (activeKnowledgeBaseId) createConversation.mutate();
  };

  const chooseConversation = (item: Conversation) => {
    setConversationId(item.id);
    setSearchParams({ conversation: item.id });
    setSelectedCitation(null);
    setError("");
  };

  const stopGeneration = () => {
    abortRef.current?.abort();
  };

  const send = async (event: FormEvent) => {
    event.preventDefault();
    const content = draft.trim();
    if (!content || !conversationId || streaming) return;
    setDraft("");
    setError("");
    setLiveAnswer("");
    setLiveCitations([]);
    setStreaming(true);
    autoScrollRef.current = true;
    scrollToBottom();
    const controller = new AbortController();
    abortRef.current = controller;
    let receivedCitations: Citation[] = [];
    try {
      for await (const item of streamMessage(conversationId, content, controller.signal)) {
        if (!isPayload(item.data)) continue;
        if (item.event === "token" && typeof item.data.text === "string") {
          const text = item.data.text;
          setLiveAnswer((value) => value + text);
        } else if (item.event === "citations") {
          receivedCitations = parseCitations(item.data.citations);
          setLiveCitations(receivedCitations);
        } else if (item.event === "error") {
          setError(typeof item.data.detail === "string" ? item.data.detail : "The answer could not be completed.");
        } else if (item.event === "done") {
          const messageId = item.data.message_id;
          if (typeof messageId === "string") {
            setCitationsByMessage((current) => ({
              ...current,
              [messageId]: receivedCitations,
            }));
          }
        }
      }
    } catch (cause) {
      if (!(cause instanceof DOMException && cause.name === "AbortError")) {
        setError(cause instanceof Error ? cause.message : "The answer could not be completed.");
      }
    } finally {
      abortRef.current = null;
      setStreaming(false);
      setLiveAnswer("");
      setLiveCitations([]);
      void queryClient.invalidateQueries({ queryKey: ["conversation", conversationId] });
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    }
  };

  const copyAnswer = async (messageId: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(messageId);
      window.setTimeout(() => setCopiedId(""), 1600);
    } catch {
      setError("Could not copy the answer. Check your browser clipboard permissions.");
    }
  };

  const openOriginal = async (citation: Citation) => {
    try {
      const { url } = await api.downloadDocument(citation.document_id);
      const page = citation.page_number ? `#page=${citation.page_number}` : "";
      window.open(`${url}${page}`, "_blank", "noopener,noreferrer");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not open the source document.");
    }
  };

  return (
    <div className="chat-page">
      <aside className="chat-history-pane">
        <div className="chat-pane-heading">
          <div className="chat-pane-title"><span className="chat-pane-icon"><MessageSquarePlus size={16} /></span><strong>Conversations</strong></div>
          <button className="icon-button" title="New chat" aria-label="New chat" onClick={beginNewChat} disabled={!activeKnowledgeBaseId || createConversation.isPending}><Plus size={17} /></button>
        </div>
        <div className="chat-kb-picker">
          <span>KNOWLEDGE BASE</span>
          <div className="chat-kb-select-wrap">
            <select value={activeKnowledgeBaseId} onChange={(event) => {
              setKnowledgeBaseId(event.target.value);
              setConversationId("");
              setSearchParams({});
              setSelectedCitation(null);
            }} aria-label="Select knowledge base">
              <option value="">Select a collection</option>
              {knowledgeBases.data?.map((base) => <option value={base.id} key={base.id}>{base.name}</option>)}
            </select>
            <ChevronDown size={14} />
          </div>
        </div>
        <button className="new-chat-button" onClick={beginNewChat} disabled={!activeKnowledgeBaseId || createConversation.isPending}>
          <Plus size={16} /> New conversation
        </button>
        <div className="history-caption"><span>RECENT</span><MoreHorizontal size={15} /></div>
        <div className="history-list">
          {conversations.isLoading ? <div className="history-loading"><span className="skeleton" /><span className="skeleton" /><span className="skeleton" /></div> : conversations.data?.map((item) => (
            <div className={`history-item ${item.id === conversationId ? "selected" : ""}`} key={item.id}>
              {editingId === item.id ? (
                <form className="history-rename" onSubmit={(event) => { event.preventDefault(); renameConversation.mutate({ id: item.id, title: editingTitle.trim() }); }}>
                  <input value={editingTitle} onChange={(event) => setEditingTitle(event.target.value)} autoFocus maxLength={300} required />
                  <button type="submit" title="Save rename"><Check size={14} /></button>
                  <button type="button" title="Cancel" onClick={() => setEditingId("")}><X size={14} /></button>
                </form>
              ) : (
                <>
                  <button className="history-item-main" onClick={() => chooseConversation(item)}>
                    <MessageSquarePlus size={15} />
                    <span>{item.title}</span>
                  </button>
                  <div className="history-item-actions">
                    <button className="icon-button" aria-label="Rename conversation" title="Rename" onClick={() => { setEditingId(item.id); setEditingTitle(item.title); }}><Pencil size={13} /></button>
                    <button className="icon-button danger-hover" aria-label="Delete conversation" title="Delete" onClick={() => { if (window.confirm("Delete this conversation?")) deleteConversation.mutate(item.id); }}><Trash2 size={13} /></button>
                  </div>
                </>
              )}
            </div>
          ))}
          {!conversations.isLoading && activeKnowledgeBaseId && !conversations.data?.length && <div className="history-empty">Your questions will show up here.</div>}
          {!activeKnowledgeBaseId && <div className="history-empty">Select a knowledge base to begin.</div>}
        </div>
        <div className="history-footer"><span className="private-mark"><span /> Private workspace</span></div>
      </aside>

      <section className="chat-center-pane">
        <div className="chat-thread-topbar">
          <div className="thread-title">
            <span className="thread-status-dot" />
            <div><strong>{activeConversation?.title ?? (conversationId ? "Conversation" : "New conversation")}</strong><small>{knowledgeBases.data?.find((item) => item.id === activeKnowledgeBaseId)?.name ?? "Select a knowledge base"}</small></div>
          </div>
          {activeConversation && <span className="thread-secure"><span /> GROUNDED CHAT</span>}
        </div>
        {error && <div className="chat-error"><span>{error}</span><button aria-label="Dismiss error" onClick={() => setError("")}><X size={15} /></button></div>}
        <div
          className={`message-scroll ${messages.length || liveAnswer ? "" : "message-scroll-empty"}`}
          ref={scrollRef}
          onScroll={handleMessageScroll}
        >
          {conversation.isLoading && conversationId && <div className="chat-loading"><LoaderCircle className="spin" size={18} /> Loading conversation…</div>}
          {!conversationId && (
            <div className="chat-welcome">
              <div className="welcome-symbol"><Sparkles size={22} /></div>
              <span className="page-eyebrow">YOUR KNOWLEDGE, IN CONTEXT</span>
              <h1>What would you like<br />to <em>understand?</em></h1>
              <p>Ask a question about your documents. Every answer comes with sources you can verify.</p>
              {activeKnowledgeBaseId ? (
                <>
                  <div className="suggestion-label">TRY ASKING</div>
                  <div className="suggestion-list">
                    {["Summarize the key ideas in my documents", "What are the most important takeaways?", "Compare the main recommendations"].map((suggestion) => (
                      <button key={suggestion} onClick={() => { beginNewChat(); setDraft(suggestion); }}>{suggestion}<ArrowUp size={14} /></button>
                    ))}
                  </div>
                  <button className="welcome-new-chat" onClick={beginNewChat}><MessageSquarePlus size={15} /> Start a conversation</button>
                </>
              ) : <p className="welcome-small">Create a knowledge base and add documents before asking questions.</p>}
            </div>
          )}
          {messages.map((message) => (
            <MessageBubble
              key={message.id}
              message={message}
              citations={citationsByMessage[message.id] ?? message.citations}
              copied={copiedId === message.id}
              onCopy={() => void copyAnswer(message.id, message.content)}
              onCitation={setSelectedCitation}
            />
          ))}
          {streaming && (
            <div className="message-row assistant-message live-message">
              <div className="assistant-avatar"><Sparkles size={15} /></div>
              <div className="message-body">
                <div className="message-author">DocuMind <span>ANSWERING</span></div>
                <div className="message-content">{liveAnswer || <span className="thinking-dots"><i /><i /><i /></span>}{liveAnswer && <span className="stream-caret" />}</div>
                {liveCitations.length > 0 && <CitationPills citations={liveCitations} onCitation={setSelectedCitation} />}
              </div>
            </div>
          )}
          <div className="scroll-end-anchor" />
        </div>
        <div className="chat-composer-area">
          {!streaming && <div className="composer-hint"><span className="composer-shield">✦</span> Answers are grounded in your selected collection</div>}
          <form className="chat-composer" onSubmit={(event) => void send(event)}>
            <textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send(event as unknown as FormEvent);
                }
              }}
              disabled={!conversationId || streaming}
              placeholder={conversationId ? "Ask a question about your documents…" : "Start a new conversation to ask a question"}
              rows={1}
              maxLength={20000}
              aria-label="Your question"
            />
            {streaming ? (
              <button type="button" className="stop-button" onClick={stopGeneration} title="Stop generation"><Square size={14} fill="currentColor" /></button>
            ) : (
              <button type="submit" className="send-button" disabled={!draft.trim() || !conversationId} aria-label="Send message"><ArrowUp size={18} /></button>
            )}
          </form>
          <div className="composer-disclaimer">DocuMind can make mistakes. Verify important information in the cited sources.</div>
        </div>
      </section>

      <aside className="source-pane">
        <div className="source-pane-header">
          <div><span className="source-pane-icon"><BookOpenText size={16} /></span><strong>Source verification</strong></div>
          <button className="icon-button source-close" aria-label="Clear selected source" onClick={() => setSelectedCitation(null)} disabled={!selectedCitation}><X size={15} /></button>
        </div>
        {selectedCitation ? (
          <div className="source-content">
            <div className="source-badge"><Quote size={14} /> CITATION [{selectedCitation.citation_index}]</div>
            <div className="source-file-card">
              <span className="source-pdf-mark">{selectedCitation.filename.toLowerCase().endsWith(".pdf") ? "PDF" : "DOC"}</span>
              <div><strong>{selectedCitation.filename}</strong><span>{selectedCitation.page_number ? `Page ${selectedCitation.page_number}` : selectedCitation.section_heading || "Document source"}</span></div>
            </div>
            {selectedCitation.section_heading && <div className="source-section-label"><span>SECTION</span><strong>{selectedCitation.section_heading}</strong></div>}
            <div className="source-excerpt-card">
              <div className="excerpt-header"><span>EXCERPT</span><span className="excerpt-match"><span /> MATCHED SOURCE</span></div>
              <blockquote>{selectedCitation.excerpt}</blockquote>
            </div>
            <button className="open-original-button" onClick={() => void openOriginal(selectedCitation)}>
              <FileText size={15} /> Open original document <ArrowUp size={14} className="open-external-icon" />
            </button>
            <p className="source-note">This passage was retrieved from the selected knowledge base and used to ground the answer.</p>
          </div>
        ) : (
          <div className="source-empty">
            <div className="source-empty-art"><BookOpenText size={24} /><span>1</span></div>
            <h3>Verify every answer</h3>
            <p>Click a citation in an answer to inspect the exact passage it came from.</p>
            <div className="source-example"><span className="example-cite">[1]</span><span>Answers link directly back to the source</span></div>
          </div>
        )}
        <div className="source-pane-footer"><span className="source-lock" /> SOURCE-VERIFIED ANSWERS</div>
      </aside>
    </div>
  );
}

function MessageBubble({
  message,
  citations,
  copied,
  onCopy,
  onCitation,
}: {
  message: Message;
  citations: Citation[];
  copied: boolean;
  onCopy: () => void;
  onCitation: (citation: Citation) => void;
}) {
  const isAssistant = message.role === "assistant";
  return (
    <div className={`message-row ${isAssistant ? "assistant-message" : "user-message"}`}>
      {isAssistant && <div className="assistant-avatar"><Sparkles size={15} /></div>}
      <div className="message-body">
        <div className="message-author">{isAssistant ? <>DocuMind <span>AI</span></> : "You"}</div>
        <div className="message-content">
          {isAssistant ? renderCitedText(message.content, citations, onCitation) : message.content}
        </div>
        {isAssistant && (
          <>
            <CitationPills citations={citations} onCitation={onCitation} />
            <div className="message-tools">
              <button onClick={onCopy}>{copied ? <Check size={13} /> : <Copy size={13} />}{copied ? "Copied" : "Copy answer"}</button>
              {message.token_count !== null && <span>{message.token_count.toLocaleString()} tokens</span>}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

function renderCitedText(
  content: string,
  citations: Citation[],
  onCitation: (citation: Citation) => void,
): ReactNode[] {
  const byIndex = new Map(citations.map((citation) => [citation.citation_index, citation]));
  const blocks = parseMarkdownBlocks(content);
  return blocks.map((block, index) => {
    if (block.type === "paragraph") {
      return (
        <p className="markdown-paragraph" key={`paragraph-${index}`}>
          {renderInlineMarkdown(block.text, byIndex, onCitation)}
        </p>
      );
    }
    if (block.type === "unordered-list") {
      return (
        <ul className="markdown-list" key={`list-${index}`}>
          {block.items.map((item, itemIndex) => (
            <li className="markdown-list-item" key={`item-${itemIndex}`}>
              {renderInlineMarkdown(item, byIndex, onCitation)}
            </li>
          ))}
        </ul>
      );
    }
    return (
      <ol className="markdown-list" key={`list-${index}`}>
        {block.items.map((item, itemIndex) => (
          <li className="markdown-list-item" key={`item-${itemIndex}`}>
            {renderInlineMarkdown(item, byIndex, onCitation)}
          </li>
        ))}
      </ol>
    );
  });
}

type MarkdownBlock =
  | { type: "paragraph"; text: string }
  | { type: "unordered-list" | "ordered-list"; items: string[] };

function parseMarkdownBlocks(content: string): MarkdownBlock[] {
  const blocks: MarkdownBlock[] = [];
  let paragraph: string[] = [];
  let listType: "unordered-list" | "ordered-list" | null = null;
  let listItems: string[] = [];

  const flushParagraph = () => {
    if (paragraph.length) {
      blocks.push({ type: "paragraph", text: paragraph.join(" ") });
      paragraph = [];
    }
  };
  const flushList = () => {
    if (listType && listItems.length) {
      blocks.push({ type: listType, items: listItems });
      listItems = [];
      listType = null;
    }
  };

  for (const line of content.split(/\r?\n/)) {
    if (!line.trim()) {
      flushParagraph();
      flushList();
      continue;
    }

    const unorderedItem = /^\s*[-*+]\s+(.+)$/.exec(line);
    const orderedItem = /^\s*\d+[.)]\s+(.+)$/.exec(line);
    const nextListType = unorderedItem
      ? "unordered-list"
      : orderedItem
        ? "ordered-list"
        : null;

    if (nextListType) {
      flushParagraph();
      if (listType && listType !== nextListType) flushList();
      listType = nextListType;
      listItems.push((unorderedItem ?? orderedItem)?.[1] ?? "");
    } else {
      flushList();
      paragraph.push(line.trim());
    }
  }

  flushParagraph();
  flushList();
  return blocks;
}

function renderInlineMarkdown(
  text: string,
  citationsByIndex: Map<number, Citation>,
  onCitation: (citation: Citation) => void,
): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[\d+\])/g).map((part, index) => {
    const citationMarker = /^\[(\d+)\]$/.exec(part);
    if (citationMarker) {
      const citation = citationsByIndex.get(Number(citationMarker[1]));
      return citation ? (
        <button
          className="inline-citation"
          key={`citation-${index}`}
          onClick={() => onCitation(citation)}
        >
          {part}
        </button>
      ) : (
        <span key={`text-${index}`}>{part}</span>
      );
    }

    const boldText = /^\*\*(.+)\*\*$/.exec(part);
    if (boldText) return <strong key={`bold-${index}`}>{boldText[1]}</strong>;

    const codeText = /^`([^`]+)`$/.exec(part);
    if (codeText) return <code key={`code-${index}`}>{codeText[1]}</code>;

    return <span key={`text-${index}`}>{part}</span>;
  });
}

function CitationPills({
  citations,
  onCitation,
}: {
  citations: Citation[];
  onCitation: (citation: Citation) => void;
}) {
  if (!citations.length) return null;
  return (
    <div className="citation-pills">
      <span className="citation-label">SOURCES</span>
      {citations.map((citation) => (
        <button className="citation-pill" key={citation.chunk_id} onClick={() => onCitation(citation)} title={`${citation.filename}${citation.page_number ? ` · page ${citation.page_number}` : ""}`}>
          <span>{citation.citation_index}</span>{citation.filename}
        </button>
      ))}
    </div>
  );
}
