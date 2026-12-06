import { useState, type ReactNode } from "react";
import { Moon, Sun } from "lucide-react";
import { Link, Outlet } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { SITE_CONFIG } from "../data/siteConfig";
import { Logo } from "./Logo";

export const PUBLIC_PAGE_LINKS = [
  { to: "/about", label: "About" },
  { to: "/faq", label: "FAQ" },
  { to: "/contact", label: "Contact" },
  { to: "/terms", label: "Terms" },
  { to: "/privacy", label: "Privacy" },
  { to: "/refund-policy", label: "Refunds" },
] as const;

const POLICY_LINKS = [
  { to: "/terms", label: "Terms" },
  { to: "/privacy", label: "Privacy" },
  { to: "/refund-policy", label: "Refunds" },
  { to: "/contact", label: "Contact" },
] as const;

const publicStyles = `
  .public-site {
    display: flex;
    min-height: 100vh;
    flex-direction: column;
    background: var(--page);
    color: var(--text);
    font-family: inherit;
  }
  .public-site .public-topbar {
    position: sticky;
    top: 0;
    z-index: 5;
    flex: 0 0 auto;
    background: color-mix(in srgb, var(--page) 94%, transparent);
    backdrop-filter: blur(14px);
  }
  .public-topbar-inner {
    display: flex;
    width: 100%;
    min-height: 62px;
    align-items: center;
    justify-content: space-between;
    padding: 0 32px;
  }
  .public-brand { display: inline-flex; align-items: center; }
  .public-header-actions { display: flex; align-items: center; gap: 12px; }
  .public-return-link {
    display: inline-flex;
    min-height: 30px;
    align-items: center;
    padding: 0 10px;
    color: var(--muted);
    border: 1px solid var(--line);
    border-radius: 6px;
    font-size: 11px;
    font-weight: 600;
    transition: color .16s ease, border-color .16s ease, background .16s ease;
  }
  .public-return-link:hover {
    color: var(--accent);
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .public-content.page-content {
    width: 100%;
    max-width: 900px;
    flex: 1 0 auto;
    padding: 40px 42px 54px;
  }
  .public-heading { margin-bottom: 20px; }
  .public-heading h1 {
    font-family: Manrope, sans-serif;
    font-size: clamp(24px, 2.2vw, 31px);
    font-weight: 700;
    letter-spacing: -1.2px;
    line-height: 1.2;
  }
  .public-heading p { max-width: 600px; }
  .public-policy-card {
    overflow: hidden;
    background: var(--surface);
    border: 1px solid var(--line-soft);
    border-radius: 9px;
  }
  .public-policy-meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px 18px;
    padding: 13px 18px;
    color: var(--muted);
    border-bottom: 1px solid var(--line-soft);
    font-family: "DM Mono", monospace;
    font-size: 9px;
    letter-spacing: .2px;
  }
  .public-policy-links { display: flex; flex-wrap: wrap; gap: 8px 13px; }
  .public-policy-links .text-link { font-size: 10px; }
  .public-prose { padding: 20px 22px 24px; }
  .public-prose > p,
  .public-prose section p,
  .public-prose li {
    color: var(--text-secondary);
    font-size: 12px;
    line-height: 1.8;
  }
  .public-prose > p { margin: 0 0 15px; }
  .public-prose section { margin-top: 21px; }
  .public-prose h2 {
    margin: 0 0 7px;
    color: var(--text);
    font-size: 13px;
    font-weight: 600;
    letter-spacing: -.1px;
  }
  .public-prose section p { margin: 0 0 10px; }
  .public-prose ul { margin: 7px 0 12px; padding-left: 20px; }
  .public-site .text-link { color: var(--accent); }
  .public-site .text-link:hover { color: var(--text); }
  .public-footer {
    display: flex;
    flex-wrap: wrap;
    min-height: 58px;
    align-items: center;
    justify-content: space-between;
    gap: 12px 20px;
    padding: 12px 32px;
    color: var(--muted);
    border-top: 1px solid var(--line-soft);
    font-size: 10px;
  }
  .public-footer nav { display: flex; flex-wrap: wrap; gap: 8px 16px; }
  .public-footer a { color: var(--muted); transition: color .15s ease; }
  .public-footer a:hover { color: var(--accent); }
  .public-card-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
    margin: 18px 0;
  }
  .public-feature-card {
    min-height: 94px;
    padding: 15px 16px;
    transition: transform .16s ease, border-color .16s ease, box-shadow .16s ease;
  }
  .public-feature-card:hover,
  .public-help-card:hover {
    transform: translateY(-2px);
    border-color: var(--line);
    box-shadow: var(--shadow);
  }
  .public-feature-card h2 { margin: 0 0 6px; font-size: 12px; font-weight: 600; }
  .public-feature-card p { margin: 0; color: var(--muted); font-size: 11px; line-height: 1.65; }
  .public-steps { display: grid; gap: 10px; margin: 16px 0 0; padding: 0; list-style: none; }
  .public-help-card {
    display: grid;
    grid-template-columns: 31px minmax(0, 1fr);
    align-items: start;
    gap: 12px;
    padding: 14px 16px;
    transition: transform .16s ease, border-color .16s ease, box-shadow .16s ease;
  }
  .public-step-badge {
    display: grid;
    width: 28px;
    height: 28px;
    place-items: center;
    color: var(--page);
    background: var(--accent);
    border-radius: 8px;
    font-family: Manrope, sans-serif;
    font-size: 12px;
    font-weight: 800;
  }
  .public-help-card h2 { margin: 1px 0 5px; font-size: 12px; font-weight: 600; }
  .public-help-card p { margin: 0; color: var(--muted); font-size: 11px; line-height: 1.65; }
  .public-help-tabs { display: flex; gap: 17px; margin: 16px 0 5px; border-bottom: 1px solid var(--line-soft); }
  .public-help-tab {
    padding: 10px 1px;
    color: var(--muted);
    border: 0;
    border-bottom: 2px solid transparent;
    background: transparent;
    font-size: 11px;
    cursor: pointer;
    transition: color .15s ease, border-color .15s ease;
  }
  .public-help-tab[aria-selected="true"] { color: var(--accent); border-bottom-color: var(--accent); }
  .public-faq-list { display: grid; gap: 8px; margin-top: 14px; }
  .public-faq-item { overflow: hidden; padding: 0; }
  .public-faq-question {
    display: flex;
    width: 100%;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 14px 16px;
    color: var(--text);
    border: 0;
    background: transparent;
    text-align: left;
    font-size: 11px;
    font-weight: 600;
    cursor: pointer;
  }
  .public-faq-question:hover { color: var(--accent); }
  .public-faq-answer { display: grid; grid-template-rows: 0fr; transition: grid-template-rows .22s ease; }
  .public-faq-answer.is-open { grid-template-rows: 1fr; }
  .public-faq-answer > div { overflow: hidden; }
  .public-faq-answer p { margin: 0; padding: 0 16px 14px; color: var(--muted); font-size: 11px; line-height: 1.7; }
  .public-link-row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px 16px;
    margin-top: 22px;
    padding-top: 15px;
    border-top: 1px solid var(--line-soft);
    font-size: 10px;
  }
  .public-contact-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin: 16px 0; }
  .public-contact-card { padding: 14px; }
  .public-contact-card h2 { margin: 0 0 6px; font-size: 11px; font-weight: 600; }
  .public-contact-card p { margin: 0; color: var(--muted); font-size: 10px; line-height: 1.6; overflow-wrap: anywhere; }
  .public-contact-form { display: grid; gap: 12px; margin-top: 15px; padding: 18px; }
  .public-contact-form label { display: grid; gap: 6px; color: var(--text-secondary); font-size: 10px; font-weight: 600; }
  .public-contact-form input,
  .public-contact-form textarea {
    width: 100%;
    padding: 10px 11px;
    color: var(--text);
    background: var(--page);
    border: 1px solid var(--line);
    border-radius: 6px;
    font-size: 11px;
  }
  .public-contact-form textarea { min-height: 110px; resize: vertical; }
  .public-contact-form input:focus,
  .public-contact-form textarea:focus {
    outline: 2px solid var(--accent-soft);
    border-color: var(--accent);
  }
  .public-contact-form .primary-button { justify-self: start; }
  .public-contact-toast {
    position: fixed;
    z-index: 8;
    top: 76px;
    right: 24px;
    max-width: min(390px, calc(100vw - 48px));
    padding: 12px 15px;
    color: var(--text);
    background: var(--surface-raised);
    border: 1px solid var(--accent);
    border-radius: 7px;
    box-shadow: var(--shadow);
    font-size: 11px;
  }
  @media (max-width: 640px) {
    .public-topbar-inner { padding: 0 16px; }
    .public-content.page-content { padding: 30px 16px 38px; }
    .public-footer { padding: 14px 16px; }
    .public-card-grid { grid-template-columns: 1fr; }
    .public-contact-grid { grid-template-columns: 1fr; }
    .public-policy-meta { align-items: flex-start; flex-direction: column; padding: 12px 14px; }
    .public-prose { padding: 17px 15px 20px; }
  }
`;

