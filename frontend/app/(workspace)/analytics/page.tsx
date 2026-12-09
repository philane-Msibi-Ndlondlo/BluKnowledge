"use client";

import { useAuth } from "@clerk/nextjs";
import { BarChart3, Database, MessageSquareText, Timer } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { useAIAnalytics } from "@/hooks/use-api";

function value(number: number | null, suffix = "") { return number === null ? "Unknown" : `${number.toLocaleString()}${suffix}`; }

export default function AnalyticsPage() {
  const { isLoaded, orgRole } = useAuth();
  if (!isLoaded) return <LoadingState label="Checking analytics access…" />;
  if (orgRole !== "org:admin") {
    return <div className="stack">
      <PageHeader title="Analytics" description="Organisation-level operational metrics are restricted to administrators." />
      <EmptyState title="Analytics access restricted" description="An administrator role is required to view organisation analytics." />
    </div>;
  }

  return <AnalyticsWorkspace />;
}

function AnalyticsWorkspace() {
  const analytics = useAIAnalytics();
  if (analytics.isPending) return <LoadingState label="Loading organisation analytics…" />;
  if (analytics.isError) return <ErrorState message={analytics.error.message} retry={() => analytics.refetch()} />;
  const data = analytics.data;
  return <div className="stack"><PageHeader title="Analytics" description="Organisation-level operational metrics from saved executions. These figures measure system behavior, not answer accuracy." />
    <div className="grid-3"><article className="metric metric--available"><MessageSquareText aria-hidden="true" size={22} /><span>Questions</span><strong>{data.questions.toLocaleString()}</strong><p>{data.executions.toLocaleString()} recorded executions</p></article><article className="metric metric--available"><Timer aria-hidden="true" size={22} /><span>Median answer time</span><strong>{value(data.latency_ms.median, " ms")}</strong><p>P95 {value(data.latency_ms.p95, " ms")} · P99 {value(data.latency_ms.p99, " ms")}</p></article><article className="metric metric--available"><Database aria-hidden="true" size={22} /><span>Estimated model cost</span><strong>{data.estimated_cost_usd === null ? "Unknown" : `$${data.estimated_cost_usd}`}</strong><p>{data.unknown_cost_executions} executions have unknown pricing or usage</p></article></div>
    <div className="grid-2"><section className="panel"><div className="panel__header"><div><h2>Answer outcomes</h2><p>Validation and completion states, not correctness scores.</p></div><BarChart3 aria-hidden="true" size={22} /></div><ul className="analytics-list">{Object.entries(data.statuses).map(([label, count]) => <li key={label}><span>{label.replace("_", " ")}</span><Badge>{count}</Badge></li>)}</ul></section><section className="panel"><div className="panel__header"><div><h2>Feedback</h2><p>User-submitted labels for saved answers.</p></div></div>{Object.keys(data.feedback).length ? <ul className="analytics-list">{Object.entries(data.feedback).map(([label, count]) => <li key={label}><span>{label.replaceAll("_", " ")}</span><Badge>{count}</Badge></li>)}</ul> : <p className="section-copy">No feedback has been recorded.</p>}</section><section className="panel"><div className="panel__header"><div><h2>Tokens and models</h2><p>Unknown usage remains unknown rather than being counted as zero.</p></div></div><ul className="analytics-list"><li><span>Total tokens</span><Badge>{value(data.tokens.total)}</Badge></li><li><span>Unknown token usage</span><Badge>{data.tokens.unknown_executions}</Badge></li>{Object.entries(data.models).map(([model, count]) => <li key={model}><span>{model}</span><Badge>{count}</Badge></li>)}</ul></section><section className="panel"><div className="panel__header"><div><h2>Document processing</h2><p>Background ingestion outcomes in this organisation.</p></div></div><ul className="analytics-list"><li><span>Jobs</span><Badge>{data.processing.jobs}</Badge></li><li><span>Average duration</span><Badge>{value(data.processing.average_duration_ms, " ms")}</Badge></li>{Object.entries(data.processing.states).map(([state, count]) => <li key={state}><span>{state}</span><Badge>{count}</Badge></li>)}</ul></section></div>
    <p className="section-copy">Retrieval evaluation: {data.retrieval_evaluation ? "Recorded evaluation data available" : "No production evaluation dataset recorded"}. No accuracy claim is made.</p>
  </div>;
}
