"use client";

import { useAuth } from "@clerk/nextjs";
import { Search, UploadCloud } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { UploadDialog } from "@/components/upload-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { useDocuments } from "@/hooks/use-api";

export default function DocumentsPage() {
  const { orgRole } = useAuth();
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [visibility, setVisibility] = useState("");
  const [page, setPage] = useState(1);
  const canUpload = orgRole === "org:admin" || orgRole === "org:member";
  const documents = useDocuments({ page, page_size: 20, query, category, visibility, sort_by: "updated_at", sort_order: "desc" });

  return <div className="stack">
    <PageHeader title="Documents" description="Browse persistent records authorised for your active organisation and document grants." action={canUpload ? <UploadDialog /> : undefined} />
    <div className="panel form-grid"><div className="field"><label htmlFor="document-search">Search documents</label><Input id="document-search" value={query} onChange={(event) => { setQuery(event.target.value); setPage(1); }} placeholder="Title or extracted text" /><span className="field-help">Filtered by the backend after authorisation.</span></div><div className="field"><label htmlFor="document-category">Category</label><Select id="document-category" value={category} onChange={(event) => { setCategory(event.target.value); setPage(1); }}><option value="">All categories</option><option value="contract">Contract</option><option value="invoice">Invoice</option><option value="quotation">Quotation</option><option value="receipt">Receipt</option><option value="policy">Policy</option><option value="other">Other</option></Select></div><div className="field"><label htmlFor="document-visibility">Visibility</label><Select id="document-visibility" value={visibility} onChange={(event) => { setVisibility(event.target.value); setPage(1); }}><option value="">All authorised</option><option value="organization">Organisation-wide</option><option value="restricted">Restricted</option></Select></div><Button type="button" variant="secondary" onClick={() => { setQuery(""); setCategory(""); setVisibility(""); setPage(1); }}><Search aria-hidden="true" size={16} />Clear filters</Button></div>
    <section aria-labelledby="documents-title"><div className="panel__header"><div><h2 id="documents-title">Authorised library</h2><p>Only documents admitted by backend policy are returned.</p></div>{documents.data ? <Badge>{documents.data.total} total</Badge> : null}</div>{documents.isPending ? <LoadingState label="Loading authorised documents…" /> : documents.isError ? <ErrorState message={documents.error.message} retry={() => documents.refetch()} /> : documents.data.items.length ? <><div className="panel"><table className="data-table"><thead><tr><th>Document</th><th>Type</th><th>Visibility</th><th>Status</th><th>Review</th><th>Action</th></tr></thead><tbody>{documents.data.items.map((document) => <tr key={document.id}><td data-label="Document"><strong>{document.title}</strong><br /><span>{document.filename ?? document.id}</span></td><td data-label="Type"><Badge>{document.category}</Badge></td><td data-label="Visibility"><Badge tone={document.visibility === "restricted" ? "warning" : "neutral"}>{document.visibility}</Badge></td><td data-label="Status"><Badge tone={document.processing_status === "ready" ? "active" : "warning"}>{document.processing_status.replace("_", " ")}</Badge></td><td data-label="Review">{document.review_status.replace("_", " ")}</td><td data-label="Action"><Button asChild size="sm"><Link href={`/documents/${document.id}`}>Open</Link></Button></td></tr>)}</tbody></table></div><div className="pagination"><Button type="button" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>Previous</Button><span>Page {documents.data.page} of {Math.max(documents.data.pages, 1)}</span><Button type="button" disabled={page >= documents.data.pages} onClick={() => setPage((value) => value + 1)}>Next</Button></div></> : <EmptyState title="No authorised documents match" description="Change the filters, or ask an administrator to review your access." action={canUpload ? <UploadDialog trigger={<Button type="button" variant="primary"><UploadCloud aria-hidden="true" size={17} />Upload document</Button>} /> : undefined} />}</section>
  </div>;
}
