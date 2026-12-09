import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ session: { isAuthenticated: false, orgId: null as string | null } }));
const redirect = vi.hoisted(() => vi.fn((path: string) => { throw new Error(`redirect:${path}`); }));

vi.mock("@clerk/nextjs/server", () => ({ auth: vi.fn(async () => state.session) }));
vi.mock("next/navigation", () => ({ redirect }));
vi.mock("@/components/app-shell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

import WorkspaceLayout from "@/app/(workspace)/layout";

describe("protected workspace authentication states", () => {
  beforeEach(() => { redirect.mockClear(); delete process.env.CLERK_ALLOWED_ORGANIZATION_ID; });

  it("redirects signed-out users to sign in", async () => {
    state.session = { isAuthenticated: false, orgId: null };
    await expect(WorkspaceLayout({ children: <div /> })).rejects.toThrow("redirect:/sign-in");
  });

  it("routes authenticated users without an active organisation to the Clerk task", async () => {
    state.session = { isAuthenticated: true, orgId: null };
    await expect(WorkspaceLayout({ children: <div /> })).rejects.toThrow("redirect:/sign-in/tasks/choose-organization");
  });

  it("fails closed for an unconfigured or incorrect organisation", async () => {
    state.session = { isAuthenticated: true, orgId: "org_other" };
    process.env.CLERK_ALLOWED_ORGANIZATION_ID = "org_allowed";
    await expect(WorkspaceLayout({ children: <div /> })).rejects.toThrow("redirect:/unauthorized");
  });
});
