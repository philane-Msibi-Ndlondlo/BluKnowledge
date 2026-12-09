"use client";

import { ClerkLoaded, ClerkLoading } from "@clerk/nextjs";
import { LoaderCircle } from "lucide-react";

export function ClerkSurface({ children, label = "Loading secure account controls…" }: { children: React.ReactNode; label?: string }) {
  return <><ClerkLoading><div className="panel auth-clerk-loading" role="status"><LoaderCircle className="spinner" aria-hidden="true" size={24} /><div><h2>{label}</h2><p>Connecting to the configured Clerk development instance.</p></div></div></ClerkLoading><ClerkLoaded>{children}</ClerkLoaded></>;
}
