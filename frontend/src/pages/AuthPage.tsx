import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";

type AuthMode = "login" | "signin";

export default function AuthPage({ mode }: { mode: AuthMode }) {
  const { loginWithEmailPassword, loginWithGoogle } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  const isSignIn = mode === "signin";
  const heading = isSignIn ? "Sign in to SignalSanctum" : "Login to SignalSanctum";

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await loginWithEmailPassword(email, password);
      navigate("/", { replace: true });
    } catch (err: any) {
      setError(err?.message || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  const onGoogle = async () => {
    setError(null);
    setLoading(true);
    try {
      await loginWithGoogle();
      navigate("/", { replace: true });
    } catch (err: any) {
      setError(err?.message || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="auth-shell">
      <div className="auth-brand">SignalSanctum</div>
      <section className="card auth-card">
        <h1 className="auth-heading">{heading}</h1>
        <form onSubmit={onSubmit} className="auth-form">
          <div className="auth-field">
            <label htmlFor="email" className="muted">
              Email
            </label>
            <input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>

          <div className="auth-field">
            <label htmlFor="password" className="muted">
              Password
            </label>
            <input
              id="password"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          {error && <div className="auth-error">{error}</div>}

          <button type="submit" className="btn primary auth-btn" disabled={loading}>
            {loading ? "Signing in..." : isSignIn ? "Sign in" : "Login"}
          </button>

          <button type="button" className="btn auth-btn" disabled={loading} onClick={onGoogle}>
            Continue with Google
          </button>
        </form>

        <div className="auth-switch muted">
          {isSignIn ? (
            <>
              Prefer the login page? <Link to="/login">Go to Login</Link>
            </>
          ) : (
            <>
              Prefer the sign-in page? <Link to="/signin">Go to Sign in</Link>
            </>
          )}
        </div>
      </section>
    </main>
  );
}
