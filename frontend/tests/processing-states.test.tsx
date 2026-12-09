import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const actions = vi.hoisted(() => ({ retry: vi.fn(), cancel: vi.fn() }));
const auth = vi.hoisted(() => ({ isLoaded: true, orgRole: "org:admin" }));
const base = {
  document_id: "document-1",
  attempt_count: 1,
  max_attempts: 3,
  model_call_attempts: 1,
  model_input_tokens: null,
  model_output_tokens: null,
  processing_duration_ms: null,
  model_duration_ms: null,
  cancel_requested: false,
  processing_revision: 1,
  stage_timestamps: {},
  enqueued_at: "2026-12-08T18:00:00Z",
  started_at: null,
  completed_at: null,
  created_at: "2026-12-08T18:00:00Z",
  updated_at: "2026-12-08T18:00:00Z",
};

vi.mock("@clerk/nextjs", () => ({ useAuth: () => auth }));
vi.mock("@/components/upload-dialog", () => ({ UploadDialog: () => <button type="button">Upload document</button> }));
vi.mock("@/hooks/use-api", () => ({
  useProcessingJobs: () => ({
    data: { items: [
      { ...base, id: "job-queued", filename: "queued.pdf", state: "queued", failure_code: null, failure_message: null },
      { ...base, id: "job-failed", filename: "failed.pdf", state: "failed", failure_code: "embedding_failed", failure_message: "Document embedding did not complete." },
      { ...base, id: "job-ready", filename: "ready.pdf", state: "ready", failure_code: null, failure_message: null },
    ], total: 3 },
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  }),
  useProcessingJobMutations: () => ({
    retry: { mutate: actions.retry, isPending: false },
    cancel: { mutate: actions.cancel, isPending: false },
  }),
}));

import ProcessingPage from "@/app/(workspace)/processing/page";

describe("processing state rendering", () => {
  afterEach(() => {
    cleanup();
    auth.orgRole = "org:admin";
  });

  it("shows factual stages and role-safe retry/cancel controls without fake percentages", () => {
    render(<ProcessingPage />);
    expect(screen.getByText("queued")).toBeInTheDocument();
    expect(screen.getByText("failed")).toBeInTheDocument();
    expect(screen.getByText("ready")).toBeInTheDocument();
    expect(screen.queryByText(/%/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /retry/i }));
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(actions.retry).toHaveBeenCalledWith("job-failed");
    expect(actions.cancel).toHaveBeenCalledWith("job-queued");
    expect(screen.getByRole("link", { name: "Open" })).toHaveAttribute("href", "/documents/document-1");
  });

  it("denies direct processing-page access to viewers", () => {
    auth.orgRole = "org:viewer";
    render(<ProcessingPage />);
    expect(screen.getByText("Processing access restricted")).toBeInTheDocument();
    expect(screen.queryByText("queued")).not.toBeInTheDocument();
  });
});
