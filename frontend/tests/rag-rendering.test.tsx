import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ messages: [] as Record<string, unknown>[] }));
const mutation = () => ({ mutate: vi.fn(), reset: vi.fn(), isPending: false, isError: false, error: null, variables: undefined });

vi.mock("@/hooks/use-api", () => ({
  useConversations: () => ({
    data: { items: [{ id: "conv-1", title: "Agreement", message_count: state.messages.length, last_message_at: null, created_at: "2026-12-08T00:00:00Z", updated_at: "2026-12-08T00:00:00Z" }] },
    isPending: false, isError: false, refetch: vi.fn(),
  }),
  useConversation: () => ({ data: { id: "conv-1", title: "Agreement", messages: state.messages }, isPending: false, isError: false, refetch: vi.fn() }),
  useConversationMutations: () => ({ create: mutation(), rename: mutation(), remove: mutation(), send: mutation(), feedback: mutation() }),
  useAuthenticatedApi: () => ({ downloadDocument: vi.fn() }),
}));

import AssistantPage from "@/app/(workspace)/assistant/page";

const base = {
  model: "offline", prompt_version: "test", retrieval_query: "deposit", rewrite_performed: false,
  duration_ms: 120, feedback: null, created_at: "2026-12-08T00:00:00Z",
};

describe("conversation evidence rendering", () => {
  beforeEach(() => { state.messages = []; vi.clearAllMocks(); });

  it("renders a grounded answer and interactive supporting quotation", () => {
    state.messages = [
      { ...base, id: "u1", sequence: 1, role: "user", content: "What is the deposit?", status: "completed", redacted: false, citations: [] },
      { ...base, id: "a1", sequence: 2, role: "assistant", content: "The initial deposit is ZAR 10,000.", status: "completed", redacted: false, citations: [{ id: "c1", source_id: "agreement:3", document_id: "agreement", document_title: "Client Service Agreement", chunk_index: 3, quote: "1. Deposit Before development begins 10,000.00", page_number: null, section: null }] },
    ];
    render(<AssistantPage />);
    expect(screen.getByText(/The initial deposit is ZAR 10,000/)).toBeInTheDocument();
    expect(screen.getByText(/1. Deposit Before development begins 10,000.00/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open document" })).toHaveAttribute("href", "/documents/agreement");
  });

  it("shows insufficient and revoked-source states without exposing old content", () => {
    state.messages = [
      { ...base, id: "a1", sequence: 1, role: "assistant", content: "I don't have sufficient information.", status: "insufficient", redacted: false, citations: [] },
      { ...base, id: "a2", sequence: 2, role: "assistant", content: "This answer is no longer available because its source access changed.", status: "completed", redacted: true, citations: [] },
    ];
    render(<AssistantPage />);
    expect(screen.getByText("insufficient")).toBeInTheDocument();
    expect(screen.getByText("Source access changed")).toBeInTheDocument();
    expect(screen.getByText(/no longer available/)).toBeInTheDocument();
  });

  it("does not render raw HTML or unsafe markdown links", () => {
    state.messages = [{ ...base, id: "a1", sequence: 1, role: "assistant", content: '<script>alert("x")</script> [unsafe](javascript:alert(1))', status: "completed", redacted: false, citations: [] }];
    const view = render(<AssistantPage />);
    expect(view.container.querySelector("script")).toBeNull();
    expect(screen.queryByRole("link", { name: "unsafe" })).not.toBeInTheDocument();
    expect(view.container.querySelector('[href^="javascript:"]')).toBeNull();
  });
});
