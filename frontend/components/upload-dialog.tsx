"use client";

import { FileCheck2, FileUp, LoaderCircle, UploadCloud } from "lucide-react";
import { useAuth } from "@clerk/nextjs";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRef, useState } from "react";
import { toast } from "sonner";
import { uploadDocument } from "@/lib/api/client";
import type { DocumentVisibility, UploadResponse } from "@/lib/api/types";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Select } from "@/components/ui/input";

const MAX_SIZE = 10 * 1024 * 1024;
const allowed = ["pdf", "docx", "xlsx"];
const newIdempotencyKey = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`;

function validateFile(file: File) {
  const extension = file.name.split(".").pop()?.toLowerCase();
  if (!extension || !allowed.includes(extension)) return "Choose a PDF, DOCX or XLSX file.";
  if (file.size === 0) return "The selected file is empty.";
  if (file.size > MAX_SIZE) return "The file exceeds the 10 MB limit.";
  return null;
}

export function UploadDialog({ trigger }: { trigger?: React.ReactNode }) {
  const { getToken } = useAuth();
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const idempotencyRef = useRef(newIdempotencyKey());
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [processing, setProcessing] = useState(false);
  const [result, setResult] = useState<UploadResponse | null>(null);
  const [visibility, setVisibility] = useState<DocumentVisibility>("organization");

  const choose = (candidate?: File) => {
    if (!candidate) return;
    const issue = validateFile(candidate);
    setError(issue);
    setFile(issue ? null : candidate);
    setResult(null);
    idempotencyRef.current = newIdempotencyKey();
  };

  const upload = async () => {
    if (!file) { setError("Choose a document before uploading."); return; }
    setError(null);
    setProcessing(true);
    setProgress(0);
    abortRef.current = new AbortController();
    try {
      const token = await getToken();
      if (!token) throw new Error("Your authentication session is unavailable.");
      const response = await uploadDocument(file, visibility, token, setProgress, idempotencyRef.current, abortRef.current.signal);
      setResult(response);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["documents"] }),
        queryClient.invalidateQueries({ queryKey: ["document-stats"] }),
        queryClient.invalidateQueries({ queryKey: ["processing-jobs"] }),
      ]);
      toast.success(response.duplicate ? "Existing processing job found" : "Upload accepted", { description: "Processing continues in the background." });
    } catch (reason) {
      if (reason instanceof DOMException && reason.name === "AbortError") setError("Upload cancelled.");
      else setError(reason instanceof Error ? reason.message : "The document could not be uploaded.");
    } finally {
      setProcessing(false);
      abortRef.current = null;
    }
  };

  const reset = () => { setFile(null); setError(null); setProgress(null); setResult(null); setProcessing(false); setVisibility("organization"); idempotencyRef.current = newIdempotencyKey(); };

  return (
    <Dialog open={open} onOpenChange={(value) => { setOpen(value); if (!value && !processing) reset(); }}>
      <DialogTrigger asChild>{trigger ?? <Button type="button" variant="primary"><UploadCloud aria-hidden="true" size={17} />Upload document</Button>}</DialogTrigger>
      <DialogContent>
        <DialogHeader><DialogTitle>Upload a document</DialogTitle><DialogDescription>PDF, DOCX or XLSX. Maximum file size 10 MB. The upload finishes first; secure background processing is tracked separately.</DialogDescription></DialogHeader>
        {result ? <div className="upload-result"><FileCheck2 aria-hidden="true" size={28} /><div><h3>{result.duplicate ? "Already queued" : "Upload accepted"}</h3><p>Job {result.job_id}</p><p>Current stage: {result.status.replace("_", " ")}. No processing percentage is estimated.</p></div><Button asChild variant="primary"><Link href="/processing" onClick={() => setOpen(false)}>Track processing</Link></Button></div> : <>
          <div className="drop-zone" onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); choose(event.dataTransfer.files[0]); }}>
            <FileUp aria-hidden="true" size={28} /><strong>{file ? file.name : "Drop a document here"}</strong><span>{file ? `${(file.size / 1024 / 1024).toFixed(2)} MB` : "or choose a file from this device"}</span>
            <input ref={inputRef} className="visually-hidden" type="file" accept=".pdf,.docx,.xlsx" onChange={(event) => choose(event.target.files?.[0])} />
            <Button type="button" onClick={() => inputRef.current?.click()} disabled={processing}>Choose file</Button>
          </div>
          <div className="field"><label htmlFor="upload-visibility">Visibility</label><Select id="upload-visibility" value={visibility} onChange={(event) => setVisibility(event.target.value as DocumentVisibility)} disabled={processing}><option value="organization">Organisation-wide</option><option value="restricted">Restricted</option></Select><span className="field-help">Restricted documents are deny-by-default except for owners, administrators and explicit grants.</span></div>
          {processing ? <div className="upload-progress" role="status"><div><LoaderCircle className="spinner" aria-hidden="true" size={18} /><span>{progress === 100 ? "Securing upload…" : progress === null ? "Uploading…" : `Uploading ${progress}%`}</span></div><progress max={100} value={progress ?? undefined} /></div> : null}
          {error ? <p className="form-error" role="alert">{error}</p> : null}
          <div className="dialog-actions"><Button type="button" variant="ghost" onClick={() => setOpen(false)} disabled={processing}>Cancel</Button>{processing ? <Button type="button" variant="secondary" onClick={() => abortRef.current?.abort()}>Stop upload</Button> : <Button type="button" variant="primary" onClick={upload} disabled={!file}>Upload document</Button>}</div>
        </>}
      </DialogContent>
    </Dialog>
  );
}
