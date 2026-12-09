"use client";

import { Building2, Laptop, Moon, Server, Sun, UserRound } from "lucide-react";
import Link from "next/link";
import { useTheme } from "next-themes";
import { PageHeader } from "@/components/page-header";
import { ErrorState, LoadingState } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useWorkspaceSettings } from "@/hooks/use-api";

export default function SettingsPage() {
  const { theme, setTheme } = useTheme();
  const workspace = useWorkspaceSettings();
  return <div className="stack"><PageHeader title="Settings" description="Review your active workspace identity, Clerk account and local interface preferences." /><div className="grid-2"><section className="panel"><div className="panel__header"><div><h2>Workspace access</h2><p>Resolved from a verified Clerk session, never from browser-supplied identifiers.</p></div><Building2 aria-hidden="true" size={24} /></div>{workspace.isPending ? <LoadingState label="Resolving workspace membership…" /> : workspace.isError ? <ErrorState message={workspace.error.message} retry={() => workspace.refetch()} /> : <dl className="field-list"><div className="field-row"><dt>Organisation</dt><dd>{workspace.data.organization_name}</dd></div><div className="field-row"><dt>Role</dt><dd><Badge tone="active">{workspace.data.role}</Badge></dd></div><div className="field-row"><dt>Organisation ID</dt><dd>{workspace.data.organization_id}</dd></div><div className="field-row"><dt>User ID</dt><dd>{workspace.data.user_id}</dd></div></dl>}<div className="dialog-actions"><Button asChild><Link href="/organization"><Building2 aria-hidden="true" size={16} />Manage organisation</Link></Button><Button asChild><Link href="/user-profile"><UserRound aria-hidden="true" size={16} />User profile</Link></Button></div></section><section className="panel"><div className="panel__header"><div><h2>Appearance</h2><p>Theme preference is stored locally in this browser.</p></div></div><div className="suggestions"><Button type="button" variant={theme === "light" ? "primary" : "secondary"} onClick={() => setTheme("light")}><Sun aria-hidden="true" size={17} />Light</Button><Button type="button" variant={theme === "dark" ? "primary" : "secondary"} onClick={() => setTheme("dark")}><Moon aria-hidden="true" size={17} />Dark</Button><Button type="button" variant={theme === "system" ? "primary" : "secondary"} onClick={() => setTheme("system")}><Laptop aria-hidden="true" size={17} />System</Button></div></section></div><section className="panel"><div className="panel__header"><div><h2>Local API</h2><p>Browser requests use a same-origin proxy and attach a short-lived Clerk bearer token.</p></div><Server aria-hidden="true" size={24} /></div><dl className="field-list"><div className="field-row"><dt>Browser path</dt><dd>/api</dd></div><div className="field-row"><dt>Default target</dt><dd>http://127.0.0.1:8002/api</dd></div><div className="field-row"><dt>Security boundary</dt><dd>FastAPI verifies session JWTs, organisation and role on every protected request.</dd></div></dl></section></div>;
}
