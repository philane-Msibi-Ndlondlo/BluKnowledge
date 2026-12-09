import { UserProfile } from "@clerk/nextjs";
import { Suspense } from "react";
import { ClerkSurface } from "@/components/clerk-surface";

export default function UserProfilePage() {
  return <main className="auth-page"><ClerkSurface label="Loading your profile…"><Suspense><UserProfile routing="path" path="/user-profile" /></Suspense></ClerkSurface></main>;
}
