"use client";

import {
  BarChart3, Bot, Boxes, ChevronsLeft, ChevronsRight, FileStack, Gauge, Menu,
  Search, Settings, UploadCloud, Workflow, X,
} from "lucide-react";
import { OrganizationSwitcher, UserButton, useAuth } from "@clerk/nextjs";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useMemo, useState } from "react";
import { useHealth } from "@/hooks/use-api";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ThemeToggle } from "@/components/theme-toggle";
import { UploadDialog } from "@/components/upload-dialog";

const navigation = [
  { href: "/dashboard", label: "Dashboard", icon: Gauge },
  { href: "/assistant", label: "AI assistant", icon: Bot },
  { href: "/search", label: "Knowledge search", icon: Search },
  { href: "/documents", label: "Documents", icon: FileStack },
  { href: "/collections", label: "Collections", icon: Boxes },
  { href: "/processing", label: "Processing", icon: Workflow },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/settings", label: "Settings", icon: Settings },
];

function isActive(pathname: string, href: string) {
  return pathname === href || (href !== "/dashboard" && pathname.startsWith(`${href}/`));
}

function NavList({ pathname, onNavigate, collapsed = false }: { pathname: string; onNavigate?: () => void; collapsed?: boolean }) {
  const { orgRole } = useAuth();
  const visibleNavigation = navigation.filter(({ href }) => {
    if (href === "/analytics") return orgRole === "org:admin";
    if (href === "/processing") return orgRole === "org:admin" || orgRole === "org:member";
    return true;
  });
  return (
    <nav aria-label="Workspace navigation" className="sidebar__nav">
      {visibleNavigation.map(({ href, label, icon: Icon }) => (
        <Link key={href} href={href} onClick={onNavigate} className={cn("nav-link", isActive(pathname, href) && "nav-link--active")} aria-current={isActive(pathname, href) ? "page" : undefined} title={collapsed ? label : undefined}>
          <Icon aria-hidden="true" size={19} /><span>{label}</span>
        </Link>
      ))}
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const health = useHealth();
  const { orgRole } = useAuth();
  const canUpload = orgRole === "org:admin" || orgRole === "org:member";
  const segments = useMemo(() => pathname.split("/").filter(Boolean), [pathname]);

  return (
    <div className="app-shell" data-collapsed={collapsed}>
      <a className="skip-link" href="#main-content">Skip to content</a>
      <aside className="sidebar" aria-label="Primary">
        <Link href="/dashboard" className="brand" aria-label="BluKnowledge dashboard"><span className="brand__mark">BK</span><span className="brand__name">BluKnowledge</span></Link>
        <div className="workspace"><span>Workspace</span><strong>Blu I Tech</strong></div>
        <NavList pathname={pathname} collapsed={collapsed} />
        <button type="button" className="collapse-control" onClick={() => setCollapsed((value) => !value)} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
          {collapsed ? <ChevronsRight aria-hidden="true" size={18} /> : <ChevronsLeft aria-hidden="true" size={18} />}<span>{collapsed ? "Expand" : "Collapse"}</span>
        </button>
      </aside>

      <div className="app-frame">
        <header className="app-header">
          <Button type="button" variant="ghost" size="icon" className="mobile-menu-button" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Menu aria-hidden="true" size={20} /></Button>
          <div className="breadcrumbs" aria-label="Breadcrumb">
            <Link href="/dashboard">Workspace</Link>
            {segments.map((segment, index) => <span key={`${segment}-${index}`}><i aria-hidden="true">/</i>{segment.replaceAll("-", " ")}</span>)}
          </div>
          <div className="header-actions">
            <Badge tone={health.isSuccess ? "success" : health.isError ? "warning" : "neutral"}>{health.isSuccess ? "API connected" : health.isError ? "API unavailable" : "Checking API"}</Badge>
            {canUpload ? <UploadDialog trigger={<Button type="button" variant="primary" size="sm"><UploadCloud aria-hidden="true" size={16} />Upload</Button>} /> : null}
            <OrganizationSwitcher hidePersonal afterSelectOrganizationUrl="/dashboard" afterCreateOrganizationUrl="/dashboard" />
            <UserButton userProfileMode="navigation" userProfileUrl="/user-profile" />
            <ThemeToggle />
          </div>
        </header>
        <main id="main-content" className="main-content">{children}</main>
      </div>

      {mobileOpen ? <div className="mobile-nav" role="dialog" aria-modal="true" aria-label="Workspace navigation">
        <div className="mobile-nav__header"><Link href="/dashboard" className="brand" onClick={() => setMobileOpen(false)}><span className="brand__mark">BK</span><span className="brand__name">BluKnowledge</span></Link><Button type="button" variant="ghost" size="icon" aria-label="Close navigation" onClick={() => setMobileOpen(false)}><X aria-hidden="true" size={20} /></Button></div>
        <div className="workspace"><span>Workspace</span><strong>Blu I Tech</strong></div>
        <NavList pathname={pathname} onNavigate={() => setMobileOpen(false)} />
      </div> : null}
    </div>
  );
}
