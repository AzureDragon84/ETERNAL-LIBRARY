import {
  BookOpen,
  Boxes,
  Compass,
  Cpu,
  Inbox,
  LayoutDashboard,
  Library,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  UserRound,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "@/auth/store";
import { RunningJobsPill } from "@/components/jobs/RunningJobsPill";
import { ThemeToggle } from "@/components/shell/ThemeToggle";
import { cn } from "@/lib/cn";
import { tierLabel, userInitials } from "@/lib/user";

type NavItem = {
  label: string;
  icon: LucideIcon;
  to: string;
  adminOnly?: boolean;
};

const NAV: NavItem[] = [
  { label: "Overview", icon: LayoutDashboard, to: "/" },
  { label: "Requests", icon: Inbox, to: "/requests" },
  { label: "Novels", icon: BookOpen, to: "/novels" },
  { label: "Libraries", icon: Library, to: "/libraries" },
  { label: "Profile", icon: UserRound, to: "/profile" },
  { label: "Sources", icon: Compass, to: "/sources" },
  { label: "LLM", icon: Cpu, to: "/admin/llm", adminOnly: true },
  { label: "Settings", icon: Boxes, to: "/admin/settings", adminOnly: true },
];

const SIDEBAR_KEY = "lncrawl.ui.sidebar.collapsed";

function storedCollapsed(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_KEY) === "1";
  } catch {
    return false;
  }
}

export function AppShell() {
  const { user, logout } = useAuth();
  const { pathname } = useLocation();
  const [collapsed, setCollapsed] = useState(storedCollapsed);
  const displayName = user?.name || user?.email || "Reader";
  const navItems = NAV.filter((item) => !item.adminOnly || user?.role === "admin");

  useEffect(() => {
    try {
      localStorage.setItem(SIDEBAR_KEY, collapsed ? "1" : "0");
    } catch {
      // Private mode: keep the in-memory state only.
    }
  }, [collapsed]);

  function pathActive(to: string): boolean {
    return (
      (to === "/requests" && pathname.startsWith("/job/")) ||
      (to === "/libraries" && pathname.startsWith("/library/")) ||
      (to === "/sources" && pathname.startsWith("/source/")) ||
      (to === "/admin/llm" && pathname.startsWith("/admin/llm")) ||
      (to === "/admin/settings" && pathname.startsWith("/admin/settings")) ||
      (to === "/novels" && (pathname.startsWith("/volume/") || pathname.startsWith("/novel/")))
    );
  }

  function navClass(active: boolean, compact = false): string {
    return cn(
      "transition-colors",
      compact
        ? "inline-flex shrink-0 items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs"
        : "flex items-center gap-3 rounded-md px-3 py-2 text-sm",
      active ? "bg-ink text-paper-soft" : "text-ink-soft hover:bg-paper-deep hover:text-ink",
      !compact && collapsed && "justify-center px-2",
    );
  }

  return (
    <div
      className={cn(
        "min-h-dvh md:grid md:h-dvh",
        collapsed
          ? "md:grid-cols-[4.75rem_minmax(0,1fr)]"
          : "md:grid-cols-[15rem_minmax(0,1fr)]",
      )}
    >
      <aside className="hidden border-r border-line/80 bg-paper-soft/60 md:sticky md:top-0 md:flex md:h-dvh md:flex-col md:overflow-y-auto">
        <div
          className={cn(
            "flex items-center pt-6 pb-7",
            collapsed ? "justify-center px-2" : "justify-between px-5",
          )}
        >
          {collapsed ? null : (
            <div>
              <p className="font-serif text-2xl leading-none tracking-tight">Eternal Library</p>
              <p className="mt-2 text-[10px] font-medium uppercase tracking-[0.22em] text-ink-faint">
                Workbench
              </p>
            </div>
          )}
          <button
            type="button"
            onClick={() => setCollapsed((value) => !value)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!collapsed}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="rounded-md p-2 text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
          >
            {collapsed ? (
              <PanelLeftOpen className="size-4" aria-hidden="true" />
            ) : (
              <PanelLeftClose className="size-4" aria-hidden="true" />
            )}
          </button>
        </div>

        <nav className="flex-1 space-y-1 px-2">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.label}
                to={item.to}
                end
                title={collapsed ? item.label : undefined}
                className={({ isActive }) => navClass(isActive || pathActive(item.to))}
              >
                <Icon className="size-4 shrink-0" aria-hidden="true" />
                <span className={collapsed ? "sr-only" : undefined}>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="border-t border-line/80 p-2">
          <div className={cn("flex pb-1", collapsed ? "justify-center" : "px-1")}>
            <RunningJobsPill />
          </div>
          <div className={cn("pb-2", collapsed ? "flex justify-center" : "px-1")}>
            <ThemeToggle collapsed={collapsed} />
          </div>
          <div
            className={cn(
              "flex items-center rounded-md",
              collapsed ? "flex-col gap-1 py-2" : "gap-3 px-2 py-2",
            )}
          >
            <span
              title={collapsed ? displayName : undefined}
              className="flex size-9 shrink-0 items-center justify-center rounded-full bg-rust/10 text-xs font-semibold text-rust-deep"
            >
              {userInitials(user?.name, user?.email)}
            </span>
            {collapsed ? null : (
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{displayName}</p>
                <p className="truncate text-[11px] uppercase tracking-wide text-ink-faint">
                  {user?.role ?? "user"} · {tierLabel(user?.tier)}
                </p>
              </div>
            )}
            <button
              type="button"
              onClick={logout}
              className="rounded-md p-2 text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
              aria-label="Sign out"
              title="Sign out"
            >
              <LogOut className="size-4" />
            </button>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-col md:h-dvh md:overflow-y-auto">
        {/*
         * No top bar on desktop: the sidebar already carries the brand, the
         * account and the active-job count. Below md the sidebar is hidden, so
         * the same pieces collapse into this single row.
         */}
        <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-line/80 bg-paper/90 px-3 backdrop-blur md:hidden">
          <span className="shrink-0 font-serif text-lg">Eternal Library</span>
          <nav aria-label="Primary" className="flex flex-1 gap-1 overflow-x-auto py-2">
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.label}
                  to={item.to}
                  end
                  className={({ isActive }) => navClass(isActive || pathActive(item.to), true)}
                >
                  <Icon className="size-3.5" aria-hidden="true" />
                  {item.label}
                </NavLink>
              );
            })}
          </nav>
          <RunningJobsPill />
          <ThemeToggle />
          <button
            type="button"
            onClick={logout}
            className="shrink-0 rounded-md p-2 text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
            aria-label="Sign out"
            title="Sign out"
          >
            <LogOut className="size-4" />
          </button>
        </div>

        <main className="min-w-0 flex-1 px-5 py-8 md:px-10 md:py-10">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
