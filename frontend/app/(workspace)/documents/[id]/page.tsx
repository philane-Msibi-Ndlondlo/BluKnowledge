"use client";

import { useAuth } from "@clerk/nextjs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, FileText, ShieldAlert, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { useAuthenticatedApi, useDocument, useDocumentChunks, useDocumentMutations, useDocumentText } from "@/hooks/use-api";
import { ApiError } from "@/lib/api/client";
import type { DocumentVisibility } from "@/lib/api/types";

function Permissions({ documentId }: { documentId: string }) {
  const { orgRole } = useAuth();
  const api = useAuthenticatedApi();
  const cache = useQueryClient();
  const [userId, setUserId] = useState("");
  const [permission, setPermission] = useState<"view" | "manage">("view");
  const grants = useQuery({ queryKey: ["document-grants", documentId], queryFn: ({ signal }) => api.listDocumentGrants(documentId, signal), enabled: orgRole === "org:admin" });
  const save = useMutation({ mutationFn: () => api.setDocumentGrant(documentId, { user_id: userId.trim(), permission }), onSuccess: async () => { setUserId(""); await cache.invalidateQueries({ queryKey: ["document-grants", documentId] }); } });
  const remove = useMutation({ mutationFn: (subjectId: string) => api.removeDocumentGrant(documentId, subjectId), onSuccess: () => cache.invalidateQueries({ queryKey: ["document-grants", documentId] }) });
  if (orgRole !== "org:admin") return null;
  return <section className="panel"><div className="panel__header"><div><h2>Explicit access grants</h2><p>Administrator-only grants for active organisation members. Clerk user IDs are resolved and validated by the backend.</p></div></div><form className="inline-form" onSubmit={(event) => { event.preventDefault(); if (userId.trim()) save.mutate(); }}><Input aria-label="Clerk user ID" placeholder="user_…" value={userId} onChange={(event) => setUserId(event.target.value)} /><Select aria-label="Permission" value={permission} onChange={(event) => setPermission(event.target.value as "view" | "manage")}><option value="view">View</option><option value="manage">Manage</option></Select><Button type="submit" disabled={!userId.trim() || save.isPending}>Save grant</Button></form>{save.isError ? <p className="form-error" role="alert">{save.error.message}</p> : null}{grants.isPending ? <LoadingState label="Loading grants…" /> : grants.isError ? <ErrorState message={grants.error.message} retry={() => grants.refetch()} /> : grants.data?.length ? <ul className="feature-list">{grants.data.map((grant) => <li key={grant.user_id}><div><strong>{grant.user_id}</strong><p>{grant.permission} access</p></div><Button type="button" variant="danger" size="sm" onClick={() => remove.mutate(grant.user_id)}>Revoke</Button></li>)}</ul> : <p className="section-copy">No explicit user grants. Owner and administrator access still apply.</p>}</section>;
}

