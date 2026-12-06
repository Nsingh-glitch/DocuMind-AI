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
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Plus,
  Quote,
  Sparkles,
  Square,
  Trash,
  Trash2,
  X,
} from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { api, streamMessage } from "../lib/api";
import type { Citation, Conversation, ConversationDetail, Message } from "../types";

type StreamPayload = Record<string, unknown>;
type Toast = { message: string; kind: "success" | "error" };

function titleFromPrompt(prompt: string): string {
  const normalized = prompt.trim().replace(/\s+/g, " ");
  if (normalized.length <= 60) return normalized;
  const prefix = normalized.slice(0, 59);
  const boundary = prefix.lastIndexOf(" ");
  return `${(boundary > 0 ? prefix.slice(0, boundary) : prefix).trimEnd()}…`;
}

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
  const [knowledgeBaseId, setKnowledgeBaseId] = useState(
    () => searchParams.get("knowledge_base_id") ?? "",
  );
  const [conversationId, setConversationId] = useState(initialConversation ?? "");
  const [draft, setDraft] = useState("");
  const [liveAnswer, setLiveAnswer] = useState("");
  const [liveCitations, setLiveCitations] = useState<Citation[]>([]);
  const [citationsByMessage, setCitationsByMessage] = useState<Record<string, Citation[]>>({});
  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(null);
  const [compareEnabled, setCompareEnabled] = useState(false);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const [editingId, setEditingId] = useState("");
  const [editingTitle, setEditingTitle] = useState("");
  const [copiedId, setCopiedId] = useState("");
  const [historyCollapsed, setHistoryCollapsed] = useState(
    () => window.matchMedia("(max-width: 720px)").matches,
  );
  const [sourcePanelOpen, setSourcePanelOpen] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<Conversation | null>(null);
  const [toast, setToast] = useState<Toast | null>(null);
  const [pendingStream, setPendingStream] = useState<{
    conversationId: string;
    userMessage: Message;
    assistantMessage: Message;
  } | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const deleteButtonRef = useRef<HTMLButtonElement>(null);
  const messageRenderKeysRef = useRef(new Map<string, string>());
  const autoTitleRequestsRef = useRef(new Set<string>());
  const faqPromptSentRef = useRef("");
  const toastTimerRef = useRef<number | null>(null);
  const autoScrollRef = useRef(true);

  const showToast = useCallback((message: string, kind: Toast["kind"]) => {
    if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
    setToast({ message, kind });
    toastTimerRef.current = window.setTimeout(() => setToast(null), 3600);
  }, []);

  const knowledgeBases = useQuery({
    queryKey: ["knowledge-bases"],
    queryFn: api.knowledgeBases,
  });
  const activeKnowledgeBaseId = knowledgeBaseId || knowledgeBases.data?.[0]?.id || "";
  const documents = useQuery({
    queryKey: ["documents", activeKnowledgeBaseId],
    queryFn: () => api.documents(activeKnowledgeBaseId),
    enabled: Boolean(activeKnowledgeBaseId),
  });
  const completedDocuments = (documents.data ?? []).filter(
    (document) => document.status === "completed",
  );
  const conversations = useQuery({
    queryKey: ["conversations", activeKnowledgeBaseId],
    queryFn: () => api.conversations(activeKnowledgeBaseId),
    enabled: Boolean(activeKnowledgeBaseId),
  });
  const conversation = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => api.conversation(conversationId),
    enabled: Boolean(conversationId),
    staleTime: Infinity,
  });
  const createConversation = useMutation({
    mutationFn: () => api.createConversation(activeKnowledgeBaseId),
    onSuccess: (created) => {
      queryClient.setQueryData<ConversationDetail>(["conversation", created.id], {
        ...created,
        messages: [],
      });
      queryClient.setQueryData<Conversation[]>(["conversations", activeKnowledgeBaseId], (current) =>
        current ? [created, ...current.filter((item) => item.id !== created.id)] : [created],
      );
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      setConversationId(created.id);
      setSearchParams({ conversation: created.id });
      setSelectedCitation(null);
      setSourcePanelOpen(false);
      setError("");
      if (window.matchMedia("(max-width: 720px)").matches) setHistoryCollapsed(true);
    },
    onError: (cause) => setError(cause.message),
  });
  const renameConversation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      api.renameConversation(id, title),
    onSuccess: (updated, { id }) => {
      setEditingId("");
      queryClient.setQueryData<Conversation[]>(["conversations", activeKnowledgeBaseId], (current) =>
        current?.map((item) => item.id === id ? { ...item, title: updated.title } : item),
      );
      queryClient.setQueryData<ConversationDetail>(["conversation", id], (current) =>
        current ? { ...current, title: updated.title } : current,
      );
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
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
        setSourcePanelOpen(false);
      }
      setPendingDelete(null);
      queryClient.removeQueries({ queryKey: ["conversation", deletedId], exact: true });
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      showToast("Conversation deleted.", "success");
    },
    onError: (cause) => showToast(cause.message || "Could not delete the conversation.", "error"),
  });

  useEffect(() => {
    const urlConversation = searchParams.get("conversation") ?? "";
    if (urlConversation !== conversationId) setConversationId(urlConversation);
  }, [searchParams, conversationId]);

  useEffect(() => {
    const urlKnowledgeBase = searchParams.get("knowledge_base_id");
    if (urlKnowledgeBase && urlKnowledgeBase !== knowledgeBaseId) {
      setKnowledgeBaseId(urlKnowledgeBase);
      setConversationId("");
      setSelectedCitation(null);
      setSourcePanelOpen(false);
    }
  }, [searchParams, knowledgeBaseId]);

  useEffect(() => {
    if (conversation.data && conversation.data.knowledge_base_id !== activeKnowledgeBaseId) {
      setKnowledgeBaseId(conversation.data.knowledge_base_id);
    }
  }, [conversation.data, activeKnowledgeBaseId]);

  useEffect(() => {
    setCompareEnabled(false);
    setSelectedDocumentIds([]);
  }, [activeKnowledgeBaseId]);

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

  useEffect(() => {
    const detail = conversation.data;
    if (
      !detail ||
      (detail.title.trim() && detail.title.trim().toLowerCase() !== "new conversation") ||
      autoTitleRequestsRef.current.has(detail.id)
    ) return;

    const firstPrompt = detail.messages.find((message) => message.role === "user")?.content;
    if (!firstPrompt?.trim()) return;

    const title = titleFromPrompt(firstPrompt);
    autoTitleRequestsRef.current.add(detail.id);
    const { messages: _messages, ...conversationRow } = detail;
    queryClient.setQueryData<ConversationDetail>(["conversation", detail.id], (current) =>
      current ? { ...current, title } : current,
    );
    queryClient.setQueryData<Conversation[]>(["conversations", detail.knowledge_base_id], (current) =>
      current
        ? current.map((item) => item.id === detail.id ? { ...item, title } : item)
        : [{ ...conversationRow, title }],
    );
    void api.renameConversation(detail.id, title).catch((cause: unknown) => {
      setError(cause instanceof Error ? cause.message : "Could not save the conversation title.");
    });
  }, [conversation.data, queryClient]);

  useEffect(() => {
    if (!activeKnowledgeBaseId || streaming || conversation.isLoading) return;
    const frame = window.requestAnimationFrame(() => {
      if (!textareaRef.current?.disabled) textareaRef.current?.focus();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [activeKnowledgeBaseId, conversation.isLoading, conversationId, streaming]);

  useEffect(() => {
    const handleTypeAnywhere = (event: KeyboardEvent) => {
      if (
        event.key.length !== 1 ||
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        event.isComposing ||
        streaming ||
        pendingDelete ||
        !activeKnowledgeBaseId
      ) return;

      const target = event.target;
      if (!(target instanceof HTMLElement)) return;
      if (
        target === textareaRef.current ||
        target.closest("input, textarea, select, [contenteditable='true'], [role='textbox'], [role='dialog'], [aria-modal='true']") ||
        document.querySelector("[role='dialog'], [aria-modal='true']")
      ) return;

      const textarea = textareaRef.current;
      if (!textarea || textarea.disabled) return;
      event.preventDefault();
      textarea.focus();
      setDraft((current) => current + event.key);
      window.requestAnimationFrame(() => {
        const end = textarea.value.length;
        textarea.setSelectionRange(end, end);
      });
    };

    window.addEventListener("keydown", handleTypeAnywhere);
    return () => window.removeEventListener("keydown", handleTypeAnywhere);
  }, [activeKnowledgeBaseId, pendingDelete, streaming]);

  useEffect(() => {
    if (!pendingDelete) return;
    const frame = window.requestAnimationFrame(() => deleteButtonRef.current?.focus());
    const handleModalKeys = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !deleteConversation.isPending) {
        setPendingDelete(null);
      } else if (event.key === "Enter" && !deleteConversation.isPending) {
        event.preventDefault();
        deleteConversation.mutate(pendingDelete.id);
      }
    };
    window.addEventListener("keydown", handleModalKeys);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener("keydown", handleModalKeys);
    };
  }, [deleteConversation.isPending, deleteConversation.mutate, pendingDelete]);

  useEffect(() => () => {
    if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
  }, []);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(Math.max(textarea.scrollHeight, 34), 160)}px`;
  }, [draft]);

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
  const visibleMessages = pendingStream?.conversationId === conversationId
    ? [
      ...messages,
      pendingStream.userMessage,
      {
        ...pendingStream.assistantMessage,
        content: liveAnswer,
        citations: liveCitations,
      },
    ]
    : messages;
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
    setSourcePanelOpen(false);
    setError("");
    if (window.matchMedia("(max-width: 720px)").matches) setHistoryCollapsed(true);
  };

  const stopGeneration = () => {
    abortRef.current?.abort();
  };

  const send = async (event?: FormEvent, promptOverride?: string) => {
    event?.preventDefault();
    const content = (promptOverride ?? draft).trim();
    if (!content || streaming || !activeKnowledgeBaseId) return;
    if (conversationId && (!conversation.data || conversation.isLoading)) return;

    let targetConversationId = conversationId;
    let targetConversation = conversations.data?.find((item) => item.id === targetConversationId)
      ?? (conversationId === targetConversationId ? conversation.data : undefined);
    if (!targetConversationId) {
      try {
        targetConversation = await createConversation.mutateAsync();
        targetConversationId = targetConversation.id;
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "Could not start a conversation.");
        return;
      }
    }

    const firstSavedPrompt = targetConversationId === conversationId
      ? conversation.data?.messages.find((message) => message.role === "user")?.content
      : undefined;
    const nextTitle = titleFromPrompt(firstSavedPrompt ?? content);
    if (
      targetConversation &&
      (!targetConversation.title.trim() || targetConversation.title.trim().toLowerCase() === "new conversation")
    ) {
      await queryClient.cancelQueries({
        queryKey: ["conversations", activeKnowledgeBaseId],
        exact: true,
      });
      const autoTitledConversation = { ...targetConversation, title: nextTitle };
      queryClient.setQueryData<Conversation[]>(["conversations", activeKnowledgeBaseId], (current) =>
        current
          ? current.map((item) => item.id === targetConversationId ? autoTitledConversation : item)
          : [autoTitledConversation],
      );
      queryClient.setQueryData<ConversationDetail>(["conversation", targetConversationId], (current) =>
        current ? { ...current, title: nextTitle } : current,
      );
    }

    const localUserId = `local-user-${crypto.randomUUID()}`;
    const localAssistantId = `local-assistant-${crypto.randomUUID()}`;
    const createdAt = new Date().toISOString();
    const userMessage: Message = {
      id: localUserId,
      conversation_id: targetConversationId,
      role: "user",
      content,
      token_count: null,
      created_at: createdAt,
      citations: [],
    };
    const assistantMessage: Message = {
      id: localAssistantId,
      conversation_id: targetConversationId,
      role: "assistant",
      content: "",
      token_count: null,
      created_at: createdAt,
      citations: [],
    };
    messageRenderKeysRef.current.set(localUserId, localUserId);
    messageRenderKeysRef.current.set(localAssistantId, localAssistantId);
    setPendingStream({ conversationId: targetConversationId, userMessage, assistantMessage });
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
    let answerText = "";
    let persistedUserMessageId = "";
    let assistantMessageId = "";
    let candidateTokens = 0;
    try {
      const shouldCompare = compareEnabled && selectedDocumentIds.length >= 2;
      for await (const item of streamMessage(
        targetConversationId,
        content,
        controller.signal,
        shouldCompare
          ? { documentIds: selectedDocumentIds, mode: "compare" }
          : { mode: "chat" },
      )) {
        if (!isPayload(item.data)) continue;
        if (item.event === "token" && typeof item.data.text === "string") {
          const text = item.data.text;
          answerText += text;
          setLiveAnswer(answerText);
        } else if (item.event === "citations") {
          receivedCitations = parseCitations(item.data.citations);
          setLiveCitations(receivedCitations);
        } else if (item.event === "error") {
          if (typeof item.data.user_message_id === "string") {
            persistedUserMessageId = item.data.user_message_id;
          }
          setError(typeof item.data.detail === "string" ? item.data.detail : "The answer could not be completed.");
        } else if (item.event === "done") {
          if (typeof item.data.user_message_id === "string") persistedUserMessageId = item.data.user_message_id;
          if (typeof item.data.message_id === "string") assistantMessageId = item.data.message_id;
          if (isPayload(item.data.usage) && typeof item.data.usage.candidates_tokens === "number") {
            candidateTokens = item.data.usage.candidates_tokens;
          }
        }
      }
    } catch (cause) {
      if (!(cause instanceof DOMException && cause.name === "AbortError")) {
        setError(cause instanceof Error ? cause.message : "The answer could not be completed.");
      }
    } finally {
      abortRef.current = null;
      const persistedMessages: Message[] = [];
      if (persistedUserMessageId) {
        const persistedUser: Message = {
          ...userMessage,
          id: persistedUserMessageId,
        };
        messageRenderKeysRef.current.set(persistedUserMessageId, localUserId);
        persistedMessages.push(persistedUser);
      }
      if (assistantMessageId && persistedUserMessageId) {
        const persistedAssistant: Message = {
          ...assistantMessage,
          id: assistantMessageId,
          content: answerText,
          token_count: candidateTokens,
          citations: receivedCitations,
        };
        messageRenderKeysRef.current.set(assistantMessageId, localAssistantId);
        persistedMessages.push(persistedAssistant);
        setCitationsByMessage((current) => ({ ...current, [assistantMessageId]: receivedCitations }));
      }
      if (persistedMessages.length) {
        queryClient.setQueryData<ConversationDetail>(["conversation", targetConversationId], (current) => {
          if (!current) return current;
          const existingIds = new Set(current.messages.map((message) => message.id));
          return {
            ...current,
            messages: [
              ...current.messages,
              ...persistedMessages.filter((message) => !existingIds.has(message.id)),
            ],
          };
        });
      } else {
        void queryClient.invalidateQueries({ queryKey: ["conversation", targetConversationId] });
      }
      setPendingStream(null);
      setStreaming(false);
      setLiveAnswer("");
      setLiveCitations([]);
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    }
  };

  useEffect(() => {
    const question = searchParams.get("question");
    const requestedKnowledgeBase = searchParams.get("knowledge_base_id");
    if (!question || !requestedKnowledgeBase) {
      faqPromptSentRef.current = "";
      return;
    }
    if (
      activeKnowledgeBaseId !== requestedKnowledgeBase
      || streaming
      || createConversation.isPending
      || (Boolean(conversationId) && conversation.isLoading)
    ) return;

    const requestKey = `${requestedKnowledgeBase}\u0000${question}`;
    if (faqPromptSentRef.current === requestKey) return;
    faqPromptSentRef.current = requestKey;
    setDraft(question);
    void send(undefined, question);
  }, [
    activeKnowledgeBaseId,
    conversation.isLoading,
    conversationId,
    createConversation.isPending,
    searchParams,
    streaming,
  ]);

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

  const selectCitation = (citation: Citation) => {
    setSelectedCitation(citation);
    setSourcePanelOpen(true);
  };

  return (
    <>
    <div className={`chat-page ${historyCollapsed ? "history-collapsed" : ""} ${sourcePanelOpen ? "source-open" : ""}`}>
      {!historyCollapsed && <button className="history-backdrop" aria-label="Close conversation history" onClick={() => setHistoryCollapsed(true)} />}
      <aside className="chat-history-pane">
        {historyCollapsed ? (
          <div className="chat-pane-heading collapsed-heading">
            <button className="icon-button" title="Expand conversations" aria-label="Expand conversations" onClick={() => setHistoryCollapsed(false)}><PanelLeftOpen size={17} /></button>
          </div>
        ) : <>
        <div className="chat-pane-heading">
          <div className="chat-pane-title"><span className="chat-pane-icon"><MessageSquarePlus size={16} /></span><strong>Conversations</strong></div>
          <button className="icon-button" title="Collapse conversations" aria-label="Collapse conversations" onClick={() => setHistoryCollapsed(true)}><PanelLeftClose size={17} /></button>
        </div>
        <div className="chat-kb-picker">
          <span>KNOWLEDGE BASE</span>
          <div className="chat-kb-select-wrap">
            <select value={activeKnowledgeBaseId} onChange={(event) => {
              setKnowledgeBaseId(event.target.value);
              setConversationId("");
              setSearchParams({});
              setSelectedCitation(null);
              setSourcePanelOpen(false);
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
                    <button className="icon-button danger-hover" aria-label="Delete conversation" title="Delete" onClick={() => setPendingDelete(item)}><Trash2 size={13} /></button>
                  </div>
                </>
              )}
            </div>
          ))}
          {!conversations.isLoading && activeKnowledgeBaseId && !conversations.data?.length && <div className="history-empty">Your questions will show up here.</div>}
          {!activeKnowledgeBaseId && <div className="history-empty">Select a knowledge base to begin.</div>}
        </div>
        <div className="history-footer"><span className="private-mark"><span /> Private workspace</span></div>
        </>}
      </aside>

      <section className="chat-center-pane">
        <div className="chat-thread-topbar">
          <div className="thread-title">
            <button className="icon-button mobile-history-toggle" title={historyCollapsed ? "Open conversations" : "Close conversations"} aria-label={historyCollapsed ? "Open conversations" : "Close conversations"} onClick={() => setHistoryCollapsed((collapsed) => !collapsed)}>
              {historyCollapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
            </button>
            <span className="thread-status-dot" />
            <div><strong>{activeConversation?.title ?? (conversationId ? "Conversation" : "New conversation")}</strong><small>{knowledgeBases.data?.find((item) => item.id === activeKnowledgeBaseId)?.name ?? "Select a knowledge base"}</small></div>
          </div>
          {activeConversation && <span className="thread-secure"><span /> GROUNDED CHAT</span>}
        </div>
        {error && <div className="chat-error"><span>{error}</span><button aria-label="Dismiss error" onClick={() => setError("")}><X size={15} /></button></div>}
        <div
          className={`message-scroll ${visibleMessages.length || conversationId ? "" : "message-scroll-empty"}`}
          ref={scrollRef}
          onScroll={handleMessageScroll}
        >
          {conversation.isLoading && conversationId && <div className="chat-loading"><LoaderCircle className="spin" size={18} /> Loading conversation…</div>}
          {conversationId && !conversation.isLoading && visibleMessages.length === 0 && (
            <div className="empty-conversation-greeting">
              <div className="assistant-avatar"><Sparkles size={15} /></div>
              <div><strong>Hello! How can I help you explore your documents today?</strong><p>Ask a question about {knowledgeBases.data?.find((item) => item.id === activeKnowledgeBaseId)?.name ?? "this knowledge base"} to get started.</p></div>
            </div>
          )}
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
          {visibleMessages.map((message) => (
            <MessageBubble
              key={messageRenderKeysRef.current.get(message.id) ?? message.id}
              message={message}
              citations={citationsByMessage[message.id] ?? message.citations}
              copied={copiedId === message.id}
              onCopy={() => void copyAnswer(message.id, message.content)}
              onCitation={selectCitation}
              streaming={streaming && message.id === pendingStream?.assistantMessage.id}
            />
          ))}
          <div className="scroll-end-anchor" />
        </div>
        <div className="chat-composer-area">
          {activeKnowledgeBaseId && (
            <div className={`compare-bar${compareEnabled ? " compare-bar-open" : ""}`}>
              <div className="compare-bar-heading">
                <button
                  type="button"
                  className={`compare-toggle${compareEnabled ? " active" : ""}`}
                  aria-pressed={compareEnabled}
                  onClick={() => {
                    if (compareEnabled) setSelectedDocumentIds([]);
                    setCompareEnabled(!compareEnabled);
                  }}
                >
                  <BookOpenText size={13} />
                  <span>Compare docs</span>
                  <i />
                </button>
                {compareEnabled && selectedDocumentIds.length >= 2 ? (
                  <span className="compare-badge">
                    Comparing {selectedDocumentIds.length} documents
                  </span>
                ) : compareEnabled ? (
                  <span className="compare-hint">Select at least two</span>
                ) : null}
              </div>
              {compareEnabled && (
                <div className="compare-document-list">
                  {documents.isLoading ? (
                    <span className="compare-empty">Loading completed documents…</span>
                  ) : documents.isError ? (
                    <span className="compare-empty compare-error">{documents.error.message}</span>
                  ) : completedDocuments.length ? (
                    completedDocuments.map((document) => {
                      const selected = selectedDocumentIds.includes(document.id);
                      return (
                        <button
                          key={document.id}
                          type="button"
                          className={`compare-document-chip${selected ? " selected" : ""}`}
                          aria-pressed={selected}
                          title={document.filename}
                          onClick={() => setSelectedDocumentIds((current) =>
                            selected
                              ? current.filter((id) => id !== document.id)
                              : [...current, document.id],
                          )}
                        >
                          <FileText size={12} />
                          <span>{document.filename}</span>
                          {selected && <Check size={12} />}
                        </button>
                      );
                    })
                  ) : (
                    <span className="compare-empty">
                      Add and finish indexing at least two documents to compare them.
                    </span>
                  )}
                </div>
              )}
            </div>
          )}
          {!streaming && <div className="composer-hint"><span className="composer-shield">✦</span> Answers are grounded in your selected collection</div>}
          <form className="chat-composer" onSubmit={(event) => void send(event)}>
            <textarea
              ref={textareaRef}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send(event as unknown as FormEvent);
                }
              }}
              disabled={!activeKnowledgeBaseId || streaming || createConversation.isPending || (Boolean(conversationId) && conversation.isLoading)}
              placeholder={conversationId ? "Ask a question about your documents…" : activeKnowledgeBaseId ? "Ask a question to start a conversation…" : "Select a knowledge base to begin"}
              rows={1}
              maxLength={20000}
              aria-label="Your question"
            />
            {streaming ? (
              <button type="button" className="stop-button" onClick={stopGeneration} title="Stop generation"><Square size={14} fill="currentColor" /></button>
            ) : (
              <button type="submit" className="send-button" disabled={!draft.trim() || !activeKnowledgeBaseId || createConversation.isPending || (Boolean(conversationId) && conversation.isLoading)} aria-label="Send message"><ArrowUp size={18} /></button>
            )}
          </form>
          <div className="composer-disclaimer">DocuMind can make mistakes. Verify important information in the cited sources.</div>
        </div>
      </section>

      <aside className="source-pane" aria-hidden={!sourcePanelOpen}>
        <div className="source-pane-header">
          <div><span className="source-pane-icon"><BookOpenText size={16} /></span><strong>Source verification</strong></div>
          <button className="icon-button source-close" aria-label="Close source verification" title="Close source verification" onClick={() => { setSelectedCitation(null); setSourcePanelOpen(false); }} disabled={!sourcePanelOpen}><X size={15} /></button>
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
    {pendingDelete && (
      <div className="chat-modal-backdrop" onMouseDown={(event) => {
        if (event.target === event.currentTarget && !deleteConversation.isPending) setPendingDelete(null);
      }}>
        <section className="chat-delete-modal" role="dialog" aria-modal="true" aria-labelledby="delete-conversation-title">
          <div className="delete-modal-icon"><Trash size={18} /></div>
          <h2 id="delete-conversation-title">Delete conversation?</h2>
          <p>This will permanently delete <strong>{pendingDelete.title}</strong> and its messages.</p>
          <div className="delete-modal-actions">
            <button className="secondary-button" onClick={() => setPendingDelete(null)} disabled={deleteConversation.isPending}>Cancel</button>
            <button ref={deleteButtonRef} className="delete-confirm-button" onClick={() => deleteConversation.mutate(pendingDelete.id)} disabled={deleteConversation.isPending}>
              {deleteConversation.isPending ? <><LoaderCircle className="spin" size={15} /> Deleting…</> : "Delete conversation"}
            </button>
          </div>
        </section>
      </div>
    )}
    {toast && (
      <div className={`chat-toast ${toast.kind}`} role={toast.kind === "error" ? "alert" : "status"}>
        {toast.kind === "success" ? <Check size={16} /> : <X size={16} />}
        <span>{toast.message}</span>
        <button aria-label="Dismiss notification" onClick={() => setToast(null)}><X size={14} /></button>
      </div>
    )}
    </>
  );
}

function MessageBubble({
  message,
  citations,
  copied,
  onCopy,
  onCitation,
  streaming = false,
}: {
  message: Message;
  citations: Citation[];
  copied: boolean;
  onCopy: () => void;
  onCitation: (citation: Citation) => void;
  streaming?: boolean;
}) {
  const isAssistant = message.role === "assistant";
  return (
    <div className={`message-row ${isAssistant ? "assistant-message" : "user-message"}`}>
      {isAssistant && <div className="assistant-avatar"><Sparkles size={15} /></div>}
      <div className="message-body">
        <div className="message-author">{isAssistant ? <>DocuMind <span>{streaming ? "ANSWERING" : "AI"}</span></> : "You"}</div>
        <div className="message-content">
          {streaming && !message.content
            ? <span className="searching-indicator" role="status"><i />Searching your documents...</span>
            : streaming || !isAssistant
              ? message.content
              : renderCitedText(message.content, citations, onCitation)}
          {streaming && message.content && <span className="stream-caret" />}
        </div>
        {isAssistant && (
          <>
            <CitationPills citations={citations} onCitation={onCitation} />
            {!streaming && <div className="message-tools">
              <button onClick={onCopy}>{copied ? <Check size={13} /> : <Copy size={13} />}{copied ? "Copied" : "Copy answer"}</button>
              {message.token_count !== null && <span>{message.token_count.toLocaleString()} tokens</span>}
            </div>}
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
    if (block.type === "table") {
      return (
        <div className="markdown-table-scroll" key={`table-${index}`}>
          <table className="markdown-table">
            <thead>
              <tr>
                {block.headers.map((cell, cellIndex) => (
                  <th key={`header-${cellIndex}`}>
                    {renderInlineMarkdown(cell, byIndex, onCitation)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, rowIndex) => (
                <tr key={`row-${rowIndex}`}>
                  {block.headers.map((_, cellIndex) => (
                    <td key={`cell-${cellIndex}`}>
                      {renderInlineMarkdown(row[cellIndex] ?? "", byIndex, onCitation)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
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
  | { type: "table"; headers: string[]; rows: string[][] }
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

  const lines = content.split(/\r?\n/);
  const parseTableCells = (line: string) =>
    line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
  const isTableDelimiter = (line: string) => {
    const cells = parseTableCells(line);
    return cells.length >= 2 && cells.every((cell) => /^:?-{3,}:?$/.test(cell));
  };

  for (let lineIndex = 0; lineIndex < lines.length; lineIndex += 1) {
    const line = lines[lineIndex];
    if (
      line.includes("|") &&
      lineIndex + 1 < lines.length &&
      isTableDelimiter(lines[lineIndex + 1])
    ) {
      flushParagraph();
      flushList();
      const headers = parseTableCells(line);
      const rows: string[][] = [];
      lineIndex += 2;
      while (
        lineIndex < lines.length &&
        lines[lineIndex].trim() &&
        lines[lineIndex].includes("|")
      ) {
        rows.push(parseTableCells(lines[lineIndex]));
        lineIndex += 1;
      }
      lineIndex -= 1;
      blocks.push({ type: "table", headers, rows });
      continue;
    }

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
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[\d+\]|\*[^*\n]+\*|_[^_\n]+_)/g).map((part, index) => {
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
    if (boldText) {
      return (
        <strong key={`bold-${index}`}>
          {renderInlineMarkdown(boldText[1], citationsByIndex, onCitation)}
        </strong>
      );
    }

    const italicText = /^\*([^*\n]+)\*$/.exec(part) ?? /^_([^_\n]+)_$/.exec(part);
    if (italicText) {
      return (
        <em key={`italic-${index}`}>
          {renderInlineMarkdown(italicText[1], citationsByIndex, onCitation)}
        </em>
      );
    }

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
  const groupedCitations = new Map<string, Citation[]>();
  for (const citation of citations) {
    const group = groupedCitations.get(citation.document_id) ?? [];
    group.push(citation);
    groupedCitations.set(citation.document_id, group);
  }
  return (
    <div className="citation-pills">
      <span className="citation-label">SOURCES</span>
      {[...groupedCitations.entries()].map(([documentId, documentCitations]) => (
        <div className="citation-source-group" key={documentId}>
          <span className="citation-source-filename" title={documentCitations[0].filename}>
            {documentCitations[0].filename}
          </span>
          <div className="citation-source-pages">
            {documentCitations.map((citation) => (
              <button
                className="citation-pill"
                key={citation.chunk_id}
                onClick={() => onCitation(citation)}
                title={`${citation.filename}${citation.page_number ? ` — p. ${citation.page_number}` : ""}${citation.section_heading ? ` · ${citation.section_heading}` : ""}`}
              >
                <span>[{citation.citation_index}]</span>
                {citation.page_number ? `p. ${citation.page_number}` : "source"}
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
