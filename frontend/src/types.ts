export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
}

export interface Organization {
  id: string;
  name: string;
  slug: string;
  is_active: boolean;
  created_at: string;
}

export interface OrganizationMembership {
  organization: Organization;
  role: "owner" | "admin" | "member";
}

export interface KnowledgeBase {
  id: string;
  organization_id: string;
  created_by_id: string;
  name: string;
  description: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export type DocumentStatus =
  | "uploaded"
  | "processing"
  | "ready"
  | "completed"
  | "failed";

export interface Document {
  id: string;
  organization_id: string;
  knowledge_base_id: string;
  uploaded_by_id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  checksum_sha256: string | null;
  status: DocumentStatus;
  page_count: number | null;
  chunk_count: number;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentStatusRead {
  id: string;
  status: DocumentStatus;
  page_count: number | null;
  chunk_count: number;
  error_code: string | null;
  error_message: string | null;
}

export interface Conversation {
  id: string;
  organization_id: string;
  knowledge_base_id: string;
  user_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: "system" | "user" | "assistant";
  content: string;
  token_count: number | null;
  created_at: string;
  citations: Citation[];
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

export interface Citation {
  citation_index: number;
  chunk_id: string;
  document_id: string;
  filename: string;
  page_number: number | null;
  section_heading: string | null;
  excerpt: string;
}

export interface RecentConversation {
  id: string;
  knowledge_base_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface AnalyticsDashboard {
  total_documents: number;
  total_knowledge_bases: number;
  total_storage_bytes: number;
  total_questions: number;
  recent_documents: Document[];
  recent_conversations: RecentConversation[];
  processing_status_breakdown: Record<string, number>;
}

export type ExtractionFieldType = "string" | "number" | "date" | "boolean";

export interface ExtractionField {
  name: string;
  type: ExtractionFieldType;
  description: string;
}

export interface ExtractionResultRow {
  document_id: string;
  document_name: string;
  data: Record<string, string | number | boolean | null>;
  error: string | null;
  extraction_status: "complete" | "partial" | "empty_extraction" | "failed";
  fields_populated: string;
}

export interface ExtractionResult {
  columns: ExtractionField[];
  rows: ExtractionResultRow[];
}
