import { SignUp } from "@clerk/nextjs";
import { Suspense } from "react";
import { ClerkSurface } from "@/components/clerk-surface";

export default function SignUpPage() {
  return (
    <main className="auth-page">
      <div className="auth-page__intro"><span className="brand__mark">BK</span><h1>Accept your invitation</h1><p>Accounts require a Clerk organisation invitation. A verified email domain alone does not grant access.</p></div>
      <ClerkSurface label="Loading invitation acceptance…"><Suspense>
        <SignUp signInUrl="/sign-in" fallbackRedirectUrl="/dashboard" />
      </Suspense></ClerkSurface>
    </main>
  );
}
