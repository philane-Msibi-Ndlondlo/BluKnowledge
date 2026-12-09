import { AlertTriangle, Database, LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";

export function LoadingState({ label = "Loading data…" }: { label?: string }) {
  return <div className="state-panel" role="status"><LoaderCircle className="spinner" aria-hidden="true" size={22} /><div><h3>{label}</h3><p>The workspace is waiting for the backend response.</p></div></div>;
}

export function EmptyState({ title, description, action }: { title: string; description: string; action?: React.ReactNode }) {
  return <div className="state-panel"><Database aria-hidden="true" size={24} /><div><h3>{title}</h3><p>{description}</p>{action ? <div className="state-panel__action">{action}</div> : null}</div></div>;
}

export function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="state-panel state-panel--error" role="alert"><AlertTriangle aria-hidden="true" size={24} /><div><h3>Backend request failed</h3><p>{message}</p>{retry ? <Button type="button" onClick={retry}>Try again</Button> : null}</div></div>;
}

export function UnavailableState({ title, description }: { title: string; description: string }) {
  return <div className="unavailable"><span>API needed</span><h3>{title}</h3><p>{description}</p></div>;
}
