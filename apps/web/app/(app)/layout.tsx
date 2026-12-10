"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  ChevronDown,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  Plus,
  Search,
  Settings,
  Shield,
  Sparkles,
  X,
} from "lucide-react";
import { useAuth, useWorkspace } from "@/components/providers";
import { Logo } from "@/components/brand";
import { cn, initials } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Spinner } from "@/components/ui/feedback";

const navigation = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/chat", label: "Ask DocMind", icon: Bot },
  { href: "/studio", label: "AI Studio", icon: Sparkles },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
];

const secondary = [
  { href: "/settings", label: "Settings", icon: Settings },
];

function isActive(pathname: string, href: string): boolean {
  if (href === "/dashboard") return pathname === href;
  return pathname === href || pathname.startsWith(`${href}/`);
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const { workspaces, workspaceId, setWorkspaceId, loading: workspaceLoading } = useWorkspace();
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = React.useState(false);
  const [userMenu, setUserMenu] = React.useState(false);

  React.useEffect(() => {
    if (!loading && !user) {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [loading, user, router, pathname]);

  React.useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  if (loading || !user) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 text-sm text-muted-foreground">
        <Spinner className="h-7 w-7" />
        Preparing your workspace…
      </div>
    );
  }

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center justify-between px-5">
        <Link href="/dashboard" onClick={() => setMobileOpen(false)}>
          <Logo />
        </Link>
        <button
          type="button"
          className="rounded-md p-1 text-muted-foreground hover:bg-muted lg:hidden"
          onClick={() => setMobileOpen(false)}
          aria-label="Close navigation"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <div className="px-3 pb-3">
        <label className="mb-1 block px-2 text-[10px] font-bold uppercase tracking-[0.16em] text-muted-foreground">
          Workspace
        </label>
        <div className="relative">
          <Select
            aria-label="Select workspace"
            value={workspaceId ?? ""}
            onChange={(event) => setWorkspaceId(event.target.value)}
            className="h-10 bg-muted/60 pr-8 text-xs font-medium"
            disabled={workspaceLoading || !workspaces.length}
          >
            {workspaces.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name} {item.is_personal ? "(personal)" : ""}
              </option>
            ))}
          </Select>
          <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
        </div>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-2">
        <p className="px-2 pb-1 pt-2 text-[10px] font-bold uppercase tracking-[0.16em] text-muted-foreground">
          Workspace
        </p>
        {navigation.map((item) => {
          const active = isActive(pathname, item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                active
                  ? "bg-indigo-50 text-indigo-700"
                  : "text-slate-600 hover:bg-muted hover:text-foreground",
              )}
            >
              <item.icon className={cn("h-4 w-4", active ? "text-indigo-600" : "text-slate-400")} />
              {item.label}
            </Link>
          );
        })}

        {user.role === "admin" ? (
          <>
            <p className="px-2 pb-1 pt-4 text-[10px] font-bold uppercase tracking-[0.16em] text-muted-foreground">
              Administration
            </p>
            <Link
              href="/admin"
              className={cn(
                "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                isActive(pathname, "/admin")
                  ? "bg-indigo-50 text-indigo-700"
                  : "text-slate-600 hover:bg-muted hover:text-foreground",
              )}
            >
              <Shield className="h-4 w-4 text-slate-400" />
              Admin console
            </Link>
          </>
        ) : null}

        <p className="px-2 pb-1 pt-4 text-[10px] font-bold uppercase tracking-[0.16em] text-muted-foreground">
          Account
        </p>
        {secondary.map((item) => {
          const active = isActive(pathname, item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                active
                  ? "bg-indigo-50 text-indigo-700"
                  : "text-slate-600 hover:bg-muted hover:text-foreground",
              )}
            >
              <item.icon className="h-4 w-4 text-slate-400" />
              {item.label}
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-border p-3">
        <div className="rounded-xl bg-gradient-to-br from-indigo-50 to-sky-50 p-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-indigo-800">
            <Sparkles className="h-3.5 w-3.5" /> Grounded RAG
          </div>
          <p className="mt-1 text-[11px] leading-4 text-indigo-700/80">
            Every answer is checked against retrieved evidence before it is saved.
          </p>
          <Link
            href="/documents"
            className="mt-2 inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-700 hover:underline"
          >
            <Plus className="h-3 w-3" /> Add a document
          </Link>
        </div>
        <div className="relative mt-3">
          <button
            type="button"
            onClick={() => setUserMenu((value) => !value)}
            className="flex w-full items-center gap-2.5 rounded-lg px-2 py-2 text-left hover:bg-muted"
          >
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-indigo-600 text-xs font-bold text-white">
              {initials(user.full_name)}
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-xs font-semibold">{user.full_name}</span>
              <span className="block truncate text-[10px] text-muted-foreground">{user.email}</span>
            </span>
            <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
          </button>
          {userMenu ? (
            <div className="absolute bottom-12 left-0 z-20 w-full rounded-xl border border-border bg-card p-1 shadow-lg">
              <Link
                href="/settings"
                className="flex items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium hover:bg-muted"
              >
                <Settings className="h-3.5 w-3.5" /> Account settings
              </Link>
              <button
                type="button"
                onClick={async () => {
                  await logout();
                  router.replace("/login");
                }}
                className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-red-600 hover:bg-red-50"
              >
                <LogOut className="h-3.5 w-3.5" /> Sign out
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );

  const pageTitle =
    [...navigation, ...secondary, { href: "/admin", label: "Admin console" }].find((item) =>
      isActive(pathname, item.href),
    )?.label ?? "DocMind";

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[272px_1fr]">
      <aside className="hidden border-r border-border bg-card/80 backdrop-blur lg:block">
        <div className="sticky top-0 h-screen">{sidebar}</div>
      </aside>

      {mobileOpen ? (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0 bg-slate-950/40" onClick={() => setMobileOpen(false)} />
          <div className="relative h-full w-[280px] border-r border-border bg-card shadow-xl">{sidebar}</div>
        </div>
      ) : null}

      <div className="flex min-h-screen min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-border/80 bg-background/80 px-4 backdrop-blur-lg sm:px-6">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            className="rounded-lg p-2 text-muted-foreground hover:bg-muted lg:hidden"
            aria-label="Open navigation"
          >
            <Menu className="h-5 w-5" />
          </button>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold">{pageTitle}</p>
            <p className="hidden truncate text-[11px] text-muted-foreground sm:block">
              {workspaceId ? `Workspace · ${workspaces.find((item) => item.id === workspaceId)?.name ?? ""}` : "Select a workspace"}
            </p>
          </div>
          <Link
            href="/documents"
            className="hidden items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-2 text-xs font-semibold shadow-sm hover:bg-accent sm:inline-flex"
          >
            <Plus className="h-3.5 w-3.5" /> Upload
          </Link>
          <Link href="/chat" className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-2 text-xs font-semibold text-white shadow-sm hover:bg-indigo-700">
            <Search className="h-3.5 w-3.5" /> Ask
          </Link>
        </header>

        <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8">{children}</main>

        <footer className="border-t border-border/70 px-6 py-4 text-[11px] text-muted-foreground">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5">
              <Activity className="h-3 w-3" /> DocMind AI 2.0
            </span>
            <span className="inline-flex items-center gap-3">
              <span className="inline-flex items-center gap-1"><BookOpen className="h-3 w-3" /> Citations validated</span>
              <span className="inline-flex items-center gap-1"><Shield className="h-3 w-3" /> Workspace-scoped</span>
            </span>
          </div>
        </footer>
      </div>
    </div>
  );
}
