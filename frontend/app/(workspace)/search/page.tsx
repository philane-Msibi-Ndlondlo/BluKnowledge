"use client";

import { z } from "zod";
import { useForm } from "react-hook-form";
import { useEffect } from "react";
import { Search as SearchIcon } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { useSearch } from "@/hooks/use-api";

const schema = z.object({ query: z.string().trim().min(1, "Enter a question or phrase.").max(2000), k: z.coerce.number().int().min(1).max(50), category: z.string() });
type FormValues = z.infer<typeof schema>;

export default function SearchPage() {
  const search = useSearch();
  const { register, handleSubmit, setError, setValue, formState: { errors } } = useForm<FormValues>({ defaultValues: { query: "", k: 5, category: "" } });
  useEffect(() => { const value = new URLSearchParams(window.location.search).get("q"); if (value) setValue("query", value); }, [setValue]);

  const submit = (values: FormValues) => {
    const parsed = schema.safeParse(values);
    if (!parsed.success) { parsed.error.issues.forEach((issue) => setError(issue.path[0] as keyof FormValues, { message: issue.message })); return; }
    search.mutate({ query: parsed.data.query, k: parsed.data.k, category: parsed.data.category || undefined });
  };

  return <div className="stack">
    <PageHeader title="Knowledge search" description="Rank indexed passages with semantic search. Scores show retrieval similarity, not calibrated probability." />
    <form className="panel form-grid" onSubmit={handleSubmit(submit)} noValidate>
      <div className="field"><label htmlFor="search-query">Search query</label><Input id="search-query" placeholder="termination terms in supplier agreements" aria-invalid={Boolean(errors.query)} {...register("query")} /><span className="field-help">{errors.query?.message ?? "Natural language, up to 2,000 characters."}</span></div>
      <div className="field"><label htmlFor="category">Category</label><Select id="category" {...register("category")}><option value="">All categories</option><option value="contract">Contract</option><option value="invoice">Invoice</option><option value="quotation">Quotation</option><option value="receipt">Receipt</option><option value="policy">Policy</option><option value="other">Other</option></Select><span className="field-help">Exact backend filter.</span></div>
      <div className="field"><label htmlFor="top-k">Top results</label><Select id="top-k" {...register("k")}><option value="3">3 results</option><option value="5">5 results</option><option value="10">10 results</option><option value="20">20 results</option><option value="50">50 results</option></Select><span className="field-help">Backend limit: 50.</span></div>
      <Button type="submit" variant="primary" disabled={search.isPending}>{search.isPending ? "Searching…" : "Search"}<SearchIcon aria-hidden="true" size={17} /></Button>
    </form>

    <section aria-live="polite">
      {search.isPending ? <LoadingState label="Ranking indexed passages…" /> : search.isError ? <ErrorState message={search.error.message} retry={() => search.variables && search.mutate(search.variables)} /> : search.data ? <>
        <div className="panel__header"><div><h2>{search.data.results.length ? `${search.data.results.length} ranked results` : "No matching passages"}</h2><p>Completed in {search.data.duration.toFixed(4)} seconds for “{search.data.query}”.</p></div><Badge tone="active">Similarity scores</Badge></div>
        {search.data.results.length ? <ol className="result-list">{search.data.results.map((result, index) => <li key={result.id} className="result-card"><div><h3>{index + 1}. {result.title}</h3><p>{result.content}</p><div className="result-card__meta"><Badge>{result.category}</Badge><span>Source {result.id}</span></div></div><div className="result-score"><span>Retrieval score</span><strong>{result.score.toFixed(4)}</strong></div></li>)}</ol> : <EmptyState title="No passages matched" description="Try broader wording, remove the category filter or increase the result limit." />}
      </> : <EmptyState title="Search indexed knowledge" description="Enter a natural-language query to retrieve ranked passages from the verified /api/search endpoint." />}
    </section>
  </div>;
}
