import { useEffect, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import {
  ArrowUpRight,
  Check,
  ChevronDown,
  ChevronLeft,
  ClipboardList,
  FileStack,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  MessageSquareText,
  Moon,
  PanelLeftClose,
  Plug,
  Sun,
} from "lucide-react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { AvatarCarousel, UserAvatar } from "./AvatarCarousel";
import { Logo } from "./Logo";

const navItems = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/knowledge-bases", label: "Knowledge bases", icon: FolderKanban },
  { to: "/documents", label: "Documents", icon: FileStack },
  { to: "/extract", label: "Extract", icon: ClipboardList },
  { to: "/chat", label: "AI chat", icon: MessageSquareText },
  { to: "/integrations", label: "Integrations", icon: Plug },
];

export function AppShell() {
  const [collapsed, setCollapsed] = useState(false);
  const [lightMode, setLightMode] = useState(
    () => localStorage.getItem("documind.theme") === "light",
  );
  const [profileOpen, setProfileOpen] = useState(false);
  const [profileName, setProfileName] = useState("");
  const [profileAvatar, setProfileAvatar] = useState("frog");
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileSaved, setProfileSaved] = useState(false);
  const [profileError, setProfileError] = useState("");
  const [profilePosition, setProfilePosition] = useState({ left: 16, bottom: 0 });
  const profileButtonRef = useRef<HTMLButtonElement | null>(null);
  const profilePopoverRef = useRef<HTMLDivElement | null>(null);
  const { user, organization, logout, updateProfile } = useAuth();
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

  const openProfile = () => {
    const rect = profileButtonRef.current?.getBoundingClientRect();
    if (!rect) return;
    setProfilePosition({
      left: Math.max(12, Math.min(rect.left, window.innerWidth - 332)),
      bottom: window.innerHeight - rect.top + 8,
    });
    setProfileName(user?.full_name ?? "");
    setProfileAvatar(user?.avatar_id ?? "frog");
    setProfileError("");
    setProfileSaved(false);
    setProfileOpen(true);
  };

  const toggleProfile = () => {
    if (profileOpen) setProfileOpen(false);
    else openProfile();
  };

  const saveProfile = async () => {
    const fullName = profileName.trim();
    if (!fullName || fullName.length > 100) {
      setProfileError("Name must be between 1 and 100 characters.");
      return;
    }
    setProfileSaving(true);
    setProfileError("");
    setProfileSaved(false);
    try {
      await updateProfile({ full_name: fullName, avatar_id: profileAvatar });
      setProfileSaved(true);
      window.setTimeout(() => setProfileSaved(false), 1800);
    } catch (cause) {
      setProfileError(cause instanceof Error ? cause.message : "Could not save your profile.");
    } finally {
      setProfileSaving(false);
    }
  };

  useEffect(() => {
    if (!profileOpen) return;
    const handlePointerDown = (event: PointerEvent) => {
      if (!(event.target instanceof Node)) return;
      if (
        profilePopoverRef.current?.contains(event.target) ||
        profileButtonRef.current?.contains(event.target)
      ) {
        return;
      }
      setProfileOpen(false);
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setProfileOpen(false);
    };
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [profileOpen]);

  const profilePopoverStyle: CSSProperties = {
    position: "fixed",
    left: profilePosition.left,
    bottom: profilePosition.bottom,
    zIndex: 50,
    width: "min(320px, calc(100vw - 24px))",
    maxHeight: "calc(100vh - 24px)",
    overflowY: "auto",
    padding: 16,
    color: "var(--text)",
    background: "var(--surface)",
    border: "1px solid var(--line)",
    borderRadius: 10,
    boxShadow: "var(--shadow)",
  };

  const popoverLinkStyle: CSSProperties = {
    display: "block",
    padding: "8px 0",
    color: "var(--text-secondary)",
    fontSize: 12,
    textDecoration: "none",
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
          <button
            ref={profileButtonRef}
            type="button"
            className="sidebar-profile-trigger"
            aria-label="Open profile"
            aria-haspopup="dialog"
            aria-expanded={profileOpen}
            onClick={toggleProfile}
            style={{
              display: "flex",
              flex: "1 1 auto",
              minWidth: 0,
              alignItems: "center",
              gap: 9,
              padding: 0,
              color: "inherit",
              border: 0,
              background: "transparent",
              textAlign: "left",
              cursor: "pointer",
            }}
          >
            <UserAvatar
              avatarId={user?.avatar_id}
              name={user?.full_name}
              size="sm"
            />
            {!collapsed && (
              <div className="user-meta">
                <strong>{user?.full_name}</strong>
                <span>{user?.email}</span>
              </div>
            )}
          </button>
          <button
            className="icon-button sidebar-logout"
            aria-label="Log out"
            title="Log out"
            onClick={(event) => {
              event.stopPropagation();
              void handleLogout();
            }}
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
            <button
              className="icon-button theme-toggle"
              onClick={toggleTheme}
              aria-label={`Switch to ${lightMode ? "dark" : "light"} theme`}
              title={`Switch to ${lightMode ? "dark" : "light"} theme`}
            >
              {lightMode ? <Moon size={17} /> : <Sun size={17} />}
            </button>
            <button className="help-button" onClick={() => navigate("/help")}>
              <span>Need help?</span><ArrowUpRight size={14} />
            </button>
          </div>
        </header>
        <div className="page-scroll" key={organization?.id}><Outlet /></div>
      </main>
      {profileOpen &&
        createPortal(
          <div
            ref={profilePopoverRef}
            className="z-50"
            role="dialog"
            aria-label="Profile settings"
            style={profilePopoverStyle}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <UserAvatar
                avatarId={user?.avatar_id}
                name={user?.full_name}
                size="md"
              />
              <div style={{ minWidth: 0 }}>
                <strong style={{ display: "block", overflowWrap: "anywhere", fontSize: 13 }}>
                  {user?.full_name}
                </strong>
                <span style={{ display: "block", color: "var(--muted)", fontSize: 11 }}>
                  {user?.email}
                </span>
              </div>
            </div>
            <p style={{ margin: "10px 0 14px", color: "var(--muted)", fontSize: 11 }}>
              Workspace: {organization?.name ?? "Loading workspace"}
            </p>
            <label style={{ display: "grid", gap: 6, color: "var(--text-secondary)", fontSize: 11 }}>
              Profile name
              <input
                autoFocus
                value={profileName}
                onChange={(event) => setProfileName(event.target.value)}
                maxLength={100}
                style={{
                  width: "100%",
                  padding: "9px 10px",
                  color: "var(--text)",
                  background: "var(--page)",
                  border: "1px solid var(--line)",
                  borderRadius: 6,
                }}
              />
            </label>
            <AvatarCarousel
              compact
              value={profileAvatar}
              onChange={setProfileAvatar}
            />
            {profileError && (
              <p role="alert" style={{ margin: "0 0 10px", color: "var(--danger)", fontSize: 11 }}>
                {profileError}
              </p>
            )}
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <button
                type="button"
                className="primary-button"
                disabled={profileSaving}
                onClick={() => void saveProfile()}
              >
                {profileSaving ? "Saving…" : "Save profile"}
              </button>
              {profileSaved && (
                <span style={{ display: "inline-flex", alignItems: "center", gap: 4, color: "var(--accent)", fontSize: 11 }}>
                  <Check size={13} /> Saved
                </span>
              )}
            </div>
            <nav
              aria-label="Profile links"
              style={{ marginTop: 14, paddingTop: 8, borderTop: "1px solid var(--line-soft)" }}
            >
              <Link style={popoverLinkStyle} to="/help" onClick={() => setProfileOpen(false)}>
                Help &amp; Guide
              </Link>
              <Link style={popoverLinkStyle} to="/faq" onClick={() => setProfileOpen(false)}>
                FAQ
              </Link>
              <Link style={popoverLinkStyle} to="/terms" onClick={() => setProfileOpen(false)}>
                Legal &amp; Policies
              </Link>
              <button
                type="button"
                onClick={() => void handleLogout()}
                style={{
                  ...popoverLinkStyle,
                  width: "100%",
                  border: 0,
                  background: "transparent",
                  textAlign: "left",
                  cursor: "pointer",
                }}
              >
                Sign out
              </button>
            </nav>
          </div>,
          document.body,
        )}
    </div>
  );
}

function SparkleMark() {
  return <span className="sparkle-mark">✦</span>;
}
