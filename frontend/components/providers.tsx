"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useAuth } from "@clerk/nextjs";
import { ThemeProvider } from "next-themes";
import { useEffect, useRef, useState } from "react";
import { Toaster } from "sonner";

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(() => new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false } } }));

  return (
    <ThemeProvider attribute="data-mode" defaultTheme="system" enableSystem>
      <QueryClientProvider client={queryClient}>
        <AuthCacheBoundary queryClient={queryClient}>{children}</AuthCacheBoundary>
        <Toaster position="bottom-right" richColors closeButton />
      </QueryClientProvider>
    </ThemeProvider>
  );
}

function AuthCacheBoundary({ children, queryClient }: { children: React.ReactNode; queryClient: QueryClient }) {
  const { userId, orgId } = useAuth();
  const previousIdentity = useRef<string | null>(null);
  useEffect(() => {
    const identity = userId && orgId ? `${userId}:${orgId}` : null;
    if (previousIdentity.current !== null && previousIdentity.current !== identity) queryClient.clear();
    previousIdentity.current = identity;
  }, [orgId, queryClient, userId]);
  return children;
}
