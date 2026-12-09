"use client";

import { useAuth } from "@clerk/nextjs";
import { Clock3, RefreshCw, StopCircle, Workflow } from "lucide-react";
import Link from "next/link";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { UploadDialog } from "@/components/upload-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useProcessingJobMutations, useProcessingJobs } from "@/hooks/use-api";
import type { ProcessingStatus } from "@/lib/api/types";

const activeStates: ProcessingStatus[] = ["uploaded", "queued", "parsing", "extracting", "embedding", "indexing"];

function statusTone(state: ProcessingStatus) {
  if (state === "ready") return "success" as const;
  if (state === "failed" || state === "cancelled" || state === "needs_review") return "warning" as const;
  return "active" as const;
}

export default function ProcessingPage() {
  const { isLoaded, orgRole } = useAuth();

  if (!isLoaded) return <LoadingState label="Checking processing access…" />;
  if (orgRole !== "org:admin" && orgRole !== "org:member") {
    return <div className="stack">
      <PageHeader title="Processing" description="Track durable document jobs for authorised workspace operators." />
      <EmptyState title="Processing access restricted" description="An administrator or member role is required to view processing jobs." />
    </div>;
  }

  return <ProcessingWorkspace orgRole={orgRole} />;
}

function ProcessingWorkspace({ orgRole }: { orgRole: "org:admin" | "org:member" }) {
  const jobs = useProcessingJobs();
  const mutations = useProcessingJobMutations();
  const canOperate = orgRole === "org:admin" || orgRole === "org:member";
  const items = jobs.data?.items ?? [];
  const active = items.filter((job) => activeStates.includes(job.state)).length;
  const failed = items.filter((job) => job.state === "failed").length;

  return <div className="stack">
    <PageHeader title="Processing" description="Track durable document jobs. Stages are factual states; no estimated completion percentage is shown." action={canOperate ? <UploadDialog /> : undefined} />
    <div className="grid-3"><div className="metric metric--available"><span>Active jobs</span><strong>{active}</strong><p>Queued or running on the worker.</p></div><div className="metric"><span>Failed</span><strong>{failed}</strong><p>Manual retry is available where safe.</p></div><div className="metric metric--available"><span>History</span><strong>{items.length}</strong><p>Authorised jobs in this workspace view.</p></div></div>
    <section aria-labelledby="jobs-title"><div className="panel__header"><div><h2 id="jobs-title">Processing jobs</h2><p>Refreshed every three seconds from PostgreSQL-backed job state.</p></div><Workflow aria-hidden="true" size={24} /></div>
      {jobs.isPending ? <LoadingState label="Loading processing jobs…" /> : jobs.isError ? <ErrorState message={jobs.error.message} retry={() => jobs.refetch()} /> : items.length ? <div className="panel"><table className="data-table"><thead><tr><th>Document</th><th>Stage</th><th>Attempts</th><th>Updated</th><th>Action</th></tr></thead><tbody>{items.map((job) => <tr key={job.id}><td data-label="Document"><strong>{job.filename ?? job.document_id}</strong><br /><span>{job.id}</span>{job.failure_message ? <p className="form-error">{job.failure_message}</p> : null}</td><td data-label="Stage"><Badge tone={statusTone(job.state)}>{job.state.replace("_", " ")}</Badge>{job.cancel_requested && job.state !== "cancelled" ? <p>Cancellation requested</p> : null}</td><td data-label="Attempts">{job.attempt_count} / {job.max_attempts}<br /><span>{job.model_call_attempts} model call{job.model_call_attempts === 1 ? "" : "s"}</span></td><td data-label="Updated">{new Date(job.updated_at).toLocaleString()}</td><td data-label="Action"><div className="suggestions">{job.state === "failed" ? <Button type="button" size="sm" onClick={() => mutations.retry.mutate(job.id)} disabled={mutations.retry.isPending}><RefreshCw aria-hidden="true" size={15} />Retry</Button> : null}{activeStates.includes(job.state) ? <Button type="button" size="sm" variant="danger" onClick={() => mutations.cancel.mutate(job.id)} disabled={mutations.cancel.isPending}><StopCircle aria-hidden="true" size={15} />Cancel</Button> : null}{job.state === "ready" || job.state === "needs_review" ? <Button asChild size="sm"><Link href={`/documents/${job.document_id}`}>Open</Link></Button> : null}</div></td></tr>)}</tbody></table></div> : <EmptyState title="No processing jobs" description={canOperate ? "Upload a document to create a durable background job." : "Viewers cannot upload documents or access processing-job records."} action={canOperate ? <UploadDialog /> : undefined} />}
    </section>
    <section className="panel"><div className="panel__header"><div><h2>How stages work</h2><p>Only ready or needs-review documents are published to search and RAG.</p></div><Clock3 aria-hidden="true" size={24} /></div><ol className="feature-list"><li><Clock3 aria-hidden="true" size={20} /><div><strong>Upload and queue</strong><p>The private original, checksum, document, job and outbox record are committed before processing begins.</p></div></li><li><RefreshCw aria-hidden="true" size={20} /><div><strong>Parse, extract, embed and index</strong><p>The worker records each stage and atomically publishes complete chunks and intelligence at the end.</p></div></li></ol></section>
  </div>;
}
