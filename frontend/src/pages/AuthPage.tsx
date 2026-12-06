import { useState, type FormEvent } from "react";
import { ArrowRight, Eye, EyeOff, LockKeyhole, Mail, Moon, Sun, UserRound } from "lucide-react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { AvatarCarousel } from "../components/AvatarCarousel";
import { Logo } from "../components/Logo";

export function AuthPage({ mode }: { mode: "login" | "register" }) {
  const { user, login, register, loading, lightMode, toggleTheme } = useAuth();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [avatarId, setAvatarId] = useState("frog");
  const [submitting, setSubmitting] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  if (user && !loading) return <Navigate to="/" replace />;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      if (mode === "register") await register(fullName, email, password, avatarId);
      else await login(email, password);
      navigate("/", { replace: true });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="auth-page">
      <section className="auth-art">
        <div className="auth-art-grid" />
        <Logo />
        <div className="auth-art-content">
          <span className="eyebrow"><span className="live-dot" /> YOUR SECOND BRAIN, ORGANIZED</span>
          <h1 style={{ color: "#f5f7f2" }}>
            Everything your team knows.<br /><em>One conversation away.</em>
          </h1>
          <p>Bring your documents together and get clear, cited answers in seconds.</p>
          <div className="art-orbit orbit-one" />
          <div className="art-orbit orbit-two" />
          <div className="art-core"><span>✦</span></div>
          <div className="art-caption"><span className="art-caption-dot" /> Grounded in your sources</div>
        </div>
        <div className="auth-art-footer"><span>DOCUMIND AI</span><span>KNOWLEDGE, CONNECTED</span></div>
      </section>
      <section className="auth-form-panel">
        <div className="auth-form-top">
          <button
            type="button"
            className="icon-button theme-toggle"
            onClick={toggleTheme}
            aria-label={`Switch to ${lightMode ? "dark" : "light"} theme`}
            title={`Switch to ${lightMode ? "dark" : "light"} theme`}
          >
            {lightMode ? <Moon size={17} /> : <Sun size={17} />}
          </button>
          <span>{mode === "login" ? "New to DocuMind?" : "Already have an account?"}</span>
          <Link to={mode === "login" ? "/register" : "/login"} className="text-link">
            {mode === "login" ? "Create account" : "Sign in"} <ArrowRight size={14} />
          </Link>
        </div>
        <div className="auth-form-wrap">
          <div className="auth-mobile-brand"><Logo /></div>
          <div className="form-kicker">{mode === "login" ? "WELCOME BACK" : "GET STARTED"}</div>
          <h2>{mode === "login" ? "Sign in to your workspace" : "Create your account"}</h2>
          <p className="form-subtitle">
            {mode === "login"
              ? "Pick up right where your team left off."
              : "Start building a more searchable workspace."}
          </p>
          {mode === "register" && (
            <AvatarCarousel value={avatarId} onChange={setAvatarId} />
          )}
          <form onSubmit={(event) => void submit(event)} className="auth-form">
            {mode === "register" && (
              <label className="field-label">
                Full name
                <span className="field-wrap">
                  <UserRound size={17} />
                  <input value={fullName} onChange={(event) => setFullName(event.target.value)} required minLength={1} maxLength={200} autoComplete="name" placeholder="Your name" />
                </span>
              </label>
            )}
            <label className="field-label">
              Work email
              <span className="field-wrap">
                <Mail size={17} />
                <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required autoComplete="email" placeholder="you@company.com" />
              </span>
            </label>
            <label className="field-label">
              Password
              <span className="field-wrap">
                <LockKeyhole size={17} />
                <input type={showPassword ? "text" : "password"} value={password} onChange={(event) => setPassword(event.target.value)} required minLength={mode === "register" ? 12 : 1} maxLength={128} autoComplete={mode === "login" ? "current-password" : "new-password"} placeholder={mode === "register" ? "At least 12 characters" : "Enter your password"} />
                <button type="button" className="password-toggle" aria-label={showPassword ? "Hide password" : "Show password"} onClick={() => setShowPassword((visible) => !visible)}>
                  {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </span>
            </label>
            {error && <div className="form-error" role="alert">{error}</div>}
            <button type="submit" className="primary-button auth-submit" disabled={submitting}>
              {submitting ? <span className="spinner spinner-dark" /> : <>{mode === "login" ? "Sign in" : "Create account"} <ArrowRight size={16} /></>}
            </button>
          </form>
          <p className="form-terms">
            By continuing, you agree to our <Link to="/terms">Terms of Service</Link> and{" "}
            <Link to="/privacy">Privacy Policy</Link>.
          </p>
        </div>
        <div className="auth-form-footer"><span>© {new Date().getFullYear()} DocuMind</span><span>Secure, private, yours.</span></div>
        <nav
          className="auth-legal-links"
          aria-label="Public information"
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "center",
            gap: "6px 10px",
            marginTop: 14,
            padding: "0 12px",
            fontSize: 10,
          }}
        >
          <Link style={{ color: "var(--muted)" }} to="/about">About</Link><span>·</span>
          <Link style={{ color: "var(--muted)" }} to="/faq">FAQ</Link><span>·</span>
          <Link style={{ color: "var(--muted)" }} to="/contact">Contact</Link><span>·</span>
          <Link style={{ color: "var(--muted)" }} to="/terms">Terms</Link><span>·</span>
          <Link style={{ color: "var(--muted)" }} to="/privacy">Privacy</Link><span>·</span>
          <Link style={{ color: "var(--muted)" }} to="/refund-policy">Refunds</Link>
        </nav>
      </section>
    </main>
  );
}