export default function DocumentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const api = useAuthenticatedApi();
  const document = useDocument(id);
  const contentAvailable = document.data?.processing_status === "ready" || document.data?.processing_status === "needs_review";
  const text = useDocumentText(id, contentAvailable);
  const chunks = useDocumentChunks(id, contentAvailable);
  const mutations = useDocumentMutations(id);
  const download = useMutation({ mutationFn: () => api.downloadDocument(id), onSuccess: ({ blob, filename }) => { const url = URL.createObjectURL(blob); const anchor = window.document.createElement("a"); anchor.href = url; anchor.download = filename; anchor.click(); URL.revokeObjectURL(url); } });
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("");
  const [visibility, setVisibility] = useState<DocumentVisibility | "">("");
  if (document.isPending) return <div className="stack"><PageHeader title="Document" description="Loading authorised record…" /><LoadingState /></div>;
  if (document.isError) {
    const forbidden = document.error instanceof ApiError && document.error.status === 403;
    return <div className="stack"><PageHeader title={forbidden ? "Access forbidden" : "Document unavailable"} description="The backend did not return document content." /><EmptyState title={forbidden ? "You do not have access" : "Document not found"} description={forbidden ? "Switch to the authorised organisation or ask an administrator for a grant." : "The record may have been deleted, or access is intentionally concealed."} action={<Button asChild><Link href="/documents">Return to documents</Link></Button>} /></div>;
  }
  const item = document.data;
  const extraction = item.extracted_data;
  const hasOriginal = item.metadata.original_available === true && item.metadata.legacy_without_original !== true;
  const submit = (event: FormEvent) => { event.preventDefault(); const changes: { title?: string; category?: string; visibility?: DocumentVisibility } = {}; if (title.trim()) changes.title = title.trim(); if (category) changes.category = category; if (visibility) changes.visibility = visibility; mutations.update.mutate(changes, { onSuccess: () => { setTitle(""); setCategory(""); setVisibility(""); } }); };
  const deleteDocument = () => { if (window.confirm("Delete this document, its searchable chunks, extraction and grants? Audit metadata will be retained.")) mutations.remove.mutate(undefined, { onSuccess: () => router.push("/documents") }); };

  return <div className="stack"><PageHeader title={item.title} description={`Document ${item.id}`} action={<div className="suggestions">{hasOriginal ? <Button type="button" onClick={() => download.mutate()} disabled={download.isPending}><Download aria-hidden="true" size={16} />Download original</Button> : null}<Button asChild><Link href="/documents">Back to documents</Link></Button></div>} /><dl className="document-meta"><div><dt>Classification</dt><dd>{item.document_type ?? item.category}</dd></div><div><dt>Index status</dt><dd><Badge tone={item.processing_status === "ready" ? "active" : "warning"}>{item.processing_status.replace("_", " ")}</Badge></dd></div><div><dt>Visibility</dt><dd><Badge tone={item.visibility === "restricted" ? "warning" : "neutral"}>{item.visibility}</Badge></dd></div><div><dt>Original</dt><dd>{hasOriginal ? "Private file available" : "Legacy record — no stored original"}</dd></div><div><dt>Evidence verification</dt><dd>{item.evidence_verified ? "Verified" : "Needs review"}</dd></div></dl>{download.isError ? <p className="form-error" role="alert">{download.error.message}</p> : null}
    {item.can_manage ? <section className="panel"><div className="panel__header"><div><h2>Manage document</h2><p>Only changed fields are submitted. Permission checks are repeated by the backend.</p></div></div><form className="form-grid" onSubmit={submit}><div className="field"><label htmlFor="edit-title">Title</label><Input id="edit-title" value={title} onChange={(event) => setTitle(event.target.value)} placeholder={item.title} /></div><div className="field"><label htmlFor="edit-category">Category</label><Select id="edit-category" value={category} onChange={(event) => setCategory(event.target.value)}><option value="">Keep {item.category}</option><option value="contract">Contract</option><option value="invoice">Invoice</option><option value="quotation">Quotation</option><option value="receipt">Receipt</option><option value="policy">Policy</option><option value="other">Other</option></Select></div><div className="field"><label htmlFor="edit-visibility">Visibility</label><Select id="edit-visibility" value={visibility} onChange={(event) => setVisibility(event.target.value as DocumentVisibility | "")}><option value="">Keep {item.visibility}</option><option value="organization">Organisation-wide</option><option value="restricted">Restricted</option></Select></div><Button type="submit" disabled={mutations.update.isPending || (!title.trim() && !category && !visibility)}>Save changes</Button></form>{mutations.update.isError ? <p className="form-error" role="alert">{mutations.update.error.message}</p> : null}<div className="danger-row"><p>Deletion permanently removes the record and searchable derivatives.</p><Button type="button" variant="danger" onClick={deleteDocument} disabled={mutations.remove.isPending}><Trash2 aria-hidden="true" size={16} />Delete document</Button></div></section> : null}
    <div className="grid-2"><section className="panel"><div className="panel__header"><div><h2>Extracted business information</h2><p>Persistent structured extraction returned by the authorised endpoint.</p></div><FileText aria-hidden="true" size={24} /></div>{extraction ? <><p>{extraction.summary}</p>{extraction.fields.length ? <dl className="field-list">{extraction.fields.map((field, index) => <div className="field-row" key={`${field.name}-${index}`}><dt>{field.name}</dt><dd><strong>{field.value}</strong><blockquote>“{field.evidence}”</blockquote></dd></div>)}</dl> : <p>No structured fields were extracted.</p>}</> : <p>No extraction is available.</p>}</section><section className="stack stack--sm"><div className="panel"><div className="panel__header"><div><h2>Classification evidence</h2><p>Evidence used to classify the document.</p></div>{item.evidence_verified ? <CheckCircle2 aria-hidden="true" size={24} /> : <ShieldAlert aria-hidden="true" size={24} />}</div><blockquote className="evidence">“{item.classification_evidence ?? "No classification quotation available."}”</blockquote></div><div className="panel"><h2>Review status</h2><p className="section-copy">{item.review_status.replace("_", " ")}. {item.evidence_verified ? "The backend found all quoted evidence in the source text." : "Review the source before relying on extracted values."}</p></div></section></div>
    {contentAvailable ? <div className="grid-2"><section className="panel"><h2>Extracted text</h2>{text.isPending ? <LoadingState label="Loading text…" /> : text.isError ? <ErrorState message={text.error.message} retry={() => text.refetch()} /> : <pre className="document-text">{text.data.content}</pre>}</section><section className="panel"><h2>Document chunks ({item.chunk_count})</h2>{chunks.isPending ? <LoadingState label="Loading chunks…" /> : chunks.isError ? <ErrorState message={chunks.error.message} retry={() => chunks.refetch()} /> : chunks.data.items.length ? <ol className="sources">{chunks.data.items.map((chunk) => <li className="source-card" key={chunk.id}><Badge>Chunk {chunk.chunk_index}</Badge><p>{chunk.content}</p></li>)}</ol> : <p>No chunks are available.</p>}</section></div> : <section className="panel"><h2>Content is not published yet</h2><p className="section-copy">The private original is available to authorised users, but extracted text, chunks and intelligence remain unavailable until processing reaches ready or needs review.</p><Button asChild><Link href="/processing">Track processing</Link></Button></section>}
    {item.can_manage ? <Permissions documentId={id} /> : null}
  </div>;
}
