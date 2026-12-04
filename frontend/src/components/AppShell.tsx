import { useState } from "react";
import {
  ArrowUpRight,
  ChevronDown,
  ChevronLeft,
  FileStack,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  MessageSquareText,
  Moon,
  PanelLeftClose,
  Sun,
} from "lucide-react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../auth/AuthContext";
import { Logo } from "./Logo";
import { initials } from "../lib/format";

const navItems = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/knowledge-bases", label: "Knowledge bases", icon: FolderKanban },
  { to: "/documents", label: "Documents", icon: FileStack },
  { to: "/chat", label: "AI chat", icon: MessageSquareText },
];

export function AppShell() {
  const [collapsed, setCollapsed] = useState(false);
  const [lightMode, setLightMode] = useState(
    () => localStorage.getItem("documind.theme") === "light",
  );
  const { user, workspaces, organization, setActiveOrganization, logout } = useAuth();
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  const toggleTheme = () => {
    const next = !lightMode;
    setLightMode(next);
    localStorage.setItem("documind.theme", next ? "light" : "dark");
    document.documentElement.dataset.theme = next ? "light" : "dark";
  };

  const handleLogout = async () => {
    try {
      await logout();
    } finally {
      navigate("/login", { replace: true });
    }
  };

  return (
    <div className={`app-shell ${collapsed ? "sidebar-collapsed" : ""}`}>
      <aside className="sidebar">
        <div className="sidebar-top">
          <Logo compact={collapsed} />
          <button
            className="icon-button sidebar-collapse"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? <ChevronLeft size={17} /> : <PanelLeftClose size={17} />}
          </button>
        </div>
        <div className="sidebar-label">{!collapsed && "WORKSPACE"}</div>
        <nav className="side-nav">
          {navItems.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
              title={collapsed ? label : undefined}
            >
              <Icon size={18} strokeWidth={1.8} />
              {!collapsed && <span>{label}</span>}
              {!collapsed && to === "/chat" && <span className="nav-shortcut">⌘ K</span>}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-spacer" />
        {!collapsed && (
          <div className="sidebar-tip">
            <span className="tip-icon"><SparkleMark /></span>
            <p>Ask better questions.<br /><strong>Find the right answers.</strong></p>
            <ArrowUpRight size={15} />
          </div>
        )}
        <div className="sidebar-bottom">
          <div className="user-avatar">{initials(user?.full_name ?? "User")}</div>
          {!collapsed && (
            <div className="user-meta">
              <strong>{user?.full_name}</strong>
              <span>{user?.email}</span>
            </div>
          )}
          <button
            className="icon-button sidebar-logout"
            aria-label="Log out"
            title="Log out"
            onClick={() => void handleLogout()}
          >
            <LogOut size={17} />
          </button>
        </div>
      </aside>
      <main className="main-column">
        <header className="topbar">
          <div className="breadcrumb">
            <span className="breadcrumb-muted">Workspace</span>
            <ChevronDown size={14} className="breadcrumb-chevron" />
            <span>{organization?.name ?? "Loading workspace"}</span>
          </div>
          <div className="topbar-actions">
            <div className="workspace-picker-wrap">
              <select
                className="workspace-picker"
                aria-label="Active workspace"
                value={organization?.id ?? ""}
                onChange={(event) => {
                  setActiveOrganization(event.target.value);
                  queryClient.clear();
                }}
              >
                {workspaces.map(({ organization: workspace }) => (
                  <option key={workspace.id} value={workspace.id}>{workspace.name}</option>
                ))}
              </select>
              <ChevronDown size={14} className="select-chevron" />
            </div>
            <span className="topbar-divider" />
            <button
              className="icon-button theme-toggle"
              onClick={toggleTheme}
              aria-label={`Switch to ${lightMode ? "dark" : "light"} theme`}
              title={`Switch to ${lightMode ? "dark" : "light"} theme`}
            >
              {lightMode ? <Moon size={17} /> : <Sun size={17} />}
            </button>
            <button className="help-button" onClick={() => navigate("/documents")}>
              <span>Need help?</span><ArrowUpRight size={14} />
            </button>
          </div>
        </header>
        <div className="page-scroll" key={organization?.id}><Outlet /></div>
      </main>
    </div>
  );
}

function SparkleMark() {
  return <span className="sparkle-mark">✦</span>;
}
