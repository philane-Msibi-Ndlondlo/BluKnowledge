"use client";

import { useAuth } from "@clerk/nextjs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Boxes, FolderPlus, Trash2 } from "lucide-react";
import { FormEvent, useState } from "react";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { useAuthenticatedApi, useCollectionMutations, useCollections } from "@/hooks/use-api";
import type { CollectionSummary } from "@/lib/api/types";

function CollectionCard({ collection }: { collection: CollectionSummary }) {
  const { orgRole } = useAuth();
  const api = useAuthenticatedApi();
  const cache = useQueryClient();
  const mutations = useCollectionMutations();
  const [documentId, setDocumentId] = useState("");
  const [userId, setUserId] = useState("");
  const [permission, setPermission] = useState<"view" | "manage">("view");
  const invalidate = async () => { await Promise.all([cache.invalidateQueries({ queryKey: ["collections"] }), cache.invalidateQueries({ queryKey: ["documents"] }), cache.invalidateQueries({ queryKey: ["document-stats"] })]); };
  const add = useMutation({ mutationFn: () => api.addCollectionDocument(collection.id, documentId.trim()), onSuccess: async () => { setDocumentId(""); await invalidate(); } });
  const removeDocument = useMutation({ mutationFn: () => api.removeCollectionDocument(collection.id, documentId.trim()), onSuccess: async () => { setDocumentId(""); await invalidate(); } });
  const grants = useQuery({ queryKey: ["collection-grants", collection.id], queryFn: ({ signal }) => api.listCollectionGrants(collection.id, signal), enabled: orgRole === "org:admin" && collection.can_manage });
  const setGrant = useMutation({ mutationFn: () => api.setCollectionGrant(collection.id, { user_id: userId.trim(), permission }), onSuccess: async () => { setUserId(""); await cache.invalidateQueries({ queryKey: ["collection-grants", collection.id] }); } });
  const revoke = useMutation({ mutationFn: (subjectId: string) => api.removeCollectionGrant(collection.id, subjectId), onSuccess: () => cache.invalidateQueries({ queryKey: ["collection-grants", collection.id] }) });
  const operationError = add.error ?? removeDocument.error ?? setGrant.error ?? revoke.error;

  return <article className="panel stack stack--sm"><div className="panel__header"><Boxes aria-hidden="true" size={24} /><Badge>{collection.document_count} documents</Badge></div><h3>{collection.name}</h3><p className="section-copy">{collection.description || "No description."}</p><div className="result-card__meta"><Badge tone={collection.can_manage ? "active" : "neutral"}>{collection.can_manage ? "Can manage" : "View only"}</Badge></div>
    {collection.can_manage ? <><div className="field"><label htmlFor={`collection-document-${collection.id}`}>Document membership</label><Input id={`collection-document-${collection.id}`} placeholder="Document ID" value={documentId} onChange={(event) => setDocumentId(event.target.value)} /><span className="field-help">Both collection and document management permission are checked by the backend.</span></div><div className="suggestions"><Button type="button" size="sm" disabled={!documentId.trim() || add.isPending} onClick={() => add.mutate()}>Add document</Button><Button type="button" size="sm" variant="ghost" disabled={!documentId.trim() || removeDocument.isPending} onClick={() => removeDocument.mutate()}>Remove document</Button></div></> : null}
    {orgRole === "org:admin" && collection.can_manage ? <div className="collection-permissions"><h4>Collection grants</h4><form className="inline-form" onSubmit={(event) => { event.preventDefault(); if (userId.trim()) setGrant.mutate(); }}><Input aria-label="Clerk user ID" placeholder="user_…" value={userId} onChange={(event) => setUserId(event.target.value)} /><Select aria-label="Collection permission" value={permission} onChange={(event) => setPermission(event.target.value as "view" | "manage")}><option value="view">View</option><option value="manage">Manage</option></Select><Button type="submit" size="sm" disabled={!userId.trim() || setGrant.isPending}>Save</Button></form>{grants.isPending ? <p className="field-help">Loading grants…</p> : grants.data?.length ? <ul className="compact-list">{grants.data.map((grant) => <li key={grant.user_id}><span>{grant.user_id} · {grant.permission}</span><Button type="button" size="sm" variant="ghost" onClick={() => revoke.mutate(grant.user_id)}>Revoke</Button></li>)}</ul> : <p className="field-help">No explicit collection grants.</p>}</div> : null}
    {operationError ? <p className="form-error" role="alert">{operationError.message}</p> : null}
    {collection.can_manage ? <div className="danger-row"><span>Deleting the collection retains its documents.</span><Button type="button" size="sm" variant="danger" onClick={() => { if (window.confirm(`Delete the collection “${collection.name}”? Documents will be retained.`)) mutations.remove.mutate(collection.id); }}><Trash2 aria-hidden="true" size={15} />Delete</Button></div> : null}
  </article>;
}

export default function CollectionsPage() {
  const { orgRole } = useAuth();
  const collections = useCollections();
  const mutations = useCollectionMutations();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const canCreate = orgRole === "org:admin" || orgRole === "org:member";
  const submit = (event: FormEvent) => { event.preventDefault(); if (!name.trim()) return; mutations.create.mutate({ name: name.trim(), description: description.trim() || undefined }, { onSuccess: () => { setName(""); setDescription(""); } }); };
  return <div className="stack"><PageHeader title="Collections" description="Organise authorised documents and inherit explicit collection grants." />{canCreate ? <section className="panel"><div className="panel__header"><div><h2>Create collection</h2><p>Members manage collections they create or have a manage grant for; administrators manage all collections.</p></div><FolderPlus aria-hidden="true" size={24} /></div><form className="inline-form" onSubmit={submit}><Input aria-label="Collection name" placeholder="Collection name" maxLength={160} value={name} onChange={(event) => setName(event.target.value)} /><Input aria-label="Collection description" placeholder="Optional description" maxLength={1000} value={description} onChange={(event) => setDescription(event.target.value)} /><Button type="submit" variant="primary" disabled={!name.trim() || mutations.create.isPending}>Create</Button></form>{mutations.create.isError ? <p className="form-error" role="alert">{mutations.create.error.message}</p> : null}</section> : null}
    <section><div className="panel__header"><div><h2>Authorised collections</h2><p>Deny-by-default visibility is applied by the backend.</p></div>{collections.data ? <Badge>{collections.data.total} total</Badge> : null}</div>{collections.isPending ? <LoadingState label="Loading collections…" /> : collections.isError ? <ErrorState message={collections.error.message} retry={() => collections.refetch()} /> : collections.data.items.length ? <div className="grid-3">{collections.data.items.map((collection) => <CollectionCard collection={collection} key={collection.id} />)}</div> : <EmptyState title="No authorised collections" description={canCreate ? "Create a collection to group related workspace documents." : "Ask an administrator to grant collection access."} />}</section>
  </div>;
}
