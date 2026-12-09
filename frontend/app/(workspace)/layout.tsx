import { auth } from "@clerk/nextjs/server";
import { redirect } from "next/navigation";
import { AppShell } from "@/components/app-shell";

export default async function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  const session = await auth();
  if (!session.isAuthenticated) redirect("/sign-in");
  if (!session.orgId) redirect("/sign-in/tasks/choose-organization");
  const allowedOrganizationId = process.env.CLERK_ALLOWED_ORGANIZATION_ID;
  if (!allowedOrganizationId || session.orgId !== allowedOrganizationId) redirect("/unauthorized");
  return <AppShell>{children}</AppShell>;
}
