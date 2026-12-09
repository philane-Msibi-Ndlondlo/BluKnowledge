"use client";

import { useAuth } from "@clerk/nextjs";
import { ArrowRight, Bot, FileSearch, UploadCloud } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { UploadDialog } from "@/components/upload-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useDashboardStats, useDocuments, useHealth } from "@/hooks/use-api";

export default function DashboardPage() {
  const router = useRouter();
  const { orgRole } = useAuth();
  const health = useHealth();
  const stats = useDashboardStats();
  const recent = useDocuments({ page: 1, page_size: 3, sort_by: "created_at", sort_order: "desc" });
  const [query, setQuery] = useState("");
  const canUpload = orgRole === "org:admin" || orgRole === "org:member";
  const submit = (event: FormEvent) => { event.preventDefault(); if (query.trim()) router.push(`/search?q=${encodeURIComponent(query.trim())}`); };

  return <div className="stack">
    <PageHeader title="Knowledge operations" description="Search evidence, ask grounded questions and manage authorised business documents from one workspace." action={canUpload ? <UploadDialog /> : undefined} />
    <section className="command-surface" aria-labelledby="command-title"><h2 id="command-title">Ask or search your knowledge</h2><p>Search returns authorised ranked passages; the assistant answers only from sources you can access.</p><form className="command-form" onSubmit={submit}><label className="visually-hidden" htmlFor="dashboard-query">Knowledge query</label><Input id="dashboard-query" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="What do our agreements say about termination?" maxLength={2000} /><Button type="submit" variant="primary" disabled={!query.trim()}>Search workspace<ArrowRight aria-hidden="true" size={17} /></Button></form><div className="command-links"><Link href="/assistant"><Bot aria-hidden="true" size={14} /> Open AI assistant</Link><Link href="/documents"><UploadCloud aria-hidden="true" size={14} /> Manage documents</Link></div></section>
    <section aria-labelledby="status-title"><h2 id="status-title" className="section-title">Workspace status</h2>{stats.isPending ? <LoadingState label="Loading authorised statistics…" /> : stats.isError ? <ErrorState message={stats.error.message} retry={() => stats.refetch()} /> : <div className="grid-3"><div className="metric metric--available"><span>Authorised documents</span><strong>{stats.data.total_documents}</strong><p>{stats.data.restricted_documents} restricted.</p></div><div className="metric"><span>Processing</span><strong>{stats.data.processing_documents}</strong><p>{stats.data.failed_documents} failed; {stats.data.needs_review_documents} need review.</p></div><div className="metric metric--available"><span>Collections</span><strong>{stats.data.collections}</strong><p>{health.isSuccess ? "API connected." : "API health unavailable."}</p></div></div>}</section>
    <section className="grid-2" aria-label="Activity and service status"><div className="panel"><div className="panel__header"><div><h2>Recent authorised documents</h2><p>Persistent records visible to your current organisation membership.</p></div><Button asChild variant="ghost" size="sm"><Link href="/documents">All documents</Link></Button></div>{recent.isPending ? <LoadingState label="Loading recent documents…" /> : recent.isError ? <ErrorState message={recent.error.message} retry={() => recent.refetch()} /> : recent.data.items.length ? <div className="result-list">{recent.data.items.map((document) => <Link key={document.id} href={`/documents/${document.id}`} className="result-card"><div><h3>{document.title}</h3><div className="result-card__meta"><Badge>{document.category}</Badge><Badge tone={document.review_status === "verified" ? "success" : "warning"}>{document.review_status.replace("_", " ")}</Badge><Badge>{document.visibility}</Badge></div></div><ArrowRight aria-hidden="true" size={18} /></Link>)}</div> : <EmptyState title="No authorised documents" description={canUpload ? "Upload a synthetic document to create the first persistent record." : "Ask an administrator to grant access to workspace documents."} action={canUpload ? <UploadDialog trigger={<Button type="button"><UploadCloud aria-hidden="true" size={17} />Upload a document</Button>} /> : undefined} />}</div><div className="panel"><div className="panel__header"><div><h2>Backend connection</h2><p>The health endpoint exposes no organisation or document information.</p></div><FileSearch aria-hidden="true" size={24} /></div>{health.isPending ? <LoadingState label="Checking FastAPI…" /> : health.isError ? <ErrorState message="Start the backend on localhost port 8002, then retry." retry={() => health.refetch()} /> : <div className="state-panel"><Badge tone="success">Healthy</Badge><div><h3>Authorised API ready</h3><p>Organisation data requires a valid Clerk session token.</p></div></div>}</div></section>
  </div>;
}
