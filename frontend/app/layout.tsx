import { ClerkProvider } from "@clerk/nextjs";
import { shadcn } from "@clerk/ui/themes";
import type { Metadata } from "next";
import "./globals.css";
import { Providers } from "@/components/providers";

export const metadata: Metadata = {
  title: { default: "BluKnowledge", template: "%s | BluKnowledge" },
  description: "AI-powered knowledge management and document intelligence for Blu I Tech.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" suppressHydrationWarning><body><ClerkProvider appearance={{ theme: shadcn }}><Providers>{children}</Providers></ClerkProvider></body></html>;
}
