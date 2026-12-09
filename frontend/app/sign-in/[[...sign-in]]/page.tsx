import { SignIn } from "@clerk/nextjs";
import { Suspense } from "react";
import { ClerkSurface } from "@/components/clerk-surface";

export default function SignInPage() {
  return (
    <main className="auth-page">
      <div className="auth-page__intro"><span className="brand__mark">BK</span><h1>Sign in to BluKnowledge</h1><p>Access is limited to invited members of the authorised Blu I Tech organisation.</p></div>
      <ClerkSurface label="Loading secure sign-in…"><Suspense>
        <SignIn signUpUrl="/sign-up" fallbackRedirectUrl="/dashboard" />
      </Suspense></ClerkSurface>
    </main>
  );
}
