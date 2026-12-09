import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const auth = vi.hoisted(() => ({ isLoaded: true, orgRole: "org:admin" }));
vi.mock("@clerk/nextjs", () => ({ useAuth: () => auth }));
vi.mock("@/hooks/use-api", () => ({
  useAIAnalytics: () => ({
    isPending: false, isError: false, refetch: vi.fn(),
    data: {
      questions: 12, executions: 10, statuses: { completed: 6, insufficient: 3, citation_failed: 1, failed: 0, cancelled: 0 },
      latency_ms: { average: 100, median: 90, p95: 180, p99: 200 },
      tokens: { input: null, output: null, total: null, unknown_executions: 10 },
      estimated_cost_usd: null, unknown_cost_executions: 10, models: { unknown: 10 }, feedback: {},
      stage_latency_ms: {}, processing: { jobs: 2, states: { ready: 2 }, average_duration_ms: 500 },
      retrieval_evaluation: null, accuracy_claimed: false,
    },
  }),
}));

import AnalyticsPage from "@/app/(workspace)/analytics/page";

afterEach(() => {
  cleanup();
  auth.orgRole = "org:admin";
});

it("renders real operational metrics and labels unknown cost honestly", () => {
  render(<AnalyticsPage />);
  expect(screen.getByText("12")).toBeInTheDocument();
  expect(screen.getAllByText("Unknown").length).toBeGreaterThan(0);
  expect(screen.getByText(/not answer accuracy/)).toBeInTheDocument();
  expect(screen.getByText(/No accuracy claim is made/)).toBeInTheDocument();
});

it("denies direct analytics-page access to non-administrators", () => {
  auth.orgRole = "org:member";
  render(<AnalyticsPage />);
  expect(screen.getByText("Analytics access restricted")).toBeInTheDocument();
  expect(screen.queryByText("12")).not.toBeInTheDocument();
});
