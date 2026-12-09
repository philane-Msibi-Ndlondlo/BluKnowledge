"use client";

import { useAuth } from "@clerk/nextjs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";
import { createApiClient, publicApi } from "@/lib/api/client";
import type { DocumentVisibility, FeedbackCategory } from "@/lib/api/types";

export function useAuthenticatedApi() {
  const { getToken } = useAuth();
  return useMemo(() => createApiClient(getToken), [getToken]);
}

function useWorkspaceKey() {
  const { userId, orgId } = useAuth();
  return [orgId ?? "no-org", userId ?? "no-user"] as const;
}

export function useHealth() {
  return useQuery({ queryKey: ["health"], queryFn: ({ signal }) => publicApi.health(signal), retry: 1, staleTime: 30_000 });
}

export function useSearch() {
  const api = useAuthenticatedApi();
  return useMutation({ mutationFn: ({ query, k, category }: { query: string; k: number; category?: string }) => api.search({ query, k, category }) });
}

export function useAsk() {
  const api = useAuthenticatedApi();
  return useMutation({ mutationFn: ({ question, k }: { question: string; k: number }) => api.ask({ question, k }) });
}

export function useDocuments(filters: Record<string, string | number | undefined>) {
  const api = useAuthenticatedApi();
  const workspace = useWorkspaceKey();
  return useQuery({ queryKey: ["documents", ...workspace, filters], queryFn: ({ signal }) => api.listDocuments(filters, signal) });
}

export function useDocument(id: string) {
  const api = useAuthenticatedApi();
  const workspace = useWorkspaceKey();
  return useQuery({ queryKey: ["document", ...workspace, id], queryFn: ({ signal }) => api.getDocument(id, signal), enabled: Boolean(id) });
}

export function useDocumentText(id: string, enabled = true) {
  const api = useAuthenticatedApi();
  const workspace = useWorkspaceKey();
  return useQuery({ queryKey: ["document-text", ...workspace, id], queryFn: ({ signal }) => api.getDocumentText(id, signal), enabled: enabled && Boolean(id) });
}

export function useDocumentChunks(id: string, enabled = true) {
  const api = useAuthenticatedApi();
  const workspace = useWorkspaceKey();
  return useQuery({ queryKey: ["document-chunks", ...workspace, id], queryFn: ({ signal }) => api.getDocumentChunks(id, signal), enabled: enabled && Boolean(id) });
}

export function useDashboardStats() {
  const api = useAuthenticatedApi();
  const workspace = useWorkspaceKey();
  return useQuery({ queryKey: ["document-stats", ...workspace], queryFn: ({ signal }) => api.documentStats(signal) });
}

export function useProcessingJobs(state?: string) {
  const api = useAuthenticatedApi();
  const workspace = useWorkspaceKey();
  return useQuery({
    queryKey: ["processing-jobs", ...workspace, state ?? "all"],
    queryFn: ({ signal }) => api.listProcessingJobs(state, signal),
    refetchInterval: 3_000,
  });
}

export function useProcessingJobMutations() {
  const api = useAuthenticatedApi();
  const queryClient = useQueryClient();
  const invalidate = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["processing-jobs"] }),
      queryClient.invalidateQueries({ queryKey: ["documents"] }),
      queryClient.invalidateQueries({ queryKey: ["document-stats"] }),
    ]);
  };
  return {
    retry: useMutation({ mutationFn: (id: string) => api.retryProcessingJob(id), onSuccess: invalidate }),
    cancel: useMutation({ mutationFn: (id: string) => api.cancelProcessingJob(id), onSuccess: invalidate }),
  };
}

export function useCollections() {
  const api = useAuthenticatedApi();
  const workspace = useWorkspaceKey();
  return useQuery({ queryKey: ["collections", ...workspace], queryFn: ({ signal }) => api.listCollections(signal) });
}

export function useWorkspaceSettings() {
  const api = useAuthenticatedApi();
  const workspace = useWorkspaceKey();
  return useQuery({ queryKey: ["workspace-settings", ...workspace], queryFn: ({ signal }) => api.workspaceSettings(signal) });
}

export function useConversations(search = "") {
  const api = useAuthenticatedApi();
  const workspace = useWorkspaceKey();
  return useQuery({ queryKey: ["conversations", ...workspace, search], queryFn: ({ signal }) => api.listConversations(search, signal) });
}

export function useConversation(id: string | null) {
  const api = useAuthenticatedApi();
  const workspace = useWorkspaceKey();
  return useQuery({ queryKey: ["conversation", ...workspace, id], queryFn: ({ signal }) => api.getConversation(id!, signal), enabled: Boolean(id) });
}

export function useConversationMutations() {
  const api = useAuthenticatedApi();
  const queryClient = useQueryClient();
  const invalidate = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["conversations"] }),
      queryClient.invalidateQueries({ queryKey: ["conversation"] }),
      queryClient.invalidateQueries({ queryKey: ["ai-analytics"] }),
    ]);
  };
  return {
    create: useMutation({ mutationFn: (title?: string) => api.createConversation(title), onSuccess: invalidate }),
    rename: useMutation({ mutationFn: ({ id, title }: { id: string; title: string }) => api.renameConversation(id, title), onSuccess: invalidate }),
    remove: useMutation({ mutationFn: (id: string) => api.deleteConversation(id), onSuccess: invalidate }),
    send: useMutation({ mutationFn: ({ id, question, k, idempotencyKey, signal }: { id: string; question: string; k: number; idempotencyKey: string; signal?: AbortSignal }) => api.sendConversationMessage(id, { question, k }, idempotencyKey, signal), onSuccess: invalidate }),
    feedback: useMutation({ mutationFn: ({ conversationId, messageId, category, comment }: { conversationId: string; messageId: string; category: FeedbackCategory; comment?: string }) => api.setMessageFeedback(conversationId, messageId, category, comment), onSuccess: invalidate }),
  };
}

export function useAIAnalytics() {
  const api = useAuthenticatedApi();
  const workspace = useWorkspaceKey();
  return useQuery({ queryKey: ["ai-analytics", ...workspace], queryFn: ({ signal }) => api.aiAnalytics(signal) });
}

export function useDocumentMutations(id: string) {
  const api = useAuthenticatedApi();
  const queryClient = useQueryClient();
  const invalidate = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["documents"] }),
      queryClient.invalidateQueries({ queryKey: ["document"] }),
      queryClient.invalidateQueries({ queryKey: ["document-stats"] }),
    ]);
  };
  return {
    update: useMutation({ mutationFn: (body: { title?: string; category?: string; visibility?: DocumentVisibility; metadata?: Record<string, unknown> }) => api.updateDocument(id, body), onSuccess: invalidate }),
    remove: useMutation({ mutationFn: () => api.deleteDocument(id), onSuccess: invalidate }),
  };
}

export function useCollectionMutations() {
  const api = useAuthenticatedApi();
  const queryClient = useQueryClient();
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["collections"] });
  return {
    create: useMutation({ mutationFn: (body: { name: string; description?: string }) => api.createCollection(body), onSuccess: invalidate }),
    update: useMutation({ mutationFn: ({ id, ...body }: { id: string; name?: string; description?: string }) => api.updateCollection(id, body), onSuccess: invalidate }),
    remove: useMutation({ mutationFn: (id: string) => api.deleteCollection(id), onSuccess: invalidate }),
  };
}
