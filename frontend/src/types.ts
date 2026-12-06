export interface User {
  id: string;
  email: string;
  full_name: string;
  avatar_id: string | null;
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

export interface IntegrationProvider {
  provider: "notion" | "google_drive";
  connection_id: string | null;
  oauth_enabled: boolean;
  picker_enabled: boolean;
  status: "connected" | "disconnected" | "error";
  account_label: string | null;
  last_synced_at: string | null;
}

export interface IntegrationsResponse {
  providers: IntegrationProvider[];
}

export interface NotionOAuthStart {
  authorization_url: string;
}

export interface GoogleDriveOAuthStart {
  authorization_url: string;
}

export interface GoogleDrivePickerToken {
  access_token: string;
  developer_key: string;
  app_id: string;
}

export interface GoogleDriveFile {
  id: string;
  name: string;
  mimeType: string;
}

export interface GoogleDriveSyncItem {
  file_id: string;
  title: string;
  document_id: string | null;
  version_number: number | null;
  reason: string | null;
}

export interface GoogleDriveSyncResponse {
  synced: GoogleDriveSyncItem[];
  skipped: GoogleDriveSyncItem[];
  failed: GoogleDriveSyncItem[];
}

export interface NotionConnection {
  id: string;
  provider: "notion" | "google_drive";
  status: "connected" | "disconnected" | "error";
  account_label: string | null;
  last_synced_at: string | null;
}

export interface NotionPage {
  id: string;
  title: string;
  url: string;
  last_edited_time: string;
  is_imported: boolean;
  needs_sync: boolean;
  document_id: string | null;
  version_number: number | null;
  status: DocumentStatus | null;
}

export interface NotionPagesResponse {
  pages: NotionPage[];
  next_cursor: string | null;
}

export interface NotionSyncItem {
  page_id: string;
  title: string;
  document_id: string | null;
  version_number: number | null;
  reason: string | null;
}

export interface NotionSyncResponse {
  synced: NotionSyncItem[];
  skipped: NotionSyncItem[];
  failed: NotionSyncItem[];
}

export interface KnowledgeBaseInsightTopic {
  title: string;
  description: string;
  document_count: number;
  sample_documents: string[];
}

export interface KnowledgeBaseInsightFAQ {
  question: string;
  answer: string;
  source_documents: string[];
}

export interface KnowledgeBaseInsights {
  summary: string;
  topics: KnowledgeBaseInsightTopic[];
  faqs: KnowledgeBaseInsightFAQ[];
  document_count_snapshot: number;
  latest_document_updated_at_snapshot: string | null;
  generated_at: string;
}

export interface KnowledgeBaseInsightsResponse {
  insights: KnowledgeBaseInsights | null;
  is_stale: boolean;
  completed_document_count: number;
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
  external_provider: string | null;
  external_resource_id: string | null;
  external_url: string | null;
  external_last_modified: string | null;
  version_number: number;
  is_latest_version: boolean;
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
