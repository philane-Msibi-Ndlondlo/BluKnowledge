import type {
  AccessGrant,
  ApiErrorPayload,
  AskRequest,
  AskResponse,
  CollectionListResponse,
  CollectionSummary,
  DashboardStats,
  DocumentChunksResponse,
  DocumentDetail,
  DocumentListResponse,
  DocumentTextResponse,
  DocumentVisibility,
  ProcessingJob,
  ProcessingJobListResponse,
  SearchRequest,
  SearchResponse,
  UploadResponse,
  WorkspaceSettings,
  AIAnalytics,
  ConversationDetail,
  ConversationListResponse,
  ConversationMessage,
  ConversationSummary,
  FeedbackCategory,
  MessageFeedback,
} from "./types";

export type TokenProvider = () => Promise<string | null>;

export class ApiError extends Error {
  constructor(message: string, public readonly status: number, public readonly payload?: ApiErrorPayload) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, getToken: TokenProvider | null, init?: RequestInit): Promise<T> {
  const token = getToken ? await getToken() : null;
  if (getToken && !token) throw new ApiError("Your authentication session is unavailable.", 401);
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => undefined)) as ApiErrorPayload | undefined;
    throw new ApiError(payload?.detail ?? "The request could not be completed.", response.status, payload);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function params(values: Record<string, string | number | undefined>) {
  const search = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => { if (value !== undefined && value !== "") search.set(key, String(value)); });
  return search.toString();
}

export const publicApi = { health: (signal?: AbortSignal) => request<{ status: string }>("/health", null, { signal }) };

