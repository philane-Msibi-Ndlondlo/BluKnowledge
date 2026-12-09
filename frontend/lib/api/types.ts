export type AppRole = "administrator" | "member" | "viewer";
export type DocumentVisibility = "organization" | "restricted";
export type ProcessingStatus = "uploaded" | "queued" | "parsing" | "extracting" | "embedding" | "indexing" | "ready" | "needs_review" | "failed" | "cancelled";
export type ReviewStatus = "verified" | "needs_review";

export interface SearchRequest { query: string; k: number; category?: string; }
export interface SearchResult { id: string; document_id?: string; title: string; category: string; content: string; score: number; }
export interface SearchResponse { query: string; results: SearchResult[]; duration: number; }
export interface AskRequest { question: string; k: number; }
export interface Citation { source_id: string; quote: string; }
export interface RetrievedSource extends SearchResult { document_id: string; chunk_index: number; retrieval_score: number; rerank_score: number; }
export interface AskResponse { answer: string; citations: Citation[]; retrieved_sources: RetrievedSource[]; duration: number; }

export interface ExtractedField { name: string; value: string; evidence: string; }
export interface ExtractedData {
  document_type: "invoice" | "contract" | "quotation" | "receipt" | "policy" | "other";
  title: string | null;
  summary: string;
  classification_evidence: string;
  fields: ExtractedField[];
}
export interface UploadResponse {
  document_id: string;
  job_id: string;
  status: ProcessingStatus;
  duplicate: boolean;
}

export interface ProcessingJob {
  id: string;
  document_id: string;
  filename: string | null;
  state: ProcessingStatus;
  attempt_count: number;
  max_attempts: number;
  model_call_attempts: number;
  model_input_tokens: number | null;
  model_output_tokens: number | null;
  processing_duration_ms: number | null;
  model_duration_ms: number | null;
  failure_code: string | null;
  failure_message: string | null;
  cancel_requested: boolean;
  processing_revision: number;
  stage_timestamps: Record<string, string>;
  enqueued_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}
export interface ProcessingJobListResponse { items: ProcessingJob[]; total: number; }

export interface DocumentSummary {
  id: string;
  title: string;
  category: string;
  filename: string | null;
  visibility: DocumentVisibility;
  processing_status: ProcessingStatus;
  review_status: ReviewStatus;
  evidence_verified: boolean;
  owner_user_id: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}
export interface DocumentDetail extends DocumentSummary {
  document_type: string | null;
  extracted_data: ExtractedData | null;
  classification_evidence: string | null;
  chunk_count: number;
  can_manage: boolean;
}
export interface DocumentListResponse { items: DocumentSummary[]; total: number; page: number; page_size: number; pages: number; }
export interface DocumentChunk { id: string; chunk_index: number; content: string; }
export interface DocumentChunksResponse { document_id: string; items: DocumentChunk[]; total: number; }
export interface DocumentTextResponse { document_id: string; content: string; }
export interface CollectionSummary {
  id: string;
  name: string;
  description: string | null;
  created_by_user_id: string;
  document_count: number;
  can_manage: boolean;
  created_at: string;
  updated_at: string;
}
export interface CollectionListResponse { items: CollectionSummary[]; total: number; }
export interface DashboardStats { total_documents: number; verified_documents: number; needs_review_documents: number; restricted_documents: number; collections: number; processing_documents: number; failed_documents: number; }
export interface WorkspaceSettings { organization_id: string; organization_name: string; user_id: string; role: AppRole; }
export interface AccessGrant { user_id: string; permission: "view" | "manage"; created_at: string; }
export interface ApiErrorPayload { detail?: string; }

export type ConversationStatus = "pending" | "completed" | "insufficient" | "citation_failed" | "failed" | "cancelled";
export type FeedbackCategory = "helpful" | "unhelpful" | "incorrect_answer" | "missing_information" | "incorrect_citation";
export interface ConversationSummary {
  id: string;
  title: string;
  message_count: number;
  last_message_at: string | null;
  created_at: string;
  updated_at: string;
}
export interface ConversationListResponse { items: ConversationSummary[]; total: number; page: number; page_size: number; pages: number; }
export interface ConversationCitation {
  id: string;
  source_id: string;
  document_id: string | null;
  document_title: string;
  chunk_index: number;
  quote: string;
  page_number: number | null;
  section: string | null;
}
export interface MessageFeedback { category: FeedbackCategory; comment: string | null; }
export interface ConversationMessage {
  id: string;
  sequence: number;
  role: "user" | "assistant";
  content: string;
  status: ConversationStatus;
  model: string | null;
  prompt_version: string | null;
  retrieval_query: string | null;
  rewrite_performed: boolean;
  duration_ms: number | null;
  redacted: boolean;
  citations: ConversationCitation[];
  feedback: MessageFeedback | null;
  created_at: string;
}
export interface ConversationDetail extends ConversationSummary { messages: ConversationMessage[]; }
export interface AIAnalytics {
  questions: number;
  executions: number;
  statuses: Record<string, number>;
  latency_ms: { average: number | null; median: number | null; p95: number | null; p99: number | null };
  tokens: { input: number | null; output: number | null; total: number | null; unknown_executions: number };
  estimated_cost_usd: string | null;
  unknown_cost_executions: number;
  models: Record<string, number>;
  feedback: Record<string, number>;
  stage_latency_ms: Record<string, { average: number | null; p95: number | null }>;
  processing: { jobs: number; states: Record<string, number>; average_duration_ms: number | null };
  retrieval_evaluation: Record<string, unknown> | null;
  accuracy_claimed: false;
}