export function PublicPageHeading({
  eyebrow,
  title,
  description,
}: {
  eyebrow: string;
  title: string;
  description?: string;
}) {
  return (
    <div className="page-heading public-heading">
      <div>
        <div className="page-eyebrow">{eyebrow}</div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
    </div>
  );
}

export function PublicPolicyCard({ children }: { children: ReactNode }) {
  return (
    <section className="public-policy-card">
      <div className="public-policy-meta">
        <span>Effective {SITE_CONFIG.effectiveDate}</span>
        <nav className="public-policy-links" aria-label="Related policies">
          {POLICY_LINKS.map((link) => (
            <Link className="text-link" key={link.to} to={link.to}>{link.label}</Link>
          ))}
        </nav>
      </div>
      <div className="public-prose">{children}</div>
    </section>
  );
}

export function PublicPageLayout() {
  const { user } = useAuth();
  const [lightMode, setLightMode] = useState(() => {
    const enabled = localStorage.getItem("documind.theme") === "light";
    document.documentElement.dataset.theme = enabled ? "light" : "dark";
    return enabled;
  });

  const toggleTheme = () => {
    const next = !lightMode;
    setLightMode(next);
    localStorage.setItem("documind.theme", next ? "light" : "dark");
    document.documentElement.dataset.theme = next ? "light" : "dark";
  };

  return (
    <div className="public-site">
      <style>{publicStyles}</style>
      <header className="topbar public-topbar">
        <div className="public-topbar-inner">
          <Link className="public-brand" to="/" aria-label={SITE_CONFIG.appName}>
            <Logo />
          </Link>
          <div className="public-header-actions">
            <button
              className="icon-button theme-toggle"
              onClick={toggleTheme}
              aria-label={`Switch to ${lightMode ? "dark" : "light"} theme`}
              title={`Switch to ${lightMode ? "dark" : "light"} theme`}
            >
              {lightMode ? <Moon size={17} /> : <Sun size={17} />}
            </button>
            <Link className="public-return-link" to={user ? "/" : "/login"}>
              {user ? "Back to App" : "Sign In"}
            </Link>
          </div>
        </div>
      </header>
      <main className="page-scroll">
        <div className="page-content public-content">
        <Outlet />
        </div>
      </main>
      <footer className="public-footer">
        <nav aria-label="Public pages">
          {PUBLIC_PAGE_LINKS.map((link) => (
            <Link key={link.to} to={link.to}>{link.label}</Link>
          ))}
          <Link to="/help">Help</Link>
        </nav>
        <span>© {new Date().getFullYear()} {SITE_CONFIG.companyName}</span>
      </footer>
    </div>
  );
}