export function createApiClient(getToken: TokenProvider) {
  return {
    search: (body: SearchRequest, signal?: AbortSignal) => request<SearchResponse>("/search", getToken, { method: "POST", body: JSON.stringify(body), signal }),
    ask: (body: AskRequest, signal?: AbortSignal) => request<AskResponse>("/ask", getToken, { method: "POST", body: JSON.stringify(body), signal }),
    listDocuments: (filters: Record<string, string | number | undefined>, signal?: AbortSignal) => request<DocumentListResponse>(`/documents?${params(filters)}`, getToken, { signal }),
    getDocument: (id: string, signal?: AbortSignal) => request<DocumentDetail>(`/documents/${encodeURIComponent(id)}`, getToken, { signal }),
    getDocumentText: (id: string, signal?: AbortSignal) => request<DocumentTextResponse>(`/documents/${encodeURIComponent(id)}/text`, getToken, { signal }),
    getDocumentChunks: (id: string, signal?: AbortSignal) => request<DocumentChunksResponse>(`/documents/${encodeURIComponent(id)}/chunks`, getToken, { signal }),
    updateDocument: (id: string, body: { title?: string; category?: string; visibility?: DocumentVisibility; metadata?: Record<string, unknown> }) => request<DocumentDetail>(`/documents/${encodeURIComponent(id)}`, getToken, { method: "PATCH", body: JSON.stringify(body) }),
    deleteDocument: (id: string) => request<void>(`/documents/${encodeURIComponent(id)}`, getToken, { method: "DELETE" }),
    documentStats: (signal?: AbortSignal) => request<DashboardStats>("/documents/stats", getToken, { signal }),
    listProcessingJobs: (state?: string, signal?: AbortSignal) => request<ProcessingJobListResponse>(`/processing/jobs?${params({ state })}`, getToken, { signal }),
    getProcessingJob: (id: string, signal?: AbortSignal) => request<ProcessingJob>(`/processing/jobs/${encodeURIComponent(id)}`, getToken, { signal }),
    retryProcessingJob: (id: string) => request<ProcessingJob>(`/processing/jobs/${encodeURIComponent(id)}/retry`, getToken, { method: "POST" }),
    cancelProcessingJob: (id: string) => request<ProcessingJob>(`/processing/jobs/${encodeURIComponent(id)}/cancel`, getToken, { method: "POST" }),
    downloadDocument: async (id: string) => {
      const token = await getToken();
      if (!token) throw new ApiError("Your authentication session is unavailable.", 401);
      const response = await fetch(`/api/documents/${encodeURIComponent(id)}/download`, { headers: { Authorization: `Bearer ${token}` } });
      if (!response.ok) {
        const payload = (await response.json().catch(() => undefined)) as ApiErrorPayload | undefined;
        throw new ApiError(payload?.detail ?? "The original file could not be downloaded.", response.status, payload);
      }
      const disposition = response.headers.get("Content-Disposition") ?? "";
      const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
      return { blob: await response.blob(), filename: encodedName ? decodeURIComponent(encodedName) : "document" };
    },
    listCollections: (signal?: AbortSignal) => request<CollectionListResponse>("/collections", getToken, { signal }),
    createCollection: (body: { name: string; description?: string }) => request<CollectionSummary>("/collections", getToken, { method: "POST", body: JSON.stringify(body) }),
    updateCollection: (id: string, body: { name?: string; description?: string }) => request<CollectionSummary>(`/collections/${encodeURIComponent(id)}`, getToken, { method: "PATCH", body: JSON.stringify(body) }),
    deleteCollection: (id: string) => request<void>(`/collections/${encodeURIComponent(id)}`, getToken, { method: "DELETE" }),
    addCollectionDocument: (collectionId: string, documentId: string) => request<void>(`/collections/${encodeURIComponent(collectionId)}/documents/${encodeURIComponent(documentId)}`, getToken, { method: "PUT" }),
    removeCollectionDocument: (collectionId: string, documentId: string) => request<void>(`/collections/${encodeURIComponent(collectionId)}/documents/${encodeURIComponent(documentId)}`, getToken, { method: "DELETE" }),
    listCollectionGrants: (collectionId: string, signal?: AbortSignal) => request<AccessGrant[]>(`/collections/${encodeURIComponent(collectionId)}/grants`, getToken, { signal }),
    setCollectionGrant: (collectionId: string, body: { user_id: string; permission: "view" | "manage" }) => request<AccessGrant>(`/collections/${encodeURIComponent(collectionId)}/grants`, getToken, { method: "PUT", body: JSON.stringify(body) }),
    removeCollectionGrant: (collectionId: string, userId: string) => request<void>(`/collections/${encodeURIComponent(collectionId)}/grants/${encodeURIComponent(userId)}`, getToken, { method: "DELETE" }),
    listDocumentGrants: (documentId: string, signal?: AbortSignal) => request<AccessGrant[]>(`/documents/${encodeURIComponent(documentId)}/grants`, getToken, { signal }),
    setDocumentGrant: (documentId: string, body: { user_id: string; permission: "view" | "manage" }) => request<AccessGrant>(`/documents/${encodeURIComponent(documentId)}/grants`, getToken, { method: "PUT", body: JSON.stringify(body) }),
    removeDocumentGrant: (documentId: string, userId: string) => request<void>(`/documents/${encodeURIComponent(documentId)}/grants/${encodeURIComponent(userId)}`, getToken, { method: "DELETE" }),
    workspaceSettings: (signal?: AbortSignal) => request<WorkspaceSettings>("/settings/workspace", getToken, { signal }),
    listConversations: (search?: string, signal?: AbortSignal) => request<ConversationListResponse>(`/conversations?${params({ search })}`, getToken, { signal }),
    createConversation: (title?: string) => request<ConversationSummary>("/conversations", getToken, { method: "POST", body: JSON.stringify({ title }) }),
    getConversation: (id: string, signal?: AbortSignal) => request<ConversationDetail>(`/conversations/${encodeURIComponent(id)}`, getToken, { signal }),
    renameConversation: (id: string, title: string) => request<ConversationDetail>(`/conversations/${encodeURIComponent(id)}`, getToken, { method: "PATCH", body: JSON.stringify({ title }) }),
    deleteConversation: (id: string) => request<void>(`/conversations/${encodeURIComponent(id)}`, getToken, { method: "DELETE" }),
    sendConversationMessage: (id: string, body: { question: string; k: number }, idempotencyKey: string, signal?: AbortSignal) => request<ConversationMessage>(`/conversations/${encodeURIComponent(id)}/messages`, getToken, { method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": idempotencyKey }, signal }),
    getConversationCitation: (conversationId: string, citationId: string, signal?: AbortSignal) => request<import("./types").ConversationCitation>(`/conversations/${encodeURIComponent(conversationId)}/citations/${encodeURIComponent(citationId)}`, getToken, { signal }),
    setMessageFeedback: (conversationId: string, messageId: string, category: FeedbackCategory, comment?: string) => request<MessageFeedback>(`/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/feedback`, getToken, { method: "PUT", body: JSON.stringify({ category, comment: comment || null }) }),
    aiAnalytics: (signal?: AbortSignal) => request<AIAnalytics>("/analytics/ai", getToken, { signal }),
  };
}

export function uploadDocument(
  file: File,
  visibility: DocumentVisibility,
  token: string,
  onProgress: (progress: number | null) => void,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<UploadResponse> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const form = new FormData();
    form.append("file", file);
    form.append("visibility", visibility);
    xhr.open("POST", "/api/documents/upload");
    xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.setRequestHeader("Idempotency-Key", idempotencyKey);
    xhr.upload.onprogress = (event) => onProgress(event.lengthComputable ? Math.round((event.loaded / event.total) * 100) : null);
    xhr.onload = () => {
      const payload = JSON.parse(xhr.responseText || "{}") as UploadResponse & ApiErrorPayload;
      if (xhr.status >= 200 && xhr.status < 300) resolve(payload);
      else reject(new ApiError(payload.detail ?? "The document could not be uploaded.", xhr.status, payload));
    };
    xhr.onerror = () => reject(new ApiError("The backend could not be reached.", 0));
    xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
    signal?.addEventListener("abort", () => xhr.abort(), { once: true });
    xhr.send(form);
  });
}
