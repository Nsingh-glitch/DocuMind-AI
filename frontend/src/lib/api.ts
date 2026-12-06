import type {
  AnalyticsDashboard,
  Conversation,
  ConversationDetail,
  Document,
  DocumentStatusRead,
  ExtractionField,
  ExtractionResult,
  GoogleDriveOAuthStart,
  GoogleDrivePickerToken,
  GoogleDriveSyncResponse,
  KnowledgeBase,
  KnowledgeBaseInsightsResponse,
  IntegrationsResponse,
  NotionConnection,
  NotionOAuthStart,
  NotionPagesResponse,
  NotionSyncResponse,
  Organization,
  OrganizationMembership,
  User,
} from "../types";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function requestHeaders(path?: string, init?: RequestInit): Headers {
  const headers = new Headers(init?.headers);
  const token = localStorage.getItem("documind.token");
  const organizationId = localStorage.getItem("documind.organizationId");
  const isLoginOrRegister =
    path === "/api/auth/login" || path === "/api/auth/register";
  const skipsOrganization =
    path?.startsWith("/api/auth/") || path?.startsWith("/api/organizations");
  if (isLoginOrRegister) headers.delete("Authorization");
  else if (token) headers.set("Authorization", `Bearer ${token}`);
  if (skipsOrganization) headers.delete("X-Organization-Id");
  else if (organizationId) headers.set("X-Organization-Id", organizationId);
  if (init?.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return headers;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: requestHeaders(path, init),
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body: unknown = await response.json();
      if (typeof body === "object" && body !== null && "detail" in body) {
        const detail = (body as { detail: unknown }).detail;
        message = typeof detail === "string" ? detail : JSON.stringify(detail);
      }
    } catch {
      // Keep the HTTP status message when the server does not return JSON.
    }
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  register: (payload: {
    email: string;
    full_name: string;
    password: string;
    avatar_id?: string | null;
  }) =>
    request<User>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  login: (payload: { email: string; password: string }) =>
    request<{ access_token: string; token_type: "bearer"; avatar_id: string | null }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateProfile: (payload: { full_name?: string; avatar_id?: string }) =>
    request<User>("/api/auth/me", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  logout: () => request<void>("/api/auth/logout", { method: "POST" }),
  me: () => request<User>("/api/auth/me"),
  organizations: () => request<OrganizationMembership[]>("/api/organizations"),
  createOrganization: (name: string) =>
    request<Organization>("/api/organizations", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),
  knowledgeBases: () => request<KnowledgeBase[]>("/api/knowledge-bases"),
  createKnowledgeBase: (payload: { name: string; description?: string }) =>
    request<KnowledgeBase>("/api/knowledge-bases", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateKnowledgeBase: (
    id: string,
    payload: { name?: string; description?: string | null },
  ) =>
    request<KnowledgeBase>(`/api/knowledge-bases/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteKnowledgeBase: (id: string) =>
    request<void>(`/api/knowledge-bases/${id}`, { method: "DELETE" }),
  knowledgeBaseInsights: (id: string) =>
    request<KnowledgeBaseInsightsResponse>(`/api/knowledge-bases/${id}/insights`),
  generateKnowledgeBaseInsights: (id: string) =>
    request<KnowledgeBaseInsightsResponse>(
      `/api/knowledge-bases/${id}/insights/generate`,
      { method: "POST" },
    ),
  integrations: () => request<IntegrationsResponse>("/api/integrations"),
  startNotionOAuth: () =>
    request<NotionOAuthStart>("/api/integrations/notion/oauth/start"),
  startGoogleDriveOAuth: () =>
    request<GoogleDriveOAuthStart>("/api/integrations/google-drive/oauth/start"),
  googleDrivePickerToken: () =>
    request<GoogleDrivePickerToken>("/api/integrations/google-drive/picker-token"),
  syncGoogleDriveFiles: (payload: {
    knowledge_base_id: string;
    file_ids: string[];
  }) =>
    request<GoogleDriveSyncResponse>("/api/integrations/google-drive/sync", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  resyncGoogleDriveFiles: (knowledge_base_id: string) =>
    request<GoogleDriveSyncResponse>("/api/integrations/google-drive/resync", {
      method: "POST",
      body: JSON.stringify({ knowledge_base_id }),
    }),
  connectNotionToken: (token: string) =>
    request<NotionConnection>("/api/integrations/notion/connect-token", {
      method: "POST",
      body: JSON.stringify({ token }),
    }),
  disconnectIntegration: (id: string) =>
    request<void>(`/api/integrations/${id}`, { method: "DELETE" }),
  notionPages: (options: {
    query?: string;
    startCursor?: string | null;
    knowledgeBaseId?: string;
  }) => {
    const params = new URLSearchParams();
    if (options.query) params.set("query", options.query);
    if (options.startCursor) params.set("start_cursor", options.startCursor);
    if (options.knowledgeBaseId) params.set("knowledge_base_id", options.knowledgeBaseId);
    const suffix = params.size ? `?${params.toString()}` : "";
    return request<NotionPagesResponse>(`/api/integrations/notion/pages${suffix}`);
  },
  syncNotionPages: (payload: { knowledge_base_id: string; page_ids: string[] }) =>
    request<NotionSyncResponse>("/api/integrations/notion/sync", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  documents: (knowledgeBaseId?: string) => {
    const query = knowledgeBaseId
      ? `?knowledge_base_id=${encodeURIComponent(knowledgeBaseId)}`
      : "";
    return request<Document[]>(`/api/documents${query}`);
  },
  uploadDocuments: (
    knowledgeBaseId: string,
    files: File[],
    onProgress: (progress: number) => void,
  ) =>
    new Promise<{ documents: Document[] }>((resolve, reject) => {
      const form = new FormData();
      form.append("knowledge_base_id", knowledgeBaseId);
      files.forEach((file) => form.append("files", file));
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE_URL}/api/documents/upload`);
      requestHeaders().forEach((value, key) => xhr.setRequestHeader(key, value));
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable) {
          onProgress(Math.round((event.loaded / event.total) * 100));
        }
      };
      xhr.onerror = () => reject(new ApiError("Network error while uploading.", 0));
      xhr.onabort = () => reject(new ApiError("Upload was cancelled.", 0));
      xhr.onload = () => {
        if (xhr.status < 200 || xhr.status >= 300) {
          let message = `Upload failed (${xhr.status})`;
          try {
            const body = JSON.parse(xhr.responseText) as { detail?: unknown };
            if (typeof body.detail === "string") message = body.detail;
          } catch {
            // Use the HTTP status message if the response is not JSON.
          }
          reject(new ApiError(message, xhr.status));
          return;
        }
        try {
          resolve(JSON.parse(xhr.responseText) as { documents: Document[] });
        } catch {
          reject(new ApiError("The upload response was invalid.", xhr.status));
        }
      };
      xhr.send(form);
    }),
  documentStatus: (id: string) =>
    request<DocumentStatusRead>(`/api/documents/${id}/status`),
  downloadDocument: (id: string) =>
    request<{ url: string; expires_in: number }>(`/api/documents/${id}/download`),
  retryDocument: (id: string) =>
    request<DocumentStatusRead>(`/api/documents/${id}/retry`, { method: "POST" }),
  deleteDocument: (id: string) =>
    request<void>(`/api/documents/${id}`, { method: "DELETE" }),
  dashboard: () => request<AnalyticsDashboard>("/api/analytics/dashboard"),
  runExtraction: (payload: {
    knowledge_base_id: string;
    document_ids: string[];
    fields: ExtractionField[];
    extraction_mode: "single" | "list";
  }) =>
    request<ExtractionResult>("/api/extractions/run", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  conversations: (knowledgeBaseId?: string) => {
    const query = knowledgeBaseId
      ? `?knowledge_base_id=${encodeURIComponent(knowledgeBaseId)}`
      : "";
    return request<Conversation[]>(`/api/chat/conversations${query}`);
  },
  conversation: (id: string) =>
    request<ConversationDetail>(`/api/chat/conversations/${id}`),
  createConversation: (knowledge_base_id: string, title = "New conversation") =>
    request<Conversation>("/api/chat/conversations", {
      method: "POST",
      body: JSON.stringify({ knowledge_base_id, title }),
    }),
  renameConversation: (id: string, title: string) =>
    request<Conversation>(`/api/chat/conversations/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),
  deleteConversation: (id: string) =>
    request<void>(`/api/chat/conversations/${id}`, { method: "DELETE" }),
};

export async function* streamMessage(
  conversationId: string,
  content: string,
  signal: AbortSignal,
  options: { documentIds?: string[]; mode?: "chat" | "compare" } = {},
): AsyncGenerator<{ event: string; data: unknown }> {
  const body = JSON.stringify({
    content,
    ...(options.documentIds?.length ? { document_ids: options.documentIds } : {}),
    ...(options.mode ? { mode: options.mode } : {}),
  });
  const response = await fetch(
    `${API_BASE_URL}/api/chat/conversations/${conversationId}/messages`,
    {
      method: "POST",
      headers: requestHeaders(`/api/chat/conversations/${conversationId}/messages`, {
        method: "POST",
        body,
      }),
      body,
      signal,
    },
  );
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // Keep the HTTP status message if the server response is not JSON.
    }
    throw new ApiError(detail, response.status);
  }
  if (!response.body) throw new ApiError("Streaming is not supported by this browser.", 0);

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const lines = block.split(/\r?\n/);
        const event = lines.find((line) => line.startsWith("event:"))?.slice(6).trim();
        const data = lines
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trim())
          .join("\n");
        if (event && data) yield { event, data: JSON.parse(data) as unknown };
        boundary = buffer.indexOf("\n\n");
      }
      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }
}
