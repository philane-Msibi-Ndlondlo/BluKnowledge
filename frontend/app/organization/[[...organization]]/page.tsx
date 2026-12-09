import { OrganizationProfile } from "@clerk/nextjs";
import { Suspense } from "react";
import { ClerkSurface } from "@/components/clerk-surface";

export default function OrganizationPage() {
  return <main className="auth-page"><ClerkSurface label="Loading organisation settings…"><Suspense><OrganizationProfile routing="path" path="/organization" /></Suspense></ClerkSurface></main>;
}